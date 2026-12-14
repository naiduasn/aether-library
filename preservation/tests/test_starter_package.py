"""L0.4 against the real L0.1 starter package and its two film projects. Offline: nothing renders.

Uses the library checkout's own aether-package.json, components/, fixtures/ and tools/aetherlib.py.
Set AETHER_LIBRARY_ROOT to test against another checkout of the starter.

Only one real release candidate exists (aether.starter 0.1.0). The upgrade below goes to a
SIMULATED 0.1.1, built in a temporary folder by editing rain-rings.effect and resealing it with
L0.1's own digest function. It is not a release and is never written to the repository.
"""
import hashlib
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import aether_preservation as ap  # noqa: E402

ROOT = Path(os.environ.get("AETHER_LIBRARY_ROOT") or Path(__file__).resolve().parents[2])
FILMS = {"wait": "wait-for-me.json", "rain": "after-the-rain.json"}
STARTER = ("aether.starter", "0.1.0")
SIMULATED = ("aether.starter", "0.1.1")
RAIN_EDIT = ("c.ring_speed_mps * age", "c.ring_speed_mps * 0.9 * age")


def simulate_release(installed: Path, out: Path, lib) -> None:
    """SIMULATED aether.starter 0.1.1: slower rain rings. Not a release."""
    shutil.copytree(installed, out)
    for f in out.rglob("*.json"):
        f.write_text(f.read_text().replace("rain-rings.effect@0.1.0", "rain-rings.effect@0.1.1"))
    pkg = json.loads((out / "aether-package.json").read_text())
    pkg.update(version="0.1.1", status="SIMULATED upgrade for L0.4 tests, not a release")
    (out / "aether-package.json").write_text(json.dumps(pkg, indent=1))
    presets = json.loads((out / "presets.json").read_text())
    for p in presets["presets"]:
        if p["component"] == "rain-rings.effect":
            p["version"] = "0.1.1"
    (out / "presets.json").write_text(json.dumps(presets, indent=1))
    rain = out / "components/rain-rings.effect"
    src = rain / "rain.metal"
    assert src.read_text().count(RAIN_EDIT[0]) == 1
    src.write_text(src.read_text().replace(*RAIN_EDIT))
    m = json.loads((rain / "component.json").read_text())
    m["version"] = "0.1.1"
    (rain / "component.json").write_text(json.dumps(m, indent=1))
    for cid in pkg["components"]:  # L0.1's seal: test scenes that name the rings changed too
        folder = out / "components" / cid
        m = json.loads((folder / "component.json").read_text())
        m["digest"] = lib.component_digest(folder, m)
        (folder / "component.json").write_text(json.dumps(m, indent=1))


