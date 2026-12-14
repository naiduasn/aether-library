"""L0.6 preservation of projects that use L0.5 extensions. Offline: nothing renders.

Uses only this checkout's own package, extensions/ and their examples/ (original repo data, no
film assets). Each project is pinned with its starter and extension versions, packed, and restored
into an empty cache; L0.1's composer then rebuilds the same Metal scene, sound plan and lock
from the restored cache alone. Set AETHER_LIBRARY_ROOT to test against another checkout.
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import aether_preservation as ap  # noqa: E402

ROOT = Path(os.environ.get("AETHER_LIBRARY_ROOT") or Path(__file__).resolve().parents[2])
# motion requires wind; fireflies requires interface. Each pair is named by its example.
EXAMPLES = {"gust": "extensions/motion/examples/released-in-the-gust.json",
            "firefly": "extensions/fireflies/examples/the-last-firefly.json",
            "closeup": "extensions/botany/examples/closeup.json"}


@unittest.skipUnless((ROOT / "extensions").is_dir(), f"no extensions at {ROOT}")
class Extensions(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.lib = ap.trusted_lib()
        self.cache = self.tmp / "cache"
        ap.install_package(ROOT, self.cache)
        for eid, folder in self.lib.extension_dirs(ROOT).items():
            ap.install_package(folder, self.cache)

    def project(self, key):
        raw = (ROOT / EXAMPLES[key]).read_bytes()
        p = self.tmp / key
        p.mkdir()
        (p / "project.json").write_bytes(raw)
        return p, json.loads(raw)

    def refs(self, proj):
        return [("aether.starter", "0.1.0")] + [tuple(r.split(" ")[0].split("@"))
                                                for r in proj["library"]["extensions"].values()]

    def packed(self, key):
        p, proj = self.project(key)
        ap.pin(p, self.cache, self.refs(proj))
        arch = self.tmp / f"{key}.zip"
        return proj, arch, ap.pack(p, self.cache, arch)

    def test_restore_into_empty_cache_recomposes_identically(self):
        for key in EXAMPLES:
            with self.subTest(key):
                proj, arch, sha = self.packed(key)
                original = self.lib.compose(proj, self.lib.check_package(ROOT, proj["extensions"]))
                empty, dest = self.tmp / f"{key}-empty", self.tmp / f"{key}-restored"
                r = ap.restore(arch, dest, empty, expected_sha256=sha)
                self.assertTrue(r["ok"], r)
                self.assertEqual(sorted(r["installed"]), sorted(f"{i}@{v}" for i, v in self.refs(proj)))
                self.assertEqual((dest / "project.json").read_bytes(), (ROOT / EXAMPLES[key]).read_bytes())
                got = ap.compose_project(dest, empty)
                for part in ("metal", "sound", "controls", "lock"):
                    self.assertEqual(got[part], original[part], part)
                self.assertEqual(got["lock"], proj["library"])
                again = ap.restore(arch, self.tmp / f"{key}-again", empty, expected_sha256=sha)
                self.assertTrue(again["ok"])
                self.assertEqual(again["installed"], [])

    def test_closure_follows_extension_dependencies_into_the_package(self):
        p, proj = self.project("firefly")
        lock = ap.pin(p, self.cache, self.refs(proj))
        pinned = {cid for d in lock["dependencies"] for cid in d["components"]}
        self.assertEqual(pinned, set(proj["library"]["components"]))
        starter = next(d for d in lock["dependencies"] if d["id"] == "aether.starter")
        self.assertIn("scene.interface", starter["components"])

    def test_unpinned_extension_is_refused(self):
        p, proj = self.project("gust")
        with self.assertRaisesRegex(ap.PreservationError, "load extension"):
            ap.pin(p, self.cache, [("aether.starter", "0.1.0")])
        # Even a copy discoverable inside the starter cannot satisfy a missing pin.
        starter = ap._component_dir(self.cache, "aether.starter", "0.1.0")
        wind = ap._component_dir(self.cache, "aether.wind", "0.1.0")
        shutil.copytree(wind, starter / "extensions" / "wind")
        with self.assertRaisesRegex(ap.PreservationError, "requires extension"):
            ap.pin(p, self.cache, [r for r in self.refs(proj) if r[0] != "aether.wind"])

    def test_connected_timeline_is_never_verified_as_legacy(self):
        p, proj = self.project("gust")
        refs = self.refs(proj)
        ap.pin(p, self.cache, refs)
        original = (p / "lock.json").read_bytes()
        proj["connected"] = {"events": {"later": {"after": "missing", "offset_s": 1}}}
        (p / "project.json").write_text(json.dumps(proj))
        with self.assertRaisesRegex(ap.PreservationError, "Director world"):
            ap.pin(p, self.cache, refs)
        self.assertEqual((p / "lock.json").read_bytes(), original)
        report = ap.verify(p, self.cache)
        self.assertFalse(report["ok"])
        self.assertIn("Director world", " ".join(report["invalid"]))
        with self.assertRaises(ap.PreservationError):
            ap.pack(p, self.cache, self.tmp / "wrong.zip")
        self.assertFalse((self.tmp / "wrong.zip").exists())

    def test_incomplete_graph_does_not_blame_intact_dependencies(self):
        p, proj = self.project("closeup")
        ap.pin(p, self.cache, self.refs(proj))
        botany = ap._component_dir(self.cache, "aether.botany", "0.5.0")
        saved = self.tmp / "saved"
        botany.rename(saved)
        missing = ap.verify(p, self.cache)
        self.assertFalse(missing["ok"])
        self.assertEqual(missing["missing"], ["aether.botany@0.5.0"])
        self.assertEqual(missing["altered"], [])
        saved.rename(botany)
        (botany / "aether-extension.json").write_text("{")
        damaged = ap.verify(p, self.cache)
        self.assertFalse(damaged["ok"])
        self.assertEqual(damaged["altered"], ["aether.botany@0.5.0"])

    def test_newer_cached_version_is_not_substituted(self):
        proj, arch, sha = self.packed("gust")
        newer = self.tmp / "wind-newer"
        shutil.copytree(ap._component_dir(self.cache, "aether.wind", "0.1.0"), newer)
        m = json.loads((newer / "aether-extension.json").read_text())
        m["version"] = "0.1.1"  # SIMULATED: not a release
        (newer / "aether-extension.json").write_text(json.dumps(m))
        cache = self.tmp / "has-newer"
        ap.install_package(newer, cache)
        r = ap.restore(arch, self.tmp / "restored", cache, expected_sha256=sha)
        self.assertTrue(r["ok"], r)
        self.assertIn("aether.wind@0.1.0", r["installed"])
        self.assertEqual(ap.compose_project(self.tmp / "restored", cache)["lock"], proj["library"])

    def test_altered_cached_extension_is_reported(self):
        p, proj = self.project("gust")
        ap.pin(p, self.cache, self.refs(proj))
        src = next((ap._component_dir(self.cache, "aether.wind", "0.1.0") / "components").rglob("*.metal"))
        src.write_text(src.read_text() + "\n// edited\n")
        report = ap.verify(p, self.cache)
        self.assertFalse(report["ok"])
        self.assertEqual(report["altered"], ["aether.wind@0.1.0"])
        with self.assertRaises(ap.PreservationError):
            ap.compose_project(p, self.cache)

    def test_resealed_extension_in_archive_restores_nothing(self):
        """Hashes agree with archive.json and lock.json, but the component no longer matches its digest."""
        _, arch, _ = self.packed("gust")
        forged = self.tmp / "forged.zip"
        with zipfile.ZipFile(arch) as z:
            files = {n: z.read(n) for n in z.namelist()}
        name = next(n for n in files if n.startswith("deps/aether.wind/0.1.0/components/") and n.endswith(".metal"))
        files[name] += b"\n// forged\n"
        stage = self.tmp / "stage"
        for n, b in files.items():
            (stage / n).parent.mkdir(parents=True, exist_ok=True)
            (stage / n).write_bytes(b)
        lock = json.loads(files["project/lock.json"])
        for d in lock["dependencies"]:
            if d["id"] == "aether.wind":
                d["content_sha256"] = ap.tree_sha256(stage / "deps/aether.wind/0.1.0")
        files["project/lock.json"] = json.dumps(lock).encode()
        files["archive.json"] = json.dumps({"schema": 1, "files": {
            n: ap.hashlib.sha256(b).hexdigest() for n, b in files.items() if n != "archive.json"}}).encode()
        with zipfile.ZipFile(forged, "w") as z:
            for n, b in files.items():
                z.writestr(n, b)
        empty = self.tmp / "empty"
        r = ap.restore(forged, self.tmp / "dest", empty, expected_sha256=ap.sha256_file(forged))
        self.assertFalse(r["ok"])
        self.assertIn("aether.wind", " ".join(r["tampered"]))
        self.assertFalse((self.tmp / "dest").exists())
        self.assertFalse(empty.exists())

    def test_archived_extensions_need_a_trusted_archive_hash(self):
        _, arch, _ = self.packed("firefly")
        with self.assertRaisesRegex(ap.PreservationError, "trusted expected_sha256"):
            ap.restore(arch, self.tmp / "dest", self.tmp / "empty")

    def test_install_copies_only_extension_package_files(self):
        folder = self.lib.extension_dirs(ROOT)["aether.wind"]
        cached = ap._component_dir(self.cache, "aether.wind", "0.1.0")
        names = {p.relative_to(cached).as_posix() for p in cached.rglob("*") if p.is_file()}
        self.assertTrue({"aether-extension.json", "presets.json"} <= names)
        self.assertFalse({n for n in names if n.split("/")[0] in ("tests", "tools", "examples")})
        self.assertEqual(ap.read_descriptor(cached)["source_digest"], self.lib.extension_digest(folder))


if __name__ == "__main__":
    unittest.main()
