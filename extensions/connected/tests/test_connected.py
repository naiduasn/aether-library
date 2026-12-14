"""Offline checks for aether.connected: Director world v1, tracks, contacts, rings, wind binding and width.

No GPU, no render. The worlds under examples/worlds/ were produced by Aether's director.connected.prepare;
the revisions below edit them the way Director would, so these tests run without an Aether checkout.
"""

import copy
import importlib.util
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
import aetherlib as lib  # noqa: E402

EX = ROOT / "extensions/connected/examples"
BASELINE = "08e5d17a44c53c4f5614ba48241ef9afde30bcf1"


def load(name):
    project = lib.load_json(EX / f"{name}.json")
    return project, lib.load_json(EX / "worlds" / f"{name}.json")


def package(project):
    return lib.check_package(ROOT, list(project["extensions"]))


def dist(a, b):
    return math.dist(a, b)


def ferry_revision(world, gust):
    """What Director produces after the creator moves the gust: lift = gust + 0.5, land = lift + 3.5."""
    w = copy.deepcopy(world)
    lift, land = gust + .5, gust + 4.
    w["cues"].update(gust=gust, lift=lift, land=land)
    settle, ride = w["tracks"]["seed_rest"]
    settle.update(start_s=lift, end_s=land)
    ride.update(start_s=land)
    w["contacts"]["land"]["time_s"] = land
    return w


def two_skips(world):
    """The second touch sinks: the third skip is gone, its contact too; the touch3 cue stays defined."""
    w = copy.deepcopy(world)
    track = w["tracks"]["pebble_hand"]
    sink = track.pop()
    track.pop()
    sink["start_s"] = track[-1]["end_s"]
    track.append(sink)
    del w["contacts"]["touch3"]
    return w


class Legacy(unittest.TestCase):
    def test_legacy_projects_compose_exactly_as_at_baseline(self):
        try:
            source = subprocess.run(["git", "-C", str(ROOT), "show", f"{BASELINE}:tools/aetherlib.py"],
                                    capture_output=True, check=True, text=True).stdout
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("baseline commit not available")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "aetherlib_baseline.py"
            path.write_text(source)
            spec = importlib.util.spec_from_file_location("aetherlib_baseline", path)
            base = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(base)
        base.ROOT = ROOT
        projects = sorted([*ROOT.glob("fixtures/*.json"), *ROOT.glob("extensions/*/examples/*.json")])
        checked = 0
        for path in projects:
            project = lib.load_json(path)
            if "connected" in project:
                continue
            named = [f"{e}@{v}" for e, v in lib.project_extensions(project).items()]
            self.assertEqual(lib.compose(project), base.compose(project, base.check_package(ROOT, named)), path.name)
            checked += 1
        self.assertGreaterEqual(checked, 14)

    def test_legacy_glow_keeps_960(self):
        project = lib.load_json(ROOT / "extensions/fireflies/examples/one-wish.json")
        self.assertIn("* 960.), depth)", lib.compose(project)["metal"])

    def test_connected_and_legacy_never_mix(self):
        ferry, world = load("the-last-ferry")
        with self.assertRaisesRegex(lib.Invalid, "needs a Director world"):
            lib.compose(ferry)
        legacy = lib.load_json(ROOT / "fixtures/wait-for-me.json")
        with self.assertRaisesRegex(lib.Invalid, "only to a connected project"):
            lib.compose(legacy, world=world)


