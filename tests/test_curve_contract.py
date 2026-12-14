"""Black-box contract for Director action curves: validation, uncurved identity and mixed Metal. No GPU."""

import copy
import math
from pathlib import Path
import re
import subprocess
import sys
import types
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import aetherlib as lib  # noqa: E402

BASELINE = "37cad71c325f7d25545f9dfd9d64c8cb30966dc5"  # the merge this feature branched from
EX = ROOT / "extensions/connected/examples"
CURVE = {"p0": [.11, .52, .13], "p1": [.61, .72, .23], "v0": [.2, .1, 0], "v1": [.3, 0, .1], "lift_m": .25}


def load(name):
    project = lib.load_json(EX / f"{name}.json")
    pkg = lib.check_package(ROOT, list(project["extensions"]))
    return project, lib.load_json(EX / "worlds" / f"{name}.json"), pkg


def curved(world, motion, k, curve=CURVE, **action):
    w = copy.deepcopy(world)
    w["tracks"][motion][k].update(action, curve=copy.deepcopy(curve))
    return w


class Validation(unittest.TestCase):
    def setUp(self):
        self.project, self.world, self.pkg = load("the-signal")

    def compose(self, world):
        return lib.compose(self.project, self.pkg, world=world)

    def rejects(self, world):
        with self.assertRaises(lib.Invalid):
            self.compose(world)

    def test_version_flag(self):
        self.assertEqual(lib.DIRECTOR_CURVES, 1)

    def test_well_formed_curves_are_accepted(self):
        # Positive control for every rejection below; ints, zero, negative and positive lift are all numbers.
        for curve in (CURVE, dict(CURVE, p0=[0, 1, 0], v0=[0, 0, 0], lift_m=0), dict(CURVE, lift_m=-.2)):
            with self.subTest(curve=curve):
                self.compose(curved(self.world, "glide", 1, curve))

    def test_curve_must_be_exactly_the_five_keys(self):
        bad = [None, True, 1, "curve", [], list(CURVE), {}, dict(CURVE, extra=0)]
        bad += [{k: v for k, v in CURVE.items() if k != missing} for missing in CURVE]
        for curve in bad:
            with self.subTest(curve=curve):
                self.rejects(curved(self.world, "glide", 1, curve))

    def test_vectors_are_three_finite_numbers(self):
        bad = [None, 1., "123", {}, (1, 2, 3), [], [1, 2], [1, 2, 3, 4], [1, 2, True], [1, 2, "3"],
               [1, 2, None], [1, 2, [3]], [1, 2, math.nan], [math.inf, 2, 3], [1, -math.inf, 3], [1, 2, 10 ** 400]]
        for key in ("p0", "p1", "v0", "v1"):
            for value in bad:
                with self.subTest(key=key, value=value):
                    self.rejects(curved(self.world, "glide", 1, dict(CURVE, **{key: value})))

    def test_lift_is_a_finite_scalar(self):
        for value in (None, True, "1", [1], {}, math.nan, math.inf, -math.inf, 10 ** 400):
            with self.subTest(value=value):
                self.rejects(curved(self.world, "glide", 1, dict(CURVE, lift_m=value)))

    def test_end_must_be_finite_and_after_start(self):
        start = self.world["tracks"]["glide"][1]["start_s"]
        for end in (None, start, start - 1, start + 1.e-9, 1.e40, True, "9", math.nan, math.inf, 10 ** 400):
            with self.subTest(end=end):
                self.rejects(curved(self.world, "glide", 1, end_s=end))
        w = curved(self.world, "glide", 1)
        del w["tracks"]["glide"][1]["end_s"]
        self.rejects(w)

    def test_open_ended_release_cannot_curve(self):
        w = copy.deepcopy(self.world)
        start = w["tracks"]["glide"][1]["start_s"]
        w["tracks"]["glide"][1] = {"kind": "release", "start_s": start, "velocity_mps": [0, 0, .1]}
        self.compose(w)  # open-ended is fine without a curve
        self.rejects(curved(w, "glide", 1))
        self.compose(curved(w, "glide", 1, end_s=start + 1))

    def test_ride_cannot_curve(self):
        project, world, pkg = load("the-last-ferry")
        for extra in ({}, {"end_s": world["tracks"]["seed_rest"][1]["start_s"] + 1}):
            with self.subTest(extra=extra), self.assertRaises(lib.Invalid):
                lib.compose(project, pkg, world=curved(world, "seed_rest", 1, **extra))

    def test_water_contacts_still_check_curved_endpoints(self):
        project, world, pkg = load("skipping-stones")
        plain = lib.compose(project, pkg, world=world)
        points = [e["position_m"] for e in plain["events"]]
        self.assertGreater(len({p[1] for p in points}), 1)
        for action, point in zip(world["tracks"]["pebble_hand"], points):
            action["curve"] = dict(CURVE, p1=point.copy())
        before = copy.deepcopy(world)
        result = lib.compose(project, pkg, world=world)
        self.assertEqual(world, before)
        self.assertEqual(result["world"], before)
        for key in ("events", "sound", "lock", "controls"):
            self.assertEqual(result[key], plain[key])
        world["tracks"]["pebble_hand"][0]["curve"]["p1"][1] += .01
        with self.assertRaisesRegex(lib.Invalid, "from the water"):
            lib.compose(project, pkg, world=world)

    def test_settle_and_sink_can_curve(self):
        for name, motion, k in (("the-last-ferry", "seed_rest", 0), ("skipping-stones", "pebble_hand", 3)):
            project, world, pkg = load(name)
            if name == "the-last-ferry":
                world["contacts"] = {}  # an arbitrary p1 need not reach the water
            with self.subTest(name):
                lib.compose(project, pkg, world=curved(world, motion, k))


