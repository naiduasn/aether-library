"""Offline tests for aether.fireflies. Run: .venv/bin/python -m unittest discover -s extensions/fireflies"""

import copy
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fireflies  # noqa: E402
from fireflies import aetherlib as lib, Invalid  # noqa: E402

HERE = fireflies.HERE
ROOT = HERE.parents[1]
STARTER_DIGEST = "sha256:53cae806799fe594ec1e184d249990da5b60eb1fcb05aa4492084fbe52e90219"
INTERFACE = "aether.interface@0.1.0"


def example(name):
    return lib.load_json(HERE / "examples" / f"{name}.json")


def instance(project, iid):
    return next(i for i in project["instances"] if i["id"] == iid)


def constant(metal, iid):
    return re.search(rf"^constant \w+ i_{iid} = .*$", metal, re.M)[0]


class Package(unittest.TestCase):
    def setUp(self):
        self.pkg = fireflies.check()

    def test_starter_untouched(self):
        self.assertEqual(lib.package_digest(), STARTER_DIGEST)
        self.assertNotIn("firefly.emitter", lib.Package().components)
        for path in sorted((ROOT / "fixtures").glob("*.json")):
            self.assertNotIn("scene_emitter", lib.compose(lib.load_json(path), self.pkg)["metal"])

    def test_loads_through_the_shared_loader(self):
        self.assertEqual(list(self.pkg.extensions), ["aether.interface", "aether.fireflies"])
        self.assertEqual(self.pkg.origin["firefly.emitter"], "aether.fireflies")
        self.assertEqual(self.pkg.extensions["aether.fireflies"]["digest"], fireflies.digest())

    def test_examples_pin_both_extensions(self):
        for name in ("the-last-firefly", "one-wish"):
            project = example(name)
            lock = project["library"]
            self.assertEqual(lock["digest"], STARTER_DIGEST)
            self.assertEqual(lock["extensions"], {e: f"{e}@{x['manifest']['version']} {x['digest']}"
                                                  for e, x in self.pkg.extensions.items()})
            self.assertEqual(lib.compose(project, self.pkg)["lock"], lock)

    def test_examples_reuse_components_differently(self):
        a = fireflies.resolve(example("the-last-firefly"), self.pkg)["fireflies"]["controls"]
        b = fireflies.resolve(example("one-wish"), self.pkg)["fireflies"]["controls"]
        self.assertEqual((a["hero_start_s"], a["lock_s"], a["release_s"]), (3.0, 14.0, 38.0))
        self.assertEqual((b["hero_start_s"], b["lock_s"], b["release_s"], b["pulse_s"]), (8.0, 12.0, 22.0, 8.0))
        self.assertEqual((a["idle_gain"], b["idle_gain"]), (0.0, 1.0))
        self.assertEqual((a["pulse_gain"], b["pulse_gain"]), (0.0, 0.8))
        self.assertGreater(a["hero_gain"], 0)
        self.assertEqual(b["hero_gain"], 0)

    def test_absolute_times_and_cues_compose_the_same(self):
        project = example("one-wish")
        cued = lib.compose(project, self.pkg)
        flies = instance(project, "fireflies")["controls"]
        for name, value in flies.items():
            if isinstance(value, dict):
                flies[name] = project["cues"][value["cue"]] + value.get("offset_s", 0)
        self.assertEqual(lib.compose(project, self.pkg), cued)

    def test_directed_pulse_trails_the_seed(self):
        c = fireflies.resolve(example("one-wish"), self.pkg)
        flies, seed = c["fireflies"]["controls"], c["seed_path"]["controls"]
        self.assertEqual(flies["pulse_mps"], seed["speed_mps"])
        # Seed x at the cue is 0; the front is 6 m behind it at every time.
        front = lambda t: flies["pulse_origin"][0] + flies["pulse_mps"] * (t - flies["pulse_s"])
        seed_x = lambda t: seed["start"][0] + seed["speed_mps"] * t
        self.assertAlmostEqual(seed_x(12.0), 0.0, places=6)
        for t in (10.0, 12.0, 20.0):
            self.assertAlmostEqual(seed_x(t) - front(t), 6.0, places=6)

    def test_light_cue_moves_only_light(self):
        project = example("the-last-firefly")
        before = lib.compose(project, self.pkg)
        project["cues"]["meadow_answers"] = 20.0
        after = lib.compose(project, self.pkg)  # a cue is project data: the pin still holds
        self.assertEqual(after["controls"]["fireflies"]["lock_s"], 20.0)
        changed = [a for a, b in zip(before["metal"].splitlines(), after["metal"].splitlines()) if a != b]
        self.assertEqual(changed, [constant(before["metal"], "fireflies")])

    def test_composer_adds_glow_behind_depth_and_lights_geometry(self):
        metal = lib.compose(example("the-last-firefly"), self.pkg)["metal"]
        shade = metal[metal.index("float3 shade("):]
        lines = [x.strip() for x in shade.splitlines()]
        self.assertEqual(lines[-3:], ["col += scene_emitter_glow(ray.o, ray.d, t, 1. / (i_camera.focal * 960.), depth);",
                                      "return col;", "}"])
        self.assertIn("col += i_husk.albedo * scene_emitter_light(w.p, w.n, t) / PI;", shade)
        self.assertIn("for (int i = 0; i < min(i_fireflies.light_count, i_fireflies.count); i++)", metal)
        self.assertIn("firefly_pulse_directed(i_fireflies, i, t, length(home - hover_home(i_meadow, 0)), home)", metal)
        self.assertNotIn("casters", shade)  # no surface reads them in this scene
        # Paper scenes keep their exact composition when the extension is loaded (interface tests hold the hashes).
        escort = lib.load_json(ROOT / "extensions/interface/examples/escort-light.json")
        self.assertNotIn("scene_emitter", lib.compose(escort, self.pkg)["metal"])

    def test_meadow_group_is_in_front_of_the_camera(self):
        project = example("the-last-firefly")
        c = fireflies.resolve(project, self.pkg)
        cam, meadow = c["camera"]["controls"], c["meadow"]["controls"]
        self.assertNotIn("target", c["camera"]["attach"])
        # Untargeted rig at yaw 0: origin (0, height_m, -distance_m), looking at look_offset.
        o = (0.0, cam["height_m"], -cam["distance_m"])
        look = [a - b for a, b in zip(cam["look_offset"], o)]
        n = math.sqrt(sum(x * x for x in look))
        look = [x / n for x in look]
        nearest_z = meadow["center"][2] - meadow["extent"][2] - meadow["wander_m"]
        self.assertGreater(nearest_z - o[2], 1.0)
        stalk = c["stalk"]["controls"]
        seed = [stalk["start"][0], stalk["start"][1] + stalk["height_m"], stalk["start"][2]]
        for p in (meadow["hero_home"], seed):  # both well inside the frame
            v = [a - b for a, b in zip(p, o)]
            ahead = sum(a * b for a, b in zip(v, look))
            right = v[0] * look[2] - v[2] * look[0]  # cross(up, look).v for a level camera
            self.assertGreater(ahead, 1.0)
            self.assertLess(abs(right / ahead * cam["focal"]), 0.25)
        # The hero, with its wander, stays close enough to light the seed head.
        self.assertLess(math.dist(meadow["hero_home"], seed) + meadow["wander_m"],
                        c["fireflies"]["controls"]["light_range_m"])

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
        instance(p, "fireflies")["controls"].update(controls)
        with self.assertRaisesRegex(Invalid, pattern):
            lib.compose(p, self.pkg)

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
        self.reject("outside", pulse_gain=1.5)
        self.reject("three numbers", color=[1, 1])
        self.reject("has no control", brightness=1)

    def test_cues(self):
        self.reject("cue reference", lock_s={"cue": "nowhere"})
        self.reject("cue reference", count={"cue": "first_light"})
        self.reject("cue reference", pulse_origin={"cue": "first_light"})

    def test_versions_and_attachments(self):
        p = copy.deepcopy(self.project)
        instance(p, "fireflies")["component"] = "firefly.emitter@0.2.0"
        with self.assertRaisesRegex(Invalid, "is 0.1.0 in this package"):
            fireflies.resolve(p, self.pkg)
        p = copy.deepcopy(self.project)
        instance(p, "fireflies")["attach"] = {}
        with self.assertRaisesRegex(Invalid, "must attach motion"):
            fireflies.resolve(p, self.pkg)
        p = copy.deepcopy(self.project)
        instance(p, "fireflies")["preset"] = "hover.meadow"
        with self.assertRaisesRegex(Invalid, "preset hover.meadow is for"):
            fireflies.resolve(p, self.pkg)

    def test_tampered_source_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in (lib.PACKAGE_FILE, lib.PRESETS_FILE, "components", "fixtures", "extensions"):
                src = ROOT / name
                (shutil.copytree if src.is_dir() else shutil.copy)(src, Path(tmp) / name)
            src = Path(tmp) / "extensions/fireflies/components/firefly.emitter/firefly.metal"
            src.write_text(src.read_text().replace("0x85ebca6bu", "0x85ebca6cu", 1))
            self.assertNotEqual(lib.extension_digest(src.parents[2]), fireflies.digest())
            with self.assertRaisesRegex(Invalid, "digest does not match"):
                lib.check_package(Path(tmp), [fireflies.REF])

    def test_project_must_opt_in(self):
        p = copy.deepcopy(self.project)
        p["extensions"] = [INTERFACE]
        with self.assertRaisesRegex(Invalid, "does not name"):
            lib.compose(p, self.pkg)
        p["extensions"] = [fireflies.REF]  # the seed head is hit/0.1 geometry
        with self.assertRaisesRegex(Invalid, "aether.interface, which the project does not name"):
            lib.compose(p, self.pkg)

    def test_stale_pin_is_rejected(self):
        p = copy.deepcopy(self.project)
        p["library"]["extensions"]["aether.fireflies"] = "aether.fireflies@0.1.0 sha256:" + "0" * 64
        with self.assertRaisesRegex(Invalid, "library pin differs"):
            lib.compose(p, self.pkg)

    def test_bad_preset_is_rejected(self):
        preset = dict(self.pkg.presets["firefly.one-wish"], controls={"lock_ramp_s": 0.5})
        values = {c["name"]: c["default"] for c in self.pkg.components["firefly.emitter"]["controls"]} | preset["controls"]
        with self.assertRaisesRegex(Invalid, "lock_ramp_s"):
            fireflies.rules("firefly.emitter", values, "preset")

    def test_emitter_kind_needs_its_controls(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in (lib.PACKAGE_FILE, lib.PRESETS_FILE, "components", "fixtures", "extensions"):
                src = ROOT / name
                (shutil.copytree if src.is_dir() else shutil.copy)(src, Path(tmp) / name)
            path = Path(tmp) / "extensions/fireflies/components/firefly.emitter/component.json"
            m = json.loads(path.read_text())
            m["controls"] = [c for c in m["controls"] if c["name"] != "light_count"]
            path.write_text(json.dumps(m))
            with self.assertRaisesRegex(Invalid, "requires control light_count"):
                lib.check_package(Path(tmp), [fireflies.REF])

    def test_composer_exposes_each_emitters_part_on_request(self):
        project = example("the-last-firefly")
        self.assertNotIn("scene_emitter_part", lib.compose(project, self.pkg)["metal"])
        on = lib.compose(project, self.pkg, part_hooks=True)
        self.assertIn("int scene_emitter_part_fireflies(float3 o, float3 d, float t, float pixel_rad, float depth)", on["metal"])
        self.assertIn("return firefly_part(i_fireflies, o, d, pos, intensity, pixel_rad, depth);", on["metal"])
        # The hooks only add functions: everything before them, the lock and the sound plan stay the same.
        off = lib.compose(project, self.pkg)
        self.assertEqual(on["lock"], off["lock"])
        self.assertEqual(on["sound"], off["sound"])
        self.assertEqual(on["metal"].replace(re.search(r"int scene_emitter_part_fireflies.*?\n}\n", on["metal"], re.S)[0], ""), off["metal"])
        # Starter-only scenes have no emitter to report.
        for path in sorted((ROOT / "fixtures").glob("*.json")):
            self.assertNotIn("scene_emitter_part", lib.compose(lib.load_json(path), self.pkg, part_hooks=True)["metal"])

    def test_emitter_that_names_parts_needs_firefly_part(self):
        parts = self.pkg.components["firefly.emitter"]["parts"]
        self.assertEqual([p.get("id", p.get("ids")) for p in parts], [0, [1, 63]])
        self.assertEqual(max(c["max"] for c in self.pkg.components["firefly.emitter"]["controls"] if c["name"] == "count"), 64)
        with tempfile.TemporaryDirectory() as tmp:
            for name in (lib.PACKAGE_FILE, lib.PRESETS_FILE, "components", "fixtures", "extensions"):
                src = ROOT / name
                (shutil.copytree if src.is_dir() else shutil.copy)(src, Path(tmp) / name)
            src = Path(tmp) / "extensions/fireflies/components/firefly.emitter/firefly.metal"
            src.write_text(src.read_text().replace("int firefly_part(", "int firefly_pick(", 1))
            with self.assertRaisesRegex(Invalid, r"a emitter that names parts needs int firefly_part\(\)"):
                lib.check_package(Path(tmp), [fireflies.REF])


@unittest.skipUnless(shutil.which("clang++"), "clang++ not installed")
class CpuAndCompile(unittest.TestCase):
    def test_run(self):
        r = subprocess.run([str(HERE / "check/run.zsh")], capture_output=True, text=True, env=os.environ)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("fireflies checks ok", r.stdout)


if __name__ == "__main__":
    unittest.main()