class World(unittest.TestCase):
    def setUp(self):
        self.project, self.world = load("the-last-ferry")
        self.pkg = package(self.project)

    def rejects(self, pattern, world=None, project=None):
        with self.assertRaisesRegex(lib.Invalid, pattern):
            lib.compose(project or self.project, self.pkg, world=world or self.world)

    def test_world_shape(self):
        for key, value, pattern in (("version", 2, "version 1"), ("width", 0, "width"), ("width", 960.0, "width"),
                                    ("order", ["sun"], "order"), ("cues", [], "cues")):
            self.rejects(pattern, dict(self.world, **{key: value}))
        w = copy.deepcopy(self.world)
        del w["cues"]["gust"]
        self.rejects("no time for cues", w)

    def test_compose_echoes_world_and_events(self):
        r = lib.compose(self.project, self.pkg, world=self.world)
        self.assertIs(r["world"], self.world)
        self.assertEqual(r["omitted"], [])
        (event,) = r["events"]
        self.assertEqual({k: event[k] for k in ("time_s", "subject", "target")}, self.world["contacts"]["land"])
        signal, world = load("the-signal")
        self.assertIn("* 960.0), depth)", lib.compose(signal, world=world)["metal"])

    def test_render_width_comes_from_the_world(self):
        signal, world = load("the-signal")
        metal = lib.compose(signal, world=dict(world, width=1920))["metal"]
        self.assertIn("* 1920.0), depth)", metal)
        self.assertNotIn("960", metal.split("scene_emitter_glow(ray.o")[-1])

    def test_bad_tracks_fail_before_metal(self):
        def track(*actions):
            w = copy.deepcopy(self.world)
            w["tracks"] = {"seed_rest": list(actions)}
            w["contacts"] = {}
            return w
        deck = {"instance": "boat", "anchor": "deck", "offset": [0, 0, 0]}
        lake = {"instance": "lake", "anchor": "surface", "offset": [0, 0, 0]}
        cases = [
            (track({"kind": "fly", "start_s": 1, "end_s": 2}), "kind must be one of"),
            (track({"kind": "settle", "start_s": 2, "end_s": 1, "target": deck}), "end_s must follow"),
            (track({"kind": "settle", "start_s": 1, "end_s": 2, "target": dict(deck, anchor="mast")}), "no anchor 'mast'"),
            (track({"kind": "settle", "start_s": 1, "end_s": 2, "target": dict(deck, instance="ghost")}), "unknown or inactive"),
            (track({"kind": "settle", "start_s": 1, "end_s": 2, "target": lake}), "needs a subject or"),
            (track({"kind": "skip", "start_s": 1, "end_s": 2, "target": lake, "height_m": .1}), "must be followed"),
            (track({"kind": "release", "start_s": 1, "end_s": 2}), "velocity_mps"),
            (track({"kind": "turn", "start_s": 1, "end_s": 2, "target": deck}), "needs speed_mps"),
            (track({"kind": "ride", "start_s": 1, "end_s": None, "target": deck},
                   {"kind": "release", "start_s": 3, "end_s": 4, "velocity_mps": [0, 0, 1]}), "open-ended"),
        ]
        for world, pattern in cases:
            self.rejects(pattern, world)
        w = track({"kind": "settle", "start_s": 1, "end_s": 2, "target": deck})
        w["tracks"]["float"] = [{"kind": "ride", "start_s": 0, "end_s": 12, "target": {"instance": "seed", "anchor": "origin", "offset": [0, 0, 0]}}]
        self.rejects("depends on itself", w)

    def test_bindings_are_checked(self):
        p = copy.deepcopy(self.project)
        seed = next(i for i in p["instances"] if i["id"] == "seed")
        seed["controls"] = {"offset_m": {"wind": "breeze"}}
        self.rejects("no local wind hook", project=p)
        p = copy.deepcopy(self.project)
        next(i for i in p["instances"] if i["id"] == "reed0")["controls"]["wind_mps"] = {"wind": "lake"}
        self.rejects("not a wind instance", project=p)
        p = copy.deepcopy(self.project)
        next(i for i in p["instances"] if i["id"] == "float")["controls"]["heading_rad"] = {"contact": "land"}
        self.rejects("contact binding needs", project=p)