@unittest.skipUnless((ROOT / "aether-package.json").is_file(), f"no L0.1 starter package at {ROOT}")
class Starter(unittest.TestCase):
    def setUp(self):
        self.lib = ap.trusted_lib()
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.cache = self.tmp / "cache"
        self.assertEqual(ap.install_package(ROOT, self.cache), "aether.starter@0.1.0")
        self.pkg010 = self.cache / "aether.starter" / "0.1.0"
        simulate_release(self.pkg010, self.tmp / "simulated-0.1.1", self.lib)
        self.assertEqual(ap.install_package(self.tmp / "simulated-0.1.1", self.cache), "aether.starter@0.1.1")
        samples = json.loads((ROOT / "components/sound.phrase/component.json").read_text())["binding"]["samples"]
        self.external = [{"name": "VSCO-2-CE samples", "reason": f"pinned by Aether {samples['path']} sha256 {samples['sha256']}"}]
        self.a, self.b = self.project("wait"), self.project("rain")

    def project(self, film):
        p = self.tmp / film
        (p / "presets").mkdir(parents=True)
        shutil.copy(ROOT / "fixtures" / FILMS[film], p / "project.json")
        ap.pin(p, self.cache, [STARTER], external=self.external)
        return p

    def lock_entry(self, project):
        return json.loads((project / "lock.json").read_text())["dependencies"][0]

    def test_pin_records_l01_digests_and_transitive_components(self):
        dep = self.lock_entry(self.b)
        self.assertEqual(dep["source_digest"], self.lib.package_digest(ROOT))
        fixture = json.loads((ROOT / "fixtures" / FILMS["rain"]).read_text())["library"]
        self.assertEqual(dep["source_digest"], fixture["digest"])
        # Every component the film uses at L0.1's own pin, closed over component dependencies.
        self.assertEqual({k: v for k, v in dep["components"].items() if k in fixture["components"]}, fixture["components"])
        desc = ap.read_descriptor(self.pkg010)
        comps = desc["components"]
        for cid in dep["components"]:
            self.assertLessEqual(set(comps[cid]["dependencies"]), set(dep["components"]), cid)
        self.assertNotIn("glider.shape", dep["components"])
        self.assertIn("glider.shape", self.lock_entry(self.a)["components"])
        # A project naming one component still pins what it depends on.
        proj = json.loads((self.b / "project.json").read_text())
        proj["instances"] = [i for i in proj["instances"] if i["component"].startswith("lake.surface@")]
        (self.b / "project.json").write_text(json.dumps(proj))
        self.assertEqual(sorted(ap._closure(desc, self.b)),
                         ["lake.surface", "scene.interface"])

    def test_two_films_preset_upgrade_restore_offline(self):
        # A saves a custom paper preset. B previews it, opts in, and uses it.
        (self.a / "presets" / "dusk-paper.json").write_text(json.dumps(
            {"name": "dusk-paper", "component": "paper.material", "component_version": "0.1.0",
             "values": {"grain": 1.4, "tint": [1.0, 0.92, 0.85]}}))
        bundle = self.tmp / "dusk-paper.aether-preset.json"
        ap.export_preset(self.a, "dusk-paper", "creator-a", {"reuse": True}, [], bundle)
        self.assertEqual(ap.preview_import(bundle, self.cache, set())["blocking"], [])
        ap.import_preset(bundle, self.b, self.cache, set(), accept=True)
        proj = json.loads((self.b / "project.json").read_text())
        values = json.loads((self.b / "presets" / "dusk-paper.json").read_text())["values"]
        next(i for i in proj["instances"] if i["id"] == "paper")["controls"] = values
        (self.b / "project.json").write_text(json.dumps(proj))

        # B alone moves to the simulated 0.1.1. A keeps 0.1.0.
        ap.upgrade(self.b, self.cache, *SIMULATED)
        ra, rb = ap.verify(self.a, self.cache), ap.verify(self.b, self.cache)
        self.assertTrue(ra["ok"] and rb["ok"], (ra, rb))
        self.assertEqual(self.lock_entry(self.a)["version"], "0.1.0")
        self.assertEqual(self.lock_entry(self.b)["components"]["rain-rings.effect"].split()[0], "rain-rings.effect@0.1.1")
        proj = json.loads((self.b / "project.json").read_text())
        self.assertEqual(proj["library"]["version"], "0.1.1")
        self.assertIn("rain-rings.effect@0.1.1", [i["component"] for i in proj["instances"]])

        arch_a, arch_b = self.tmp / "a.zip", self.tmp / "b.zip"
        sha_a, sha_b = ap.pack(self.a, self.cache, arch_a), ap.pack(self.b, self.cache, arch_b)
        self.assertEqual(sha_a, ap.pack(self.a, self.cache, self.tmp / "a2.zip"), "pack is deterministic")
        shutil.rmtree(self.cache)

        empty = self.tmp / "fresh-cache"
        ra = ap.restore(arch_a, self.tmp / "ra", empty, expected_sha256=sha_a)
        rb = ap.restore(arch_b, self.tmp / "rb", empty, expected_sha256=sha_b)
        for r in (ra, rb):
            self.assertTrue(r["ok"], r)
            self.assertEqual(r["external"], self.external)
        self.assertEqual((ra["installed"], rb["installed"]), (["aether.starter@0.1.0"], ["aether.starter@0.1.1"]))
        again = ap.restore(arch_a, self.tmp / "ra2", empty, expected_sha256=sha_a)
        self.assertTrue(again["ok"])
        self.assertEqual(again["installed"], [], "reuses the cached version")

        # Composition of the restored projects, by L0.1's reference loader, from the restored cache.
        def compose(dest, version):
            return self.lib.compose(json.loads((dest / "project.json").read_text()),
                                    self.lib.Package(empty / "aether.starter" / version))
        wait, rain = compose(self.tmp / "ra", "0.1.0"), compose(self.tmp / "rb", "0.1.1")
        self.assertEqual(wait["lock"]["digest"], self.lib.package_digest(ROOT))
        self.assertIn(RAIN_EDIT[1], rain["metal"])
        self.assertEqual(rain["controls"]["paper"]["tint"], [1.0, 0.92, 0.85])
        self.assertEqual(rain["controls"]["paper"]["grain"], 1.4)
        self.assertFalse(any((empty / "aether.starter" / v / d).exists()
                             for v in ("0.1.0", "0.1.1") for d in ("tools", "tests", "fixtures")))

    def forge(self, edit):
        """Pack A, apply edit(stage) to the unpacked tree, then make every archive hash agree again."""
        good, bad = self.tmp / "good.zip", self.tmp / "bad.zip"
        ap.pack(self.a, self.cache, good)
        stage = self.tmp / "forge"
        with zipfile.ZipFile(good) as z:
            z.extractall(stage)
        edit(stage)
        deps = stage / "deps/aether.starter/0.1.0"
        lock = json.loads((stage / "project/lock.json").read_text())
        lock["dependencies"][0]["content_sha256"] = ap.tree_sha256(deps)
        (stage / "project/lock.json").write_text(json.dumps(lock))
        files = {r: hashlib.sha256(p.read_bytes()).hexdigest() for r, p in ap._walk_files(stage) if r != "archive.json"}
        (stage / "archive.json").write_text(json.dumps({"schema": 1, "files": files}))
        with zipfile.ZipFile(bad, "w") as z:
            for r, p in ap._walk_files(stage):
                info = zipfile.ZipInfo(r)
                info.external_attr = (stat.S_IFREG | 0o644) << 16
                z.writestr(info, p.read_bytes())
        return bad

    def assert_restores_nothing(self, archive, message):
        fresh = self.tmp / "fresh"
        r = ap.restore(archive, self.tmp / "dest", fresh)
        self.assertFalse(r["ok"])
        self.assertIn(message, " ".join(r["tampered"]))
        self.assertFalse(fresh.exists())
        self.assertFalse((self.tmp / "dest").exists())

    def test_install_from_archive_requires_independent_digest(self):
        archive = self.tmp / "film.zip"
        ap.pack(self.a, self.cache, archive)
        with self.assertRaisesRegex(ap.PreservationError, "expected_sha256"):
            ap.restore(archive, self.tmp / "dest", self.tmp / "empty")
        self.assertFalse((self.tmp / "empty").exists())
        self.assertFalse((self.tmp / "dest").exists())

    def test_failed_upgrade_keeps_original_pair(self):
        from unittest.mock import patch
        files = [self.a / "project.json", self.a / "lock.json"]
        before = [p.read_bytes() for p in files]
        with patch.object(ap, "pin", side_effect=ap.PreservationError("unavailable")):
            with self.assertRaises(ap.PreservationError):
                ap.upgrade(self.a, self.cache, *SIMULATED)
        self.assertEqual(before, [p.read_bytes() for p in files])

    def test_removed_interface_pin_restores_nothing(self):
        def edit(stage):
            path = stage / "project/lock.json"
            data = json.loads(path.read_text())
            del data["dependencies"][0]["components"]["scene.interface"]
            path.write_text(json.dumps(data))
        self.assert_restores_nothing(self.forge(edit), "closure")

    def test_invalid_project_restores_nothing(self):
        def edit(stage):
            path = stage / "project/project.json"
            data = json.loads(path.read_text())
            data["instances"][0]["component"] = "absent@1.0.0"
            path.write_text(json.dumps(data))
        self.assert_restores_nothing(self.forge(edit), "closure")

    def test_edited_source_with_consistent_archive_hashes_restores_nothing(self):
        def edit(stage):
            src = stage / "deps/aether.starter/0.1.0/components/lake.surface/lake.metal"
            src.write_text(src.read_text().replace("1.65", "1.7"))
        self.assert_restores_nothing(self.forge(edit), "lake.surface: digest does not match")

    def test_resealed_package_does_not_match_its_pin(self):
        def edit(stage):  # attacker reseals a component, but the lock still names the original digests
            folder = stage / "deps/aether.starter/0.1.0/components/lake.surface"
            src = folder / "lake.metal"
            src.write_text(src.read_text().replace("1.65", "1.7"))
            m = json.loads((folder / "component.json").read_text())
            m["digest"] = self.lib.component_digest(folder, m)
            (folder / "component.json").write_text(json.dumps(m))
        self.assert_restores_nothing(self.forge(edit), "is not the pinned")

    def test_source_path_outside_the_package_is_refused(self):
        bad = self.tmp / "escape"
        shutil.copytree(self.pkg010, bad)
        (self.tmp / "secret.metal").write_text("float lake_secret() { return 1.; }\n")
        m = json.loads((bad / "components/lake.surface/component.json").read_text())
        m["sources"] = ["../../../secret.metal"]
        (bad / "components/lake.surface/component.json").write_text(json.dumps(m))
        with self.assertRaisesRegex(ap.PreservationError, "unsafe path"):
            ap.read_descriptor(bad)

    def test_altered_cached_package_blocks_verify_and_pack(self):
        lake = self.pkg010 / "components/lake.surface/lake.metal"
        lake.write_text(lake.read_text() + "\n")
        r = ap.verify(self.a, self.cache)
        self.assertEqual((r["ok"], r["altered"]), (False, ["aether.starter@0.1.0"]))
        with self.assertRaises(ap.PreservationError):
            ap.pack(self.a, self.cache, self.tmp / "x.zip")

    def test_project_that_does_not_compose_is_reported(self):
        proj = json.loads((self.b / "project.json").read_text())
        next(i for i in proj["instances"] if i["id"] == "rain")["controls"] = {"strength_m": 5}
        (self.b / "project.json").write_text(json.dumps(proj))
        r = ap.verify(self.b, self.cache)
        self.assertFalse(r["ok"])
        self.assertIn("strength_m = 5 is outside", " ".join(r["invalid"]))

    def test_preset_values_follow_l01_control_rules(self):
        bundle = self.tmp / "p.json"
        for values, message in (({"tint": [1, 2]}, "must be three numbers"), ({"grain": 9}, "outside"),
                                ({"grain": "1"}, "must be a number"), ({"shader": 1}, "unknown control")):
            with self.subTest(values=values):
                (self.a / "presets" / "p.json").write_text(json.dumps(
                    {"name": "p", "component": "paper.material", "component_version": "0.1.0", "values": values}))
                ap.export_preset(self.a, "p", "a", {"reuse": True}, [], bundle)
                self.assertIn(message, " ".join(ap.preview_import(bundle, self.cache, set())["blocking"]))
                with self.assertRaisesRegex(ap.PreservationError, "import blocked"):
                    ap.import_preset(bundle, self.b, self.cache, set(), accept=True)

    def test_starter_tests_pass_against_this_checkout(self):
        """L0.1's own structural suite, run from the same trusted checkout."""
        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT / "tests"))
        result = unittest.TestResult()
        suite.run(result)
        self.assertTrue(result.wasSuccessful(), result.failures + result.errors)
        self.assertGreater(result.testsRun, 0)


if __name__ == "__main__":
    unittest.main()
