"""Offline L0.4 scenario on synthetic fixtures. Run: python -m unittest discover -s preservation/tests"""
import json
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import aether_preservation as ap  # noqa: E402


def make_component(cache: Path, cid: str, version: str, body: str, controls=None):
    """Synthetic fixture only: not L0.1's package format."""
    d = cache / cid / version
    d.mkdir(parents=True)
    (d / "component.json").write_text(json.dumps({"id": cid, "version": version, "controls": controls or {}}))
    (d / "source.txt").write_text(body)
    return d


RAIN_CONTROLS = {"density": {"min": 0, "max": 1}, "ring_radius_m": {"min": 0.01, "max": 0.5}}


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.cache = self.tmp / "cache"
        make_component(self.cache, "fixture.lake", "1.0.0", "lake v1")
        make_component(self.cache, "fixture.rain", "1.0.0", "rain v1", RAIN_CONTROLS)
        make_component(self.cache, "fixture.rain", "1.1.0", "rain v1.1", RAIN_CONTROLS)
        self.a, self.b = self.tmp / "wait-for-me", self.tmp / "after-the-rain"
        for p in (self.a, self.b):
            (p / "presets").mkdir(parents=True)
            (p / "project.json").write_text(json.dumps({"title": p.name}))
            ap.pin(p, self.cache, [("fixture.lake", "1.0.0"), ("fixture.rain", "1.0.0")],
                   external=[{"name": "piano-samples", "reason": "licensed separately"}])
        # Custom preset saved in A, reused in B.
        (self.a / "presets" / "soft-rain.json").write_text(json.dumps(
            {"name": "soft-rain", "component": "fixture.rain", "component_version": "1.0.0",
             "values": {"density": 0.3, "ring_radius_m": 0.05}}))

    def versions(self, report):
        return {d["id"]: d["version"] for d in report["resolved"]}


class TwoProjects(Fixture):
    def test_upgrade_one_restore_both_offline(self):
        shutil.copy(self.a / "presets" / "soft-rain.json", self.b / "presets" / "soft-rain.json")
        ap.upgrade(self.b, self.cache, "fixture.rain", "1.1.0")
        self.assertEqual(self.versions(ap.verify(self.a, self.cache))["fixture.rain"], "1.0.0")
        self.assertEqual(self.versions(ap.verify(self.b, self.cache))["fixture.rain"], "1.1.0")

        arch_a, arch_b = self.tmp / "a.zip", self.tmp / "b.zip"
        sha_a = ap.pack(self.a, self.cache, arch_a)
        sha_b = ap.pack(self.b, self.cache, arch_b)
        self.assertEqual(sha_a, ap.pack(self.a, self.cache, self.tmp / "a2.zip"), "pack is deterministic")

        shutil.rmtree(self.cache)  # clear shared cache
        empty = self.tmp / "fresh-cache"
        ra = ap.restore(arch_a, self.tmp / "ra", empty, expected_sha256=sha_a)
        rb = ap.restore(arch_b, self.tmp / "rb", empty, expected_sha256=sha_b)
        for r in (ra, rb):
            self.assertTrue(r["ok"], r)
            self.assertEqual(r["external"], [{"name": "piano-samples", "reason": "licensed separately"}])
        self.assertEqual(self.versions(ra), {"fixture.lake": "1.0.0", "fixture.rain": "1.0.0"})
        self.assertEqual(self.versions(rb), {"fixture.lake": "1.0.0", "fixture.rain": "1.1.0"})
        self.assertEqual((empty / "fixture.rain" / "1.0.0" / "source.txt").read_text(), "rain v1")
        self.assertEqual((empty / "fixture.rain" / "1.1.0" / "source.txt").read_text(), "rain v1.1")
        self.assertIn("fixture.lake@1.0.0", ra["installed"])
        self.assertNotIn("fixture.lake@1.0.0", rb["installed"])  # shared, already verified

    def test_missing_and_altered_reported_without_substitution(self):
        shutil.rmtree(self.cache / "fixture.rain" / "1.0.0")  # 1.1.0 still installed
        (self.cache / "fixture.lake" / "1.0.0" / "source.txt").write_text("edited")
        r = ap.verify(self.a, self.cache)
        self.assertFalse(r["ok"])
        self.assertEqual(r["missing"], ["fixture.rain@1.0.0"])
        self.assertEqual(r["altered"], ["fixture.lake@1.0.0"])
        self.assertEqual(r["resolved"], [])
        with self.assertRaises(ap.PreservationError):
            ap.pack(self.a, self.cache, self.tmp / "x.zip")

    def test_restore_does_not_overwrite_conflicting_cache(self):
        arch = self.tmp / "a.zip"
        ap.pack(self.a, self.cache, arch)
        (self.cache / "fixture.rain" / "1.0.0" / "source.txt").write_text("someone else's rain")
        r = ap.restore(arch, self.tmp / "ra", self.cache)
        self.assertFalse(r["ok"])
        self.assertEqual(r["altered"], ["fixture.rain@1.0.0"])
        self.assertEqual((self.cache / "fixture.rain" / "1.0.0" / "source.txt").read_text(), "someone else's rain")

    def test_tampered_dependency_restores_nothing(self):
        arch, bad = self.tmp / "a.zip", self.tmp / "bad.zip"
        ap.pack(self.a, self.cache, arch)
        with zipfile.ZipFile(arch) as zin, zipfile.ZipFile(bad, "w") as zout:
            for i in zin.infolist():
                data = zin.read(i)
                if i.filename == "deps/fixture.rain/1.0.0/source.txt":
                    data = b"evil"
                zout.writestr(i, data)
        empty = self.tmp / "c"
        r = ap.restore(bad, self.tmp / "ra", empty)
        self.assertFalse(r["ok"])
        self.assertTrue(any("deps/fixture.rain/1.0.0/source.txt" in t for t in r["tampered"]), r)
        self.assertFalse(empty.exists())
        self.assertFalse((self.tmp / "ra").exists())
        with self.assertRaises(ap.PreservationError):
            ap.restore(arch, self.tmp / "rx", empty, expected_sha256="0" * 64)