class Ferry(unittest.TestCase):
    """Delay the gust one second: the seed still lands on the moving boat, linked sound follows, the rest stays."""

    def setUp(self):
        self.project, self.first = load("the-last-ferry")
        self.pkg = package(self.project)
        self.second = ferry_revision(self.first, 4.)

    def pose(self, world, instance, t, **kw):
        return lib.sample_pose(self.project, self.pkg, world, instance, t=t, **kw)

    def test_landing_and_sound_move_together(self):
        a = lib.compose(self.project, self.pkg, world=self.first)
        b = lib.compose(self.project, self.pkg, world=self.second)
        note = {s["instance"]: s for s in a["sound"]}, {s["instance"]: s for s in b["sound"]}
        self.assertEqual([n["landing_note"]["notes"][0]["start_sample"] for n in note], [336000, 384000])
        self.assertEqual([n["rustle"]["start_sample"] for n in note], [144000, 192000])
        self.assertEqual(note[1]["landing_note"]["events"], {"start_s": "land"})
        self.assertEqual(note[0]["lapping"], note[1]["lapping"])
        self.assertEqual(a["lock"], b["lock"])
        for iid in ("float", "boat", "camera", "lake", "seed_rest"):
            self.assertEqual(a["controls"][iid], b["controls"][iid])
        self.assertEqual(a["controls"]["breeze"]["gust0_arrival_s"] + 1, b["controls"]["breeze"]["gust0_arrival_s"])

    def test_seed_lands_on_the_deck_and_rides_it(self):
        for world, land in ((self.first, 7.), (self.second, 8.)):
            for t in (land, land + .5, land + 2., 11.9):
                seed = self.pose(world, "seed_rest", t)
                deck = self.pose(world, "boat", t, anchor="deck")
                for axis in ("pos", "right", "up", "fwd"):
                    self.assertLess(dist(seed[axis], deck[axis]), 1e-9, (t, axis))
            self.assertGreater(dist(self.pose(world, "boat", land, anchor="deck")["pos"],
                                    self.pose(world, "boat", 0., anchor="deck")["pos"]), .2)  # a moving target

    def test_locked_subjects_and_earlier_motion_are_unchanged(self):
        for t in [k * .25 for k in range(49)]:
            self.assertEqual(self.pose(self.first, "float", t), self.pose(self.second, "float", t))
        for t in [k * .25 for k in range(15)]:  # before the first lift at 3.5 s
            self.assertEqual(self.pose(self.first, "seed_rest", t), self.pose(self.second, "seed_rest", t))

    def test_release_speed_carries_into_turn_and_settle(self):
        v = [.3, .1, 0.]
        for kind in ("turn", "settle"):
            w = copy.deepcopy(self.first)
            track = w["tracks"]["seed_rest"]
            track[-1]["end_s"] = 8.
            track.extend([dict(kind="release", start_s=8., end_s=9., velocity_mps=v),
                          dict(kind=kind, start_s=9., end_s=11., target=track[0]["target"])])
            h = 1e-5
            at, after = [self.pose(w, "seed_rest", t)["pos"] for t in (9., 9. + h)]
            self.assertLess(dist([(b - a) / h for a, b in zip(at, after)], v), 1e-4)
            if kind == "turn":
                end, coast = [self.pose(w, "seed_rest", t)["pos"] for t in (11., 11.5)]
                self.assertAlmostEqual(dist(end, coast) * 2, math.hypot(*v))

    def test_turn_target_cycle(self):
        w = copy.deepcopy(self.first)
        w["contacts"] = {}
        w["tracks"]["seed_rest"] = [dict(kind="turn", start_s=1., end_s=2., speed_mps=1.,
                                        target={"instance": "seed", "anchor": "origin", "offset": [0, 0, 0]})]
        with self.assertRaisesRegex(lib.Invalid, "depends on itself"):
            self.pose(w, "seed_rest", 1.5)
        with self.assertRaisesRegex(lib.Invalid, "depends on itself"):
            lib.compose(self.project, self.pkg, world=w)

    def test_no_jumps_at_joins(self):
        h = 1e-4
        for world in (self.first, self.second):
            for t in (world["cues"]["lift"], world["cues"]["land"]):
                before, at, after = (self.pose(world, "seed_rest", t + d)["pos"] for d in (-h, 0, h))
                self.assertLess(dist(before, at), 1e-3)
                self.assertLess(dist(at, after), 1e-3)
                v0 = [(y - x) / h for x, y in zip(before, at)]
                v1 = [(y - x) / h for x, y in zip(at, after)]
                self.assertLess(dist(v0, v1), .02, t)  # C1 within the finite-difference step

    def test_seeks_repeat_exactly(self):
        times = [3.3, 9.1, 0., 7.0, 5.2, 11.9, 3.5]
        once = [self.pose(self.first, "seed_rest", t) for t in times]
        again = [self.pose(self.first, "seed_rest", t) for t in reversed(times)][::-1]
        self.assertEqual(once, again)

    def test_metal_carries_the_moving_target_and_wind(self):
        metal = lib.compose(self.project, self.pkg, world=self.first)["metal"]
        self.assertIn("Pose track_seed_rest(float t)", metal)
        self.assertIn("track_at(bob_motion(i_float, t)", metal)  # the deck is evaluated at shutter time
        self.assertIn("Pose pose_seed = track_seed_rest(t);", metal)
        define, undef = metal.index("#define BOTANY_LOCAL_WIND"), metal.index("#undef BOTANY_LOCAL_WIND")
        self.assertLess(define, metal.index("inline SurfaceHit botany_plant_hit"))
        self.assertLess(metal.index("inline SurfaceHit botany_plant_hit"), undef)
        self.assertEqual(metal.count("if (&c == &i_reed"), 4)
        self.assertIn("wind_velocity(wind_field_view(i_breeze), p.pos, t)", metal)