class Identity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            source = subprocess.run(["git", "-C", str(ROOT), "show", f"{BASELINE}:tools/aetherlib.py"],
                                    capture_output=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError):
            raise unittest.SkipTest("baseline commit not available")
        cls.base = types.ModuleType("aetherlib_curve_baseline")
        cls.base.__file__ = lib.__file__
        exec(compile(source, "aetherlib_curve_baseline.py", "exec"), vars(cls.base))

    def baseline(self, path, world=None):
        """Compose the installed pins with the baseline loader."""
        base = self.base
        project = base.load_json(path)
        named = [f"{e}@{v}" for e, v in base.project_extensions(project).items()]
        return base.compose(project, base.check_package(base.ROOT, named), world=world or base.example_world(path))

    def test_every_uncurved_project_is_byte_identical(self):
        paths = sorted([*ROOT.glob("fixtures/*.json"), *ROOT.glob("extensions/*/examples/*.json")])
        kinds = set()
        for path in paths:
            with self.subTest(path.name):
                project = lib.load_json(path)
                named = [f"{e}@{v}" for e, v in lib.project_extensions(project).items()]
                now = lib.compose(project, lib.check_package(ROOT, named), world=lib.example_world(path))
                then = self.baseline(path)
                self.assertEqual((now["metal"] or "").encode(), (then["metal"] or "").encode())
                self.assertEqual(lib.canonical(now), self.base.canonical(then))
                kinds.add("connected" in project)
        self.assertEqual(kinds, {True, False})

    def test_mixed_tracks_keep_uncurved_actions_and_define_what_they_call(self):
        for name, motion, k in (("the-signal", "glide", 1), ("skipping-stones", "pebble_hand", 3)):
            with self.subTest(name):
                project, world, pkg = load(name)
                plain = lib.compose(project, pkg, world=world)["metal"]
                mixed = lib.compose(project, pkg, world=curved(world, motion, k))["metal"]
                self.assertNotEqual(mixed, plain)

                def body(metal):
                    return re.search(rf"^Pose track_{motion}\(float t\) \{{\n(.*?)^\}}", metal, re.M | re.S)[1]

                # One return per action: only the curved (last) one may change.
                old, new = (re.findall(r"return .*?;", body(m)) for m in (plain, mixed))
                self.assertEqual(new[:-1], old[:-1])
                self.assertNotEqual(new[-1], old[-1])
                called = set(re.findall(r"\b(track_\w+)\(", mixed))
                defined = set(re.findall(r"^\w+ (track_\w+)\(", mixed, re.M))
                self.assertEqual(called - defined, set())
                # The curve's data reaches the shader, and composing it leaves no state behind.
                self.assertIn("float3(0.61, 0.72, 0.23)", new[-1])
                self.assertEqual(lib.compose(project, pkg, world=world)["metal"], plain)
                self.assertEqual(plain, self.baseline(EX / f"{name}.json", world)["metal"])


if __name__ == "__main__":
    unittest.main()
