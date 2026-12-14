"""Offline tests for aether.fireflies. Run: .venv/bin/python -m unittest discover -s extensions/fireflies"""

import copy
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fireflies  # noqa: E402
from fireflies import aetherlib, Invalid  # noqa: E402

HERE = fireflies.HERE
STARTER_DIGEST = "sha256:7d07513eee9c91c994bb82c2b2e878af1845dcc082004094d27dce317f1077fd"


def example(name):
    return aetherlib.load_json(HERE / "examples" / f"{name}.json")


class Package(unittest.TestCase):
    def setUp(self):
        self.pkg = fireflies.check()

    def test_starter_untouched(self):
        self.assertEqual(aetherlib.package_digest(), STARTER_DIGEST)
        self.assertNotIn("firefly.emitter", aetherlib.Package().components)

    def test_examples_pin_this_extension(self):
        for name in ("the-last-firefly", "one-wish"):
            lock = example(name)["library"]
            self.assertEqual(lock["digest"], STARTER_DIGEST)
            self.assertEqual(lock["extensions"], {"aether.fireflies": f"aether.fireflies@0.1.0 {fireflies.digest()}"})

    def test_examples_reuse_components_differently(self):
        a = fireflies.resolve(example("the-last-firefly"), self.pkg)["fireflies"]["controls"]
        b = fireflies.resolve(example("one-wish"), self.pkg)["fireflies"]["controls"]
        self.assertEqual((a["hero_start_s"], a["lock_s"], a["release_s"]), (3.0, 14.0, 38.0))
        self.assertEqual((b["hero_start_s"], b["lock_s"], b["release_s"]), (8.0, 12.0, 22.0))
        self.assertEqual((a["idle_gain"], b["idle_gain"]), (0.0, 1.0))
        self.assertGreater(a["hero_gain"], 0)
        self.assertEqual(b["hero_gain"], 0)

    def test_light_cue_moves_only_light(self):
        project = example("the-last-firefly")
        before = fireflies.resolve(project, self.pkg)
        project["cues"]["meadow_answers"] = 20.0
        after = fireflies.resolve(project, self.pkg)
        self.assertEqual(before["meadow"]["controls"], after["meadow"]["controls"])
        self.assertEqual(after["fireflies"]["controls"]["lock_s"], 20.0)
        # A cue is project data: the library pin does not change.
        self.assertEqual(fireflies.lock(project, self.pkg), project["library"])

    def test_motion_has_no_light_controls(self):
        hover = {c["name"] for c in self.pkg.components["hover.motion"]["controls"]}
        light = {c["name"] for c in self.pkg.components["firefly.emitter"]["controls"]}
        self.assertEqual(hover & light, {"seed"})
        self.assertFalse(any(c["unit"] == "s" for c in self.pkg.components["hover.motion"]["controls"]))

    def test_provenance_records_reference_and_hash(self):
        prov = self.pkg.components["firefly.emitter"]["provenance"]
        ref = prov["references"][0]
        self.assertEqual(ref["commit"], "1dd7db63d48a661fd8d94471dfb5574ec6803c52")
        self.assertEqual(ref["sha256"], "fc555dbd2082b4589065ba60157e4b6a77eec825d3bcb128916928db420eb942")
        self.assertIn("no code", ref["use"])
        self.assertEqual(prov["adapted"][0]["symbols"], ["fmix32"])
        source = (HERE / "components/firefly.emitter/firefly.metal").read_text()
        self.assertIn("public domain", source)


class Invalids(unittest.TestCase):
    def setUp(self):
        self.pkg = fireflies.package()
        self.project = example("the-last-firefly")

    def reject(self, pattern, **controls):
        p = copy.deepcopy(self.project)
        p["instances"][1]["controls"].update(controls)
        with self.assertRaisesRegex(Invalid, pattern):
            fireflies.resolve(p, self.pkg)

    def test_rules(self):
        self.reject("release_s must follow lock_s", release_s=10.0)
        self.reject("lock_ramp_s must be at least", lock_ramp_s=1.0)
        self.reject("flash_s must be at most", flash_s=1.7)
        self.reject("light_count cannot exceed", count=4, light_count=6)

    def test_ranges_and_types(self):
        self.reject("outside", count=0)
        self.reject("outside", count=65)
        self.reject("an integer", count=12.5)
        self.reject("outside", period_jitter=0.3)
        self.reject("outside", peak_intensity=float("nan"))
        self.reject("three numbers", color=[1, 1])
        self.reject("has no control", brightness=1)

    def test_cues(self):
        self.reject("cue reference", lock_s={"cue": "nowhere"})
        self.reject("cue reference", count={"cue": "first_light"})

    def test_versions_and_attachments(self):
        p = copy.deepcopy(self.project)
        p["instances"][1]["component"] = "firefly.emitter@0.2.0"
        with self.assertRaisesRegex(Invalid, "is 0.1.0 in this package"):
            fireflies.resolve(p, self.pkg)
        p = copy.deepcopy(self.project)
        p["instances"][1]["attach"] = {}
        with self.assertRaisesRegex(Invalid, "must attach motion"):
            fireflies.resolve(p, self.pkg)
        p = copy.deepcopy(self.project)
        p["instances"][1]["preset"] = "hover.meadow"
        with self.assertRaisesRegex(Invalid, "preset hover.meadow is for"):
            fireflies.resolve(p, self.pkg)

    def test_tampered_source_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "fireflies"
            shutil.copytree(HERE, root, ignore=shutil.ignore_patterns("__pycache__"))
            src = root / "components/firefly.emitter/firefly.metal"
            src.write_text(src.read_text().replace("0x85ebca6bu", "0x85ebca6cu", 1))
            pkg = fireflies.Extension(root)
            self.assertNotEqual(fireflies.digest(root), fireflies.digest())
            with self.assertRaisesRegex(Invalid, "digest does not match"):
                aetherlib.check_component(pkg, "firefly.emitter")

    def test_project_must_opt_in(self):
        p = copy.deepcopy(self.project)
        del p["extensions"]
        with self.assertRaisesRegex(Invalid, "name the extension"):
            fireflies.lock(p, self.pkg)

    def test_bad_preset_is_rejected(self):
        pkg = fireflies.package()
        preset = dict(pkg.presets["firefly.one-wish"], controls={"lock_ramp_s": 0.5})
        values = {c["name"]: c["default"] for c in pkg.components["firefly.emitter"]["controls"]} | preset["controls"]
        with self.assertRaisesRegex(Invalid, "lock_ramp_s"):
            fireflies.rules("firefly.emitter", values, "preset")


@unittest.skipUnless(shutil.which("clang++"), "clang++ not installed")
class CpuAndCompile(unittest.TestCase):
    def test_run(self):
        r = subprocess.run([str(HERE / "check/run.zsh")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("fireflies checks ok", r.stdout)


if __name__ == "__main__":
    unittest.main()