class Exchange(Fixture):
    def export(self, **kw):
        args = dict(author="creator-a", permissions={"reuse": True, "redistribute": False, "license": "CC-BY-4.0"},
                    capabilities=["metal"], out=self.tmp / "soft-rain.aether-preset.json")
        args.update(kw)
        ap.export_preset(self.a, "soft-rain", **args)
        return args["out"]

    def test_preview_then_opt_in_import(self):
        bundle = self.export()
        prev = ap.preview_import(bundle, self.cache, {"metal"})
        self.assertEqual(prev["blocking"], [])
        self.assertEqual(prev["provenance"]["author"], "creator-a")
        self.assertEqual(prev["permissions"]["license"], "CC-BY-4.0")
        self.assertEqual(prev["requires"]["components"][0]["version"], "1.0.0")
        self.assertFalse((self.b / "presets" / "soft-rain.json").exists())  # preview writes nothing
        with self.assertRaises(ap.PreservationError):
            ap.import_preset(bundle, self.b, self.cache, {"metal"}, accept=False)
        ap.import_preset(bundle, self.b, self.cache, {"metal"}, accept=True)
        self.assertEqual(json.loads((self.b / "presets" / "soft-rain.json").read_text())["values"]["density"], 0.3)

    def test_blocks(self):
        cases = {
            "capabilities": (self.export(), set()),
            "reuse": (self.export(permissions={"reuse": False}), {"metal"}),
        }
        for label, (bundle, caps) in cases.items():
            with self.subTest(label):
                self.assertTrue(ap.preview_import(bundle, self.cache, caps)["blocking"])

    def test_unknown_component_and_bad_values_block(self):
        bundle = self.export()
        data = json.loads(bundle.read_text())
        data["payload"]["preset"]["values"] = {"density": 5, "shader": {"code": "..."}}
        data["payload_sha256"] = ap.hashlib.sha256(ap._canonical(data["payload"])).hexdigest()
        bundle.write_text(json.dumps(data))
        blocking = " ".join(ap.preview_import(bundle, self.cache, {"metal"})["blocking"])
        self.assertIn("density=5 outside", blocking)
        self.assertIn("unknown control: shader", blocking)

        shutil.rmtree(self.cache / "fixture.rain" / "1.0.0")
        blocking = " ".join(ap.preview_import(bundle, self.cache, {"metal"})["blocking"])
        self.assertIn("not installed: fixture.rain@1.0.0", blocking)

    def test_altered_in_transit(self):
        bundle = self.export()
        data = json.loads(bundle.read_text())
        data["payload"]["provenance"]["author"] = "mallory"
        bundle.write_text(json.dumps(data))
        self.assertIn("altered in transit", " ".join(ap.preview_import(bundle, self.cache, {"metal"})["blocking"]))

    def test_import_refuses_silent_version_change(self):
        ap.upgrade(self.b, self.cache, "fixture.rain", "1.1.0")
        with self.assertRaises(ap.PreservationError):
            ap.import_preset(self.export(), self.b, self.cache, {"metal"}, accept=True)
        self.assertFalse((self.b / "presets" / "soft-rain.json").exists())


if __name__ == "__main__":
    unittest.main()
