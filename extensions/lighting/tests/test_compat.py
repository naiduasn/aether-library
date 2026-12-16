"""Offline composer compatibility checks for opt-in lighting."""

import hashlib
import json
from pathlib import Path
import sys
import unittest


ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
import aetherlib as lib  # noqa: E402


LIGHTING = "aether.lighting@0.1.0"
ILLUMINATION = "skyfill.illumination@0.1.0"
STARTER_DIGEST = "sha256:53cae806799fe594ec1e184d249990da5b60eb1fcb05aa4492084fbe52e90219"
RAIN = "fixtures/after-the-rain.json"
GLIDER = "fixtures/wait-for-me.json"
RIDGE = "extensions/landscapes/examples/cloud-ridge.json"
SIGNAL = "extensions/connected/examples/the-signal.json"
SHADE_SIGNATURE = "float3 shade(float2 uv, float t, constant SceneData& data)"

# Generated from the archived 37cad71c325f7d25545f9dfd9d64c8cb30966dc5 tree, then regenerated when subjects
# gained named parts (PaperSample.part). Rendered frames of both starter films stayed bit-identical.
# The fireflies baselines (one-wish, the-signal) were retaken again when firefly.emitter gained named parts and
# firefly_part(): only the digest comment and the added function differ, and rendered frames stayed bit-identical.
# cloud-ridge was retaken once more when landscape.surface gained landscape_part(); its rendered frames stayed identical.
# Each pair covers the complete UTF-8 Metal source and the canonical JSON lock.
LEGACY_BASELINES = {
    RAIN: (
        "2ffb5c4db9904487847c39228fb3cd9784241aee9b22ac5fce4e40e499d4b1b4",
        "3cd654aed1362d4777f3a6b5c8f87848ab505b0f95677094b1f2a7fe06395c87",
    ),
    GLIDER: (
        "fe3e8bcb5194d0bd24339e14b1026b19c549a73bb5002edf6e5dcf05d6e9258c",
        "24f0df139725cc09c21028ee18550b2a668dd188a1968ab14cd226b7707dd3fa",
    ),
    SIGNAL: (
        "cd4a3d579fd4ddb92a558ca641c853d6d29327865e18da7f921c62d823f1cb57",
        "384cf1423abb21f2ce2885aa56cf7bf90ed73b0d397744ce13ec035715e60bc1",
    ),
    "extensions/fireflies/examples/one-wish.json": (
        "b56d5b6df7c726eb8fd9beaedcfc46fc847bba0ac7dd81d0f2c03558cb300734",
        "a78823aae04ce8da28a0bcf885b42f8d1791a551d54a7cf1f7b18c8cb2836357",
    ),
    RIDGE: (
        "bdf94478ecb34d3cd67502b1dcdaaf4302908eba3b451e3bf08e9343b462a225",
        "64ac9b5848cb93083b31ea7ebfe01882a5432e8d71e695e8c34db68a76608487",
    ),
    "extensions/motion/examples/released-in-the-gust.json": (
        "341c33e0fcfb28972a2a3b91151e3d38f7649d05baa2c13e8a6586d51b75274b",
        "0f1f7fc773ea34cbf1f9171e669435c5f882fe26e8f74ea4b94042306c2f129d",
    ),
}


def camera_pose_calls(metal):
    shade = metal.rsplit("float3 shade(", 1)[1]
    prefixes = ("Pose pose_", "Pose anchor ", "Pose origin ", "CameraRay ray ")
    return [line.strip() for line in shade.splitlines() if line.strip().startswith(prefixes)]


def add_illumination(project):
    project.setdefault("extensions", []).append(LIGHTING)
    project["instances"].append({"id": "skyfill", "component": ILLUMINATION})