class Stones(unittest.TestCase):
    """Change the second skip to a sink: the third impact, ring and tap disappear; earlier ones stay."""

    def setUp(self):
        self.project, self.first = load("skipping-stones")
        self.pkg = package(self.project)
        self.second = two_skips(self.first)

    def test_contacts_touch_the_water(self):
        cpu = lib._Cpu(self.pkg, lib.resolve(self.project, self.pkg, self.first), self.first)
        for c in cpu.contacts():
            x, y, z = c["position_m"]
            self.assertLess(abs(y - cpu.height(x, z, c["time_s"])), 1e-12, c["id"])

    def test_revision_drops_ring_and_tap_together(self):
        a = lib.compose(self.project, self.pkg, world=self.first)
        b = lib.compose(self.project, self.pkg, world=self.second)
        self.assertEqual([e["id"] for e in a["events"]], ["touch1", "touch2", "touch3"])
        self.assertEqual([e["id"] for e in b["events"]], ["touch1", "touch2"])
        self.assertEqual(a["events"][:2], b["events"])
        self.assertIn("scene_contact_count() { return 3; }", a["metal"])
        self.assertIn("scene_contact_count() { return 2; }", b["metal"])
        self.assertEqual(b["omitted"], [{"instance": "tap3", "component": "sound.phrase", "reason": "contact touch3 is not in this take"}])
        self.assertNotIn("tap3", b["controls"])
        sa = {s["instance"]: s for s in a["sound"]}
        sb = {s["instance"]: s for s in b["sound"]}
        self.assertEqual(sorted(sb), ["lapping", "tap1", "tap2"])
        for iid in sb:
            self.assertEqual(sa[iid], sb[iid])
        self.assertEqual(a["lock"], b["lock"])
        self.assertEqual(lib.resolve(self.project, self.pkg, self.second).keys(), b["controls"].keys())

    def test_earlier_flight_is_unchanged_and_it_sinks(self):
        for t in [k * .05 for k in range(56)]:  # up to the second touch at 2.75 s
            self.assertEqual(lib.sample_pose(self.project, self.pkg, self.first, "pebble_hand", t=t),
                             lib.sample_pose(self.project, self.pkg, self.second, "pebble_hand", t=t))
        late = lib.sample_pose(self.project, self.pkg, self.second, "pebble_hand", t=9.)["pos"]
        self.assertLess(late[1], -.15)

    def test_rings_start_after_their_contact(self):
        cpu = lib._Cpu(self.pkg, lib.resolve(self.project, self.pkg, self.first), self.first)
        touch = cpu.contact("touch1")
        x, _, z = touch["position_m"]
        rings = lambda t: cpu._rings("rings", x + .0075, z, t)
        self.assertEqual(rings(touch["time_s"] - .001), 0.)
        self.assertEqual(rings(touch["time_s"]), 0.)
        self.assertLess(rings(touch["time_s"] + .05), -.003)

    def test_contact_must_end_its_action(self):
        w = copy.deepcopy(self.first)
        w["contacts"]["touch2"]["time_s"] = 2.5
        with self.assertRaisesRegex(lib.Invalid, "no settle or skip of pebble_hand reaches"):
            lib.compose(self.project, self.pkg, world=w)


class Signal(unittest.TestCase):
    """Switch the signal: the glider turns to the other group, the approach stays, the lights swap."""

    def setUp(self):
        self.project, self.left = load("the-signal")
        self.pkg = package(self.project)
        self.right = copy.deepcopy(self.left)
        self.right["tracks"]["glide"][1]["target"]["instance"] = "right_flies"
        self.flipped = copy.deepcopy(self.project)
        self.flipped["choices"]["side"] = "right"

    def pose(self, project, world, t):
        return lib.sample_pose(project, self.pkg, world, "glide", t=t)

    def test_turn_follows_the_chosen_group(self):
        fork, arrive = self.left["cues"]["fork"], self.left["cues"]["arrive"]
        for t in [k * .25 for k in range(int(fork * 4) + 1)]:
            self.assertEqual(self.pose(self.project, self.left, t), self.pose(self.flipped, self.right, t))
        for project, world, group, sign in ((self.project, self.left, "left_flies", -1), (self.flipped, self.right, "right_flies", 1)):
            end = self.pose(project, world, arrive)
            center = lib.sample_pose(project, self.pkg, world, group, anchor="center", offset=(0, .35, 0), t=arrive)
            self.assertLess(dist(end["pos"], center["pos"]), 1e-9)
            self.assertEqual(math.copysign(1, end["pos"][0]), sign)
            self.assertGreater(end["fwd"][0] * sign, .3)  # heading toward its side
        h = 1e-4
        a, b, c = (self.pose(self.project, self.left, fork + d)["pos"] for d in (-h, 0, h))
        self.assertLess(dist([(y - x) / h for x, y in zip(a, b)], [(y - x) / h for x, y in zip(b, c)]), .02)

    def test_lights_swap_with_the_choice(self):
        a = lib.compose(self.project, self.pkg, world=self.left)["controls"]
        b = lib.compose(self.flipped, self.pkg, world=self.right)["controls"]
        self.assertEqual((a["left_flies"]["peak_intensity"], a["right_flies"]["peak_intensity"]), (.004, 0.))
        self.assertEqual((b["left_flies"]["peak_intensity"], b["right_flies"]["peak_intensity"]), (0., .004))
        self.assertEqual(a["camera"], b["camera"])

    def test_turn_from_rest_starts_without_nan(self):
        start = self.left["tracks"]["glide"][0]["start_s"]
        p = self.pose(self.project, self.left, start)
        self.assertTrue(all(math.isfinite(x) for axis in p.values() for x in axis))


if __name__ == "__main__":
    unittest.main()
