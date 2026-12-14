"""Opt-in preservation of connected projects through a trusted, installed Director. Offline: nothing renders.

Needs AETHER_ROOT: a clean Aether checkout at the examples' engine commit. Uses only the public
connected examples and their README revisions. Every world is recomputed by that Director from
project.json and the pinned cache; the reference is Director's prepare() against this checkout.
"""
import copy
import json
import os
import py_compile
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import aether_preservation as ap  # noqa: E402

ROOT = Path(os.environ.get("AETHER_LIBRARY_ROOT") or Path(__file__).resolve().parents[2])
AETHER = os.environ.get("AETHER_ROOT")
EXAMPLES = ROOT / "extensions" / "connected" / "examples"


def edit_ferry(p):
    p["cues"]["gust"] = 4


def edit_skip(p):
    del p["connected"]["tracks"]["pebble_hand"][2]


def edit_signal(p):
    p["choices"]["side"] = "right"


CASES = {"the-last-ferry": edit_ferry, "skipping-stones": edit_skip, "the-signal": edit_signal}


def head(root):
    r = subprocess.run(["git", "-C", root, "rev-parse", "HEAD"], capture_output=True, text=True)
    return r.stdout.strip()


ENGINE = json.loads((EXAMPLES / "the-last-ferry.json").read_text())["engine"]["commit"]