class Compatibility(unittest.TestCase):
    def test_starter_package_pin(self):
        self.assertEqual(lib.package_digest(ROOT), STARTER_DIGEST)

    def assert_baseline(self, project, result, hashes):
        expected_source, expected_lock = hashes
        self.assertEqual(hashlib.sha256(result["metal"].encode("utf-8")).hexdigest(), expected_source)
        lock_bytes = json.dumps(
            result["lock"], sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        self.assertEqual(hashlib.sha256(lock_bytes).hexdigest(), expected_lock)
        self.assertEqual(result["lock"], project["library"])

    def test_legacy_projects_match_pre_lighting_source_and_lock(self):
        for name, hashes in LEGACY_BASELINES.items():
            with self.subTest(project=name):
                path = ROOT / name
                project = lib.load_json(path)
                result = lib.compose(project, world=lib.example_world(path))
                self.assert_baseline(project, result, hashes)

    def test_loading_lighting_does_not_opt_in_legacy_projects(self):
        for name, hashes in LEGACY_BASELINES.items():
            with self.subTest(project=name):
                path = ROOT / name
                project = lib.load_json(path)
                pkg = lib.check_package(ROOT, [*project.get("extensions", []), LIGHTING])
                result = lib.compose(project, pkg, world=lib.example_world(path))
                self.assert_baseline(project, result, hashes)

    def test_selected_illumination_requires_a_declared_extension(self):
        project = lib.load_json(ROOT / RAIN)
        add_illumination(project)
        del project["extensions"]
        pkg = lib.check_package(ROOT, [LIGHTING])
        with self.assertRaisesRegex(lib.Invalid, "does not name"):
            lib.compose(project, pkg, pinned=False)
        with self.assertRaisesRegex(lib.Invalid, "unknown component"):
            lib.compose(project, pinned=False)

    def test_opt_in_preserves_camera_pose_calls_and_existing_pins(self):
        extension_id = LIGHTING.split("@")[0]
        for name in (RAIN, GLIDER, SIGNAL):
            with self.subTest(project=name):
                path = ROOT / name
                project = lib.load_json(path)
                world = lib.example_world(path)
                legacy = lib.compose(project, world=world)
                add_illumination(project)
                if world is not None:
                    world["order"].append("skyfill")
                pkg = lib.check_package(ROOT, project["extensions"])
                component = pkg.find(ILLUMINATION)
                self.assertEqual(component["kind"], "illumination")
                self.assertEqual(component["attach"], {})
                with self.assertRaisesRegex(lib.Invalid, "library pin differs"):
                    lib.compose(project, pkg, world=world)
                selected = lib.compose(project, pkg, pinned=False, world=world)
                self.assertEqual(selected["controls"]["skyfill"], {
                    ctrl["name"]: ctrl["default"] for ctrl in component["controls"]
                })
                expected_lock = legacy["lock"]
                self.assertEqual(selected["lock"], {
                    **expected_lock,
                    "components": {
                        **expected_lock["components"],
                        component["id"]: f"{ILLUMINATION} {component['digest']}",
                    },
                    "extensions": {
                        **expected_lock.get("extensions", {}),
                        extension_id: f"{LIGHTING} {pkg.extensions[extension_id]['digest']}",
                    },
                })
                metal = selected["metal"]
                self.assertIn(f"// {ILLUMINATION} {component['digest']}\n", metal)
                self.assertIn("float3 skyfill_lake(", metal)
                self.assertIn(SHADE_SIGNATURE, metal)
                shade = metal.rsplit(SHADE_SIGNATURE, 1)[1]
                self.assertIn("skyfill_light(i_skyfill, L, t)", shade)
                self.assertRegex(shade, r"skyfill_lake\(i_\w+, i_skyfill, ray\.o, ray\.d, t, L,")
                legacy_calls = camera_pose_calls(legacy["metal"])
                self.assertTrue(legacy_calls)
                self.assertEqual(camera_pose_calls(metal), legacy_calls)
                if name == SIGNAL:
                    glow_call = next(
                        line.strip() for line in legacy["metal"].splitlines()
                        if "col += scene_emitter_glow(" in line
                    )
                    self.assertIn(glow_call, shade)
                project["library"] = selected["lock"]
                self.assertEqual(lib.compose(project, world=world), selected)

    def test_at_most_one_illumination_instance(self):
        project = lib.load_json(ROOT / RAIN)
        add_illumination(project)
        project["instances"].append({"id": "second_fill", "component": ILLUMINATION})
        with self.assertRaisesRegex(lib.Invalid, "illumination instances"):
            lib.compose(project, pinned=False)

    def test_illumination_requires_lake_surface(self):
        project = lib.load_json(ROOT / RIDGE)
        add_illumination(project)
        with self.assertRaisesRegex(lib.Invalid, r"lake\.surface"):
            lib.compose(project, pinned=False)


if __name__ == "__main__":
    unittest.main()
