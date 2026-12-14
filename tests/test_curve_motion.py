"""Offline Director world v1 curve sampling checks."""

import math
from pathlib import Path
import random
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import aetherlib as lib  # noqa: E402

EXAMPLES = ROOT / "extensions/connected/examples"
MOTION = "seed_rest"
AXES = ("fwd", "up", "right")
START, END = 3.5, 7.0
CURVE = {
    "p0": [1.25, -0.5, 2.0],
    "p1": [4.5, 0.75, -1.0],
    "v0": [0.2, -0.4, 0.5],
    "v1": [1.2, 0.3, -0.7],
    "lift_m": 0.85,
}


def mix(a, b, u):
    return [(1 - u) * x + u * y for x, y in zip(a, b)]


def unit(v):
    return [x / math.hypot(*v) for x in v]


def projected_up(fwd, up):
    dot = sum(f * a for f, a in zip(fwd, up))
    return unit([a - dot * f for f, a in zip(fwd, up)])


def curve_position(curve, t):
    """Evaluate the equivalent cubic Bézier by successive linear interpolation."""
    duration = END - START
    u = (t - START) / duration
    p0, p1 = curve["p0"], curve["p1"]
    points = [
        p0,
        [p + v * duration / 3 for p, v in zip(p0, curve["v0"])],
        [p - v * duration / 3 for p, v in zip(p1, curve["v1"])],
        p1,
    ]
    while len(points) > 1:
        points = [mix(a, b, u) for a, b in zip(points, points[1:])]
    x, y, z = points[0]
    return [x, y + curve["lift_m"] * (4 * u * (1 - u)) ** 2, z]


