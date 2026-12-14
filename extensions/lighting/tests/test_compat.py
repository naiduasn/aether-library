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
STARTER_DIGEST = "sha256:7d07513eee9c91c994bb82c2b2e878af1845dcc082004094d27dce317f1077fd"
RAIN = "fixtures/after-the-rain.json"
GLIDER = "fixtures/wait-for-me.json"
RIDGE = "extensions/landscapes/examples/cloud-ridge.json"
SIGNAL = "extensions/connected/examples/the-signal.json"
SHADE_SIGNATURE = "float3 shade(float2 uv, float t, constant SceneData& data)"

# Generated from the archived 37cad71c325f7d25545f9dfd9d64c8cb30966dc5 tree.
# Each pair covers the complete UTF-8 Metal source and the canonical JSON lock.
LEGACY_BASELINES = {
    RAIN: (
        "526e5fc67f434d5fd16a108c11fa7c537f1c524f6a8b6ff89fce082ca4396e5c",
        "15286459e61b5a2222ec15cedebc0591fdee071223cb32b68bd6c8734edf9cf6",
    ),
    GLIDER: (
        "c963ce5aa985feb72f7de703fb01e567add5ac49759826775f46a750dbc7ee87",
        "1f839e4c8cdbc82c96c5f13ed6bc2e3a13f95aa4d4dd913abe34103255560ae5",
    ),
    SIGNAL: (
        "8553c300a4d1d6012361e4a86579c029a370a940b1f9b12ec3025c8de5f4fcac",
        "417874d0e483b707c8b0a38f24be21979f5de3a901549a38340f7282bfbc60d5",
    ),
    "extensions/fireflies/examples/one-wish.json": (
        "583f5bee06f925ed7f82fdf3d06ee8b0c47fb954e2a1c8428380c8f71ad4b71a",
        "30f63d8448c887e9363baac75034fce3d70dc59a7a3395a1bd6c80bf2cecab00",
    ),
    RIDGE: (
        "a45b0ce846a3419d6129a9b2c618b023e9ec2c49889b59a47cd7a8c52762ab4c",
        "fb2abca4c240feef756ce1f6484b7b8ac3bc961a5506cfc41fb2e0545f9a0070",
    ),
    "extensions/motion/examples/released-in-the-gust.json": (
        "4a8d431043d572729596a3b5329a279473042b4aca2e9e59c2de0126c66e0e1e",
        "7789d199896efb8aacfb8851fca43d5a3e3c576550fdcdd1f7272826f1bd8bd0",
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