@unittest.skipUnless(AETHER and head(AETHER) == ENGINE, f"set AETHER_ROOT to an Aether checkout at {ENGINE}")
class Connected(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.lib = ap.trusted_lib()
        self.cache = self.tmp / "cache"
        ap.install_package(ROOT, self.cache)
        for folder in self.lib.extension_dirs(ROOT).values():
            ap.install_package(folder, self.cache)

    def project(self, name, edit=None):
        proj = json.loads((EXAMPLES / f"{name}.json").read_text())
        if edit:
            edit(proj)
        p = self.tmp / (name + ("-edit" if edit else ""))
        p.mkdir()
        (p / "project.json").write_text(json.dumps(proj, indent=1))
        return p, proj

    def refs(self, proj):
        return [("aether.starter", "0.1.0")] + [tuple(r.split(" ")[0].split("@"))
                                                for r in proj["library"]["extensions"].values()]

    def reference(self, proj):
        connected, _ = ap._director(AETHER)
        pkg = self.lib.check_package(ROOT, proj["extensions"])
        return connected.prepare(copy.deepcopy(proj), self.lib, pkg, 960, verify_seeks=True)

    def test_examples_and_revisions_restore_into_empty_cache(self):
        for name, edit in CASES.items():
            for e in (None, edit):
                with self.subTest(name, edit=bool(e)):
                    p, proj = self.project(name, e)
                    lock = ap.pin(p, self.cache, self.refs(proj), director=AETHER)
                    self.assertEqual(lock["director"]["width"], 960)
                    self.assertEqual(lock["director"]["engine"]["commit"], ENGINE)
                    arch = self.tmp / f"{p.name}.zip"
                    sha = ap.pack(p, self.cache, arch, director=AETHER)
                    with zipfile.ZipFile(arch) as z:
                        self.assertFalse([n for n in z.namelist() if "world" in n or "schedule" in n])

                    empty = self.tmp / f"{p.name}-empty"
                    refused = ap.restore(arch, self.tmp / f"{p.name}-no-director", empty, expected_sha256=sha)
                    self.assertFalse(refused["ok"])
                    self.assertFalse(empty.exists() or (self.tmp / f"{p.name}-no-director").exists())

                    dest = self.tmp / f"{p.name}-restored"
                    r = ap.restore(arch, dest, empty, expected_sha256=sha, director=AETHER)
                    self.assertTrue(r["ok"], r)
                    got, want = ap.compose_project(dest, empty, director=AETHER), self.reference(proj)
                    for part in ("metal", "sound", "controls", "lock", "schedule", "omitted", "events", "world"):
                        self.assertEqual(got[part], want[part], part)
                    if e is edit_skip:
                        self.assertEqual([o["instance"] for o in got["omitted"]], ["tap3"])

    def test_default_refusal_without_director(self):
        p, proj = self.project("the-last-ferry")
        with self.assertRaisesRegex(ap.PreservationError, "Director world"):
            ap.pin(p, self.cache, self.refs(proj))
        ap.pin(p, self.cache, self.refs(proj), director=AETHER)
        report = ap.verify(p, self.cache)
        self.assertFalse(report["ok"])
        self.assertIn("Director world", " ".join(report["invalid"]))
        with self.assertRaises(ap.PreservationError):
            ap.pack(p, self.cache, self.tmp / "x.zip")

    def test_mismatches_fail_closed(self):
        p, proj = self.project("skipping-stones")
        refs = self.refs(proj)
        lock = ap.pin(p, self.cache, refs, director=AETHER)
        self.assertTrue(ap.verify(p, self.cache, AETHER)["ok"])

        def broken(change, match):
            bad = copy.deepcopy(lock)
            change(bad["director"])
            (p / "lock.json").write_text(json.dumps(bad))
            report = ap.verify(p, self.cache, AETHER)
            self.assertFalse(report["ok"])
            self.assertRegex(" ".join(report["invalid"]), match)

        broken(lambda d: d["engine"].update(commit="0" * 40), "engine")
        broken(lambda d: d["engine"].update(director_sha256="0" * 64), "engine")
        broken(lambda d: d.update(width=1280), "world_sha256")
        for width in (0, True, "960", -1, 1.5):
            broken(lambda d: d.update(width=width), "width")
        broken(lambda d: d.update(world_sha256="0" * 64), "world_sha256")
        broken(lambda d: d.update(world={}), "unexpected")
        broken(lambda d: d.clear(), "width")

        (p / "lock.json").write_text(json.dumps(lock))
        moved = dict(proj, engine=dict(proj["engine"], commit="0" * 40))
        (p / "project.json").write_text(json.dumps(moved))
        with self.assertRaisesRegex(ap.PreservationError, "engine commit"):
            ap.pin(p, self.cache, refs, director=AETHER)
        self.assertEqual(json.loads((p / "lock.json").read_text()), lock)

    def test_unpinned_edit_and_missing_dependency(self):
        p, proj = self.project("the-last-ferry")
        ap.pin(p, self.cache, self.refs(proj), director=AETHER)
        edit_ferry(proj)
        (p / "project.json").write_text(json.dumps(proj))
        self.assertIn("world_sha256", " ".join(ap.verify(p, self.cache, AETHER)["invalid"]))
        shutil.rmtree(self.cache / "aether.connected")
        self.assertEqual(ap.verify(p, self.cache, AETHER)["missing"], ["aether.connected@0.1.0"])

    def test_resealed_archive_with_edited_project_restores_nothing(self):
        p, proj = self.project("the-signal")
        ap.pin(p, self.cache, self.refs(proj), director=AETHER)
        arch = self.tmp / "s.zip"
        ap.pack(p, self.cache, arch, director=AETHER)
        with zipfile.ZipFile(arch) as z:
            files = {n: z.read(n) for n in z.namelist()}
        edited = dict(proj, choices={"side": "right"})
        files["project/project.json"] = json.dumps(edited).encode()
        manifest = json.loads(files["archive.json"])
        manifest["files"]["project/project.json"] = ap._sha_bytes(files["project/project.json"])
        files["archive.json"] = json.dumps(manifest).encode()
        forged = self.tmp / "forged.zip"
        with zipfile.ZipFile(forged, "w") as z:
            for n, data in files.items():
                z.writestr(n, data)
        empty, dest = self.tmp / "empty", self.tmp / "dest"
        r = ap.restore(forged, dest, empty, expected_sha256=ap.sha256_file(forged), director=AETHER)
        self.assertFalse(r["ok"])
        self.assertIn("world_sha256", " ".join(r["tampered"]))
        self.assertFalse(dest.exists() or empty.exists())

    def test_director_inside_cache_or_project_is_refused(self):
        p, proj = self.project("the-last-ferry")
        ap.pin(p, self.cache, self.refs(proj), director=AETHER)
        for inside in (self.cache / "aether.connected", p):
            report = ap.verify(p, self.cache, inside)
            self.assertFalse(report["ok"])
            self.assertIn("must not be inside", " ".join(report["invalid"]))
        arch = self.tmp / "f.zip"
        sha = ap.pack(p, self.cache, arch, director=AETHER)
        clone = self.tmp / "empty" / "aether"
        subprocess.run(["git", "clone", "-q", "--no-checkout", AETHER, clone], check=True)
        subprocess.run(["git", "-C", clone, "checkout", "-q", ENGINE], check=True)
        with self.assertRaisesRegex(ap.PreservationError, "must not be inside"):
            ap.restore(arch, self.tmp / "dest", self.tmp / "empty", expected_sha256=sha, director=clone)
        self.assertFalse((self.tmp / "dest").exists())
        self.assertEqual([c.name for c in (self.tmp / "empty").iterdir()], ["aether"])
        report = ap.verify(p, self.cache, self.tmp)
        self.assertIn("not an installed Aether checkout", " ".join(report["invalid"]))

    def test_director_rechecked_after_first_load(self):
        clone = self.tmp / "aether"
        subprocess.run(["git", "clone", "-q", "--local", AETHER, clone], check=True)
        # A copy under an ignored build folder must not inherit the outer checkout.
        export = clone / "build" / "copy"
        shutil.copytree(clone / "director", export / "director")
        (export / "engine").mkdir()
        shutil.copy(clone / "engine/base.metal", export / "engine")
        with self.assertRaisesRegex(ap.PreservationError, "root of its git checkout"):
            ap._director(export)
        # Simulate timestamp cache staleness after a same-sized source edit.
        source = clone / "director/revision.py"
        clean = source.read_bytes()
        stale = clean.replace(b"def digest(", b"def oldone(")
        self.assertNotEqual(clean, stale)
        source.write_bytes(stale)
        times = source.stat()
        cache = Path(py_compile.compile(str(source), doraise=True,
                     invalidation_mode=py_compile.PycInvalidationMode.TIMESTAMP))
        source.write_bytes(clean)
        os.utime(source, ns=(times.st_atime_ns, times.st_mtime_ns))
        prefix, no_write = sys.pycache_prefix, sys.dont_write_bytecode
        self.assertEqual(ap._director(clone)[1], ap._director(AETHER)[1])
        self.assertTrue(cache.exists())
        self.assertEqual((sys.pycache_prefix, sys.dont_write_bytecode), (prefix, no_write))
        with (clone / "director/connected.py").open("a") as f:
            f.write("\n# uncommitted change\n")
        with self.assertRaisesRegex(ap.PreservationError, "local changes"):
            ap._director(clone)

    def test_missing_git_is_reported(self):
        p, proj = self.project("the-last-ferry")
        ap.pin(p, self.cache, self.refs(proj), director=AETHER)
        with patch.dict(os.environ, {"PATH": str(self.tmp / "no-binaries")}):
            report = ap.verify(p, self.cache, AETHER)
        self.assertFalse(report["ok"])
        self.assertIn("git", " ".join(report["invalid"]))

    def test_sound_only_edit_and_missing_project_invalidate_binding(self):
        p, proj = self.project("the-last-ferry")
        ap.pin(p, self.cache, self.refs(proj), director=AETHER)
        source = p / "project.json"
        source.write_text(json.dumps(proj, sort_keys=True))
        self.assertTrue(ap.verify(p, self.cache, AETHER)["ok"])
        note = next(i for i in proj["instances"] if i["id"] == "landing_note")
        note["controls"]["velocity"] = 0.3
        source.write_text(json.dumps(proj))
        self.assertIn("project_sha256", " ".join(ap.verify(p, self.cache, AETHER)["invalid"]))
        source.unlink()
        self.assertFalse(ap.verify(p, self.cache, AETHER)["ok"])

    def test_legacy_projects_ignore_director_and_reject_a_binding(self):
        p = self.tmp / "gust"
        p.mkdir()
        shutil.copy(ROOT / "extensions/motion/examples/released-in-the-gust.json", p / "project.json")
        proj = json.loads((p / "project.json").read_text())
        plain = ap.pin(p, self.cache, self.refs(proj))
        self.assertEqual(ap.pin(p, self.cache, self.refs(proj), director=AETHER), plain)
        absent = self.tmp / "no-such-director"
        self.assertTrue(ap.verify(p, self.cache, absent)["ok"])
        archive = self.tmp / "legacy.zip"
        sha = ap.pack(p, self.cache, archive, director=absent)
        self.assertTrue(ap.restore(archive, self.tmp / "dest", self.tmp / "empty",
                                   expected_sha256=sha, director=absent)["ok"])
        (p / "lock.json").write_text(json.dumps(dict(plain, director={"width": 960})))
        self.assertIn("without connected", " ".join(ap.verify(p, self.cache, AETHER)["invalid"]))


if __name__ == "__main__":
    unittest.main()