class CurveMotion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.project = lib.load_json(EXAMPLES / "the-last-ferry.json")
        cls.template = lib.load_json(EXAMPLES / "worlds/the-last-ferry.json")
        cls.pkg = lib.check_package(ROOT, list(cls.project["extensions"]))
        cls.deck = cls.template["tracks"][MOTION][0]["target"]

    def world(self, *actions):
        return dict(self.template, tracks={MOTION: list(actions)}, contacts={})

    def cpu(self, *actions):
        world = self.world(*actions)
        return lib._Cpu(self.pkg, lib.resolve(self.project, self.pkg, world), world)

    def action(self, kind, curve=CURVE):
        action = {"kind": kind, "start_s": START, "end_s": END, "curve": curve}
        if kind in ("skip", "settle", "turn"):
            action["target"] = self.deck
        else:
            action["velocity_mps"] = [-0.4, -0.3, 0.1]
        return action

    def assert_vector(self, actual, expected, tol=1e-10):
        self.assertLessEqual(math.dist(actual, expected), tol, (actual, expected))

    def test_fixed_axes_actions_at_shuffled_seeks_and_endpoints(self):
        rng = random.Random(611)
        step = 1e-6
        times = [rng.uniform(START, END) for _ in range(16)]
        times += [START, START + step, (START + END) / 2, END - step, END, END + 2]
        rng.shuffle(times)
        follower = {"kind": "release", "start_s": END + 3, "velocity_mps": [0, 0, 0]}
        for kind in ("skip", "sink", "release"):
            curve = dict(CURVE, lift_m=-0.85 if kind == "sink" else 0.85)
            cpu = self.cpu(self.action(kind, curve), follower)
            entry = cpu.pose(MOTION, START - step)
            for t in times:
                with self.subTest(kind=kind, time=t):
                    pose = cpu.pose(MOTION, t)
                    self.assert_vector(pose["pos"], curve_position(curve, min(t, END)))
                    for axis in AXES:
                        self.assert_vector(pose[axis], entry[axis])
            for time, delta, velocity in ((START, step, curve["v0"]), (END, -step, curve["v1"])):
                p = cpu.pose(MOTION, time)["pos"]
                near = cpu.pose(MOTION, time + delta)["pos"]
                measured = [(b - a) / delta for a, b in zip(p, near)]
                self.assert_vector(measured, velocity, tol=1e-5)

    def test_settle_blends_to_live_deck_and_rides_after_end(self):
        cpu = self.cpu(self.action("settle"))
        entry = cpu.base(MOTION, START)
        for u in (0, 0.23, 0.72, 0.999):
            t = START + (END - START) * u
            pose = cpu.pose(MOTION, t)
            deck = cpu.anchor(self.deck, t)
            weight = u * u * (3 - 2 * u)
            fwd = unit(mix(entry["fwd"], deck["fwd"], weight))
            up = projected_up(fwd, mix(entry["up"], deck["up"], weight))
            self.assert_vector(pose["pos"], curve_position(CURVE, t))
            self.assert_vector(pose["fwd"], fwd)
            self.assert_vector(pose["up"], up)
        self.assertGreater(math.dist(cpu.anchor(self.deck, END)["pos"], cpu.anchor(self.deck, END + 2)["pos"]), 0.01)
        for t in (END, END + 2):
            self.assertEqual(cpu.pose(MOTION, t), cpu.anchor(self.deck, t))

    def test_turn_blends_to_curve_tangent_and_coasts_along_exit_velocity(self):
        cpu = self.cpu(self.action("turn"))
        entry = cpu.base(MOTION, START)
        step = 1e-5
        for u in (0.15, 0.37, 0.61, 0.93):
            t = START + (END - START) * u
            before, after = curve_position(CURVE, t - step), curve_position(CURVE, t + step)
            tangent = unit([b - a for a, b in zip(before, after)])
            weight = u * u * (3 - 2 * u)
            fwd = unit(mix(entry["fwd"], tangent, weight))
            up = projected_up(fwd, mix(entry["up"], projected_up(tangent, [0, 1, 0]), weight))
            pose = cpu.pose(MOTION, t)
            self.assert_vector(pose["pos"], curve_position(CURVE, t))
            self.assert_vector(pose["fwd"], fwd, tol=1e-8)
            self.assert_vector(pose["up"], up, tol=1e-8)
        for dt in (0, 0.125, 2.5):
            pose = cpu.pose(MOTION, END + dt)
            self.assert_vector(pose["pos"], [p + v * dt for p, v in zip(CURVE["p1"], CURVE["v1"])])
            self.assert_vector(pose["fwd"], unit(CURVE["v1"]))

    def test_turn_uses_entry_axes_at_zero_tangent(self):
        curve = dict(CURVE, p1=CURVE["p0"], v0=[0, 0, 0], v1=[0, 0, 0], lift_m=0)
        cpu = self.cpu(self.action("turn", curve))
        entry = cpu.base(MOTION, START)
        for t in (START, (START + END) / 2, END, END + 1):
            pose = cpu.pose(MOTION, t)
            self.assert_vector(pose["pos"], curve["p0"])
            for axis in AXES:
                self.assert_vector(pose[axis], entry[axis])

        # Opposing endpoint velocities cancel at the midpoint, although v1 is nonzero.
        reversal = dict(curve, v0=[-2, 0, 0], v1=[2, 0, 0], lift_m=0.5)
        cpu = self.cpu(self.action("turn", reversal))
        t = (START + END) / 2
        pose = cpu.pose(MOTION, t)
        self.assert_vector(pose["pos"], curve_position(reversal, t))
        for axis in AXES:
            self.assert_vector(pose[axis], entry[axis])

    def test_curved_settle_can_query_target_with_a_future_legacy_action(self):
        world = self.world(self.action("settle"))
        world["tracks"]["float"] = [{"kind": "release", "start_s": END + 1,
                                     "end_s": END + 3, "velocity_mps": [.5, 0, 0]}]
        lib.compose(self.project, self.pkg, world=world)
        for t in (END + 2, END, END + .5):
            deck = lib.sample_pose(self.project, self.pkg, world, **self.deck, t=t)
            self.assertEqual(lib.sample_pose(self.project, self.pkg, world, MOTION, t=t), deck)

    def test_mixed_track_seeks_use_explicit_exit_velocity_for_legacy_join(self):
        lead = {"kind": "release", "start_s": START - 1, "end_s": START, "velocity_mps": [0, 0, 0.5]}
        tail = {"kind": "turn", "start_s": END, "end_s": END + 2, "target": self.deck}
        curved = self.action("release")
        world = self.world(lead, curved, tail)
        cpu = self.cpu(lead, curved, tail)
        self.assert_vector(cpu.entry(MOTION, 2)[1], CURVE["v1"])
        for t in (END + 0.6, START, END - 0.03, START - 0.4, END):
            with self.subTest(time=t):
                pose = lib.sample_pose(self.project, self.pkg, world, MOTION, t=t)
                self.assertEqual(pose, cpu.pose(MOTION, t))
        self.assert_vector(cpu.pose(MOTION, START)["pos"], CURVE["p0"])
        step = 1e-6
        join = lib.sample_pose(self.project, self.pkg, world, MOTION, t=END)["pos"]
        after = lib.sample_pose(self.project, self.pkg, world, MOTION, t=END + step)["pos"]
        self.assert_vector(join, CURVE["p1"])
        self.assert_vector([(b - a) / step for a, b in zip(join, after)], CURVE["v1"], tol=1e-5)


if __name__ == "__main__":
    unittest.main()
