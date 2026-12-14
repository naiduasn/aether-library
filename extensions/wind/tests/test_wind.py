"""Deterministic CPU checks for extensions/wind. No GPU, no rendering.

Run: .venv/bin/python -m unittest discover -s extensions/wind/tests
"""
import copy
import json
import math
import random
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

EXT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(EXT / "tools"))
import wind  # noqa: E402
import aetherlib  # noqa: E402  (put on the path by wind)

STARTER_DIGEST = "sha256:7d07513eee9c91c994bb82c2b2e878af1845dcc082004094d27dce317f1077fd"
M = wind.load()


def field(preset=None, controls=None, gusts=None, cues=None):
    return wind.pack(M, *wind.resolve(M, preset, controls, gusts, cues))


CALM = {"turbulence": 0, "shear_exponent": 0}
ONE_GUST = [{"arrival_s": 2.0, "peak_mps": 4.0, "front_speed_mps": 5.0, "rise_s": 0.5, "decay_s": 1.0}]


class Package(unittest.TestCase):
    def test_starter_digest_unchanged(self):
        self.assertEqual(aetherlib.package_digest(), STARTER_DIGEST)

    def test_manifest_presets_examples_and_digest(self):
        wind.check(M)
        self.assertGreaterEqual(len(M["presets"]), 4)
        self.assertEqual(len(M["examples"]), 2)

    def test_tampered_source_fails_digest(self):
        with tempfile.TemporaryDirectory() as d:
            for p in ["extension.json", "wind.metal", "examples"]:
                src = EXT / p
                (shutil.copytree if src.is_dir() else shutil.copy)(src, Path(d) / p)
            wind.check(folder=d)
            (Path(d) / "wind.metal").write_text((EXT / "wind.metal").read_text() + "\n// edit\n")
            with self.assertRaisesRegex(wind.Invalid, "digest"):
                wind.check(folder=d)

    def test_metal_compiles_offline(self):
        if subprocess.run(["xcrun", "-sdk", "macosx", "metal", "-v"], capture_output=True).returncode:
            self.skipTest("Metal Toolchain not installed")
        with tempfile.TemporaryDirectory() as d:
            subprocess.run(["xcrun", "-sdk", "macosx", "metal", "-std=metal3.0", "-Werror", "-c",
                            str(EXT / "wind.metal"), "-o", str(Path(d) / "wind.air")], check=True)


class InvalidInputs(unittest.TestCase):
    def bad(self, **kw):
        with self.assertRaises(wind.Invalid):
            wind.resolve(M, **kw)

    def test_rejections(self):
        self.bad(preset="hurricane")
        self.bad(controls={"gale": 1})
        self.bad(controls={"speed_mps": 31})
        self.bad(controls={"speed_mps": -0.1})
        self.bad(controls={"speed_mps": float("nan")})
        self.bad(controls={"speed_mps": float("inf")})
        self.bad(controls={"speed_mps": True})
        self.bad(controls={"speed_mps": "2"})
        self.bad(controls={"origin": [0, 0]})
        self.bad(controls={"seed": 1.5})
        self.bad(controls={"seed": -1})
        self.bad(controls={"seed": 65536})
        self.bad(gusts=[{}] * 5)
        self.bad(gusts=[{"gustiness": 1}])
        self.bad(gusts=[{"front_speed_mps": 0}])
        self.bad(gusts=[{"arrival_s": {"cue": "nowhere"}}], cues={"here": 1.0})
        self.bad(gusts={"arrival_s": 1})
        with self.assertRaises(wind.Invalid):
            wind.probe(field(), [("v", 0, 0, 0, float("nan"))])

    def test_cue_resolves(self):
        _, g = wind.resolve(M, "dandelion-gust", gusts=[{"arrival_s": {"cue": "pop"}}], cues={"pop": 7.5})
        self.assertEqual(g[0]["arrival_s"], 7.5)
        self.assertEqual(g[0]["peak_mps"], 5.0)  # merged onto the preset gust

    def test_metal_guards_survive_unvalidated_values(self):
        raw = field(controls=CALM, gusts=ONE_GUST)
        # front_speed_mps 0, rise 0, decay 0, scale 0, ref 0 straight into the struct.
        raw[5] = 0.0
        raw[8] = 0.0
        raw[11 + 2:11 + 5] = [0.0, 0.0, 0.0]
        rows = wind.probe(raw, [("v", x, 1, 0, t) for x in (0, 1, 50) for t in (0, 2, 3, 100)])
        self.assertTrue(all(math.isfinite(v) for r in rows for v in r))


class Field(unittest.TestCase):
    def test_steady_is_exact_and_heading_follows_y_up_convention(self):
        f = field(controls={**CALM, "speed_mps": 3.0})
        for r in wind.probe(f, [("v", x, y, z, t) for x, y, z, t in [(0, 0, 0, 0), (-500, 40, 9, 123.4), (7, 1, -3, -50)]]):
            self.assertEqual(r, [3.0, 0.0, 0.0])
        vx, vy, vz = wind.probe(field(controls={**CALM, "speed_mps": 2.0, "heading_deg": 90}), [("v", 0, 0, 0, 0)])[0]
        self.assertAlmostEqual(vx, 0, places=6)
        self.assertEqual((vy, vz), (0.0, 2.0))

    def test_gust_front_travels_downwind(self):
        f = field(controls={**CALM, "speed_mps": 1.0}, gusts=ONE_GUST)
        for d in (0.0, 10.0, -10.0):
            for z in (0.0, 40.0):  # across-wind position does not change arrival
                arr = wind.probe(f, [("a", 0, d, 1, z)])[0][0]
                self.assertAlmostEqual(arr, 2.0 + d / 5.0, places=5)
                before, peak, after = wind.probe(f, [("e", 0, d, 1, z, arr - 1e-3), ("e", 0, d, 1, z, arr + 0.5),
                                                     ("e", 0, d, 1, z, arr + 1.5)])
                self.assertEqual(before[0], 0.0)
                self.assertAlmostEqual(peak[0], 1.0, places=5)
                self.assertAlmostEqual(after[0], math.exp(-1), places=5)
                self.assertAlmostEqual(wind.probe(f, [("v", d, 1, z, arr + 0.5)])[0][0], 5.0, places=4)

    def test_envelope_is_continuous(self):
        f = field(controls=CALM, gusts=ONE_GUST)
        ts = [2.0 + k * 1e-3 for k in range(-20, 2000)]
        e = [r[0] for r in wind.probe(f, [("e", 0, 0, 0, 0, t) for t in ts])]
        self.assertLess(max(abs(a - b) for a, b in zip(e, e[1:])), 0.01)

    def test_lateral_band(self):
        f = field(controls=CALM, gusts=[{**ONE_GUST[0], "lateral_offset_m": 5.0, "lateral_width_m": 4.0}])
        c, side, far = wind.probe(f, [("e", 0, 0, 0, z, 2.5) for z in (5.0, 9.0, 30.0)])
        self.assertAlmostEqual(c[0], 1.0, places=5)
        self.assertAlmostEqual(side[0], math.exp(-1), places=5)
        self.assertLess(far[0], 1e-10)

    def test_seek_and_repeat_are_exact(self):
        f = field("valley-crossing")
        rnd = random.Random(3)
        qs = [("v", rnd.uniform(-80, 80), rnd.uniform(0, 30), rnd.uniform(-80, 80), rnd.uniform(0, 20)) for _ in range(60)]
        qs += [("l", *q[1:], 0.7) for q in qs[:20]]
        first = wind.probe(f, qs)
        shuffled = list(range(len(qs)))
        rnd.shuffle(shuffled)
        again = wind.probe(f, [qs[i] for i in shuffled] + qs)
        self.assertEqual([again[shuffled.index(i)] for i in range(len(qs))], first)
        self.assertEqual(again[len(qs):], first)

    def test_seed_changes_eddies_not_gusts(self):
        a, b = field("dandelion-gust", {"seed": 1}), field("dandelion-gust", {"seed": 2})
        qs = [("v", x, 1, 0, 1.0) for x in range(5)]
        self.assertNotEqual(wind.probe(a, qs), wind.probe(b, qs))
        es = [("e", 0, x, 1, 0, t) for x in range(5) for t in (3.2, 4.0)]
        self.assertEqual(wind.probe(a, es), wind.probe(b, es))
        self.assertEqual(wind.probe(a, qs), wind.probe(field("dandelion-gust", {"seed": 1}), qs))

    def test_eddies_ride_the_steady_flow(self):
        f = field(controls={"speed_mps": 3.0, "turbulence": 0.5, "shear_exponent": 0})
        here = wind.probe(f, [("v", 2.0, 1.0, 0.5, 4.0)])[0]
        there = wind.probe(f, [("v", 2.0 + 3.0 * 1.5, 1.0, 0.5, 5.5)])[0]
        for a, b in zip(here, there):
            self.assertAlmostEqual(a, b, places=4)

    def test_turbulence_present_and_bounded(self):
        for name in M["presets"]:
            f = field(name)
            bound = wind.probe(f, [("b",)])[0][0]
            rnd = random.Random(name)
            rows = wind.probe(f, [("v", rnd.uniform(-100, 100), rnd.uniform(-2, 60), rnd.uniform(-100, 100),
                                   rnd.uniform(-5, 30)) for _ in range(300)])
            self.assertLessEqual(max(math.hypot(*r) for r in rows), bound, name)
            self.assertGreater(max(abs(r[1]) for r in rows), 0, name)  # vertical eddies exist

    def test_height_profile(self):
        f = field(controls={"turbulence": 0, "speed_mps": 2.0, "ref_height_m": 2.0, "shear_exponent": 0.2})
        ys = [-5.0, 0.0, 0.05, 0.5, 2.0, 20.0, 2000.0, 1e6]
        u = [r[0] for r in wind.probe(f, [("v", 0, y, 0, 0) for y in ys])]
        self.assertEqual(u[0], u[1])  # below ground clamps to 5 cm
        self.assertEqual(u[1], u[2])
        self.assertTrue(all(a < b for a, b in zip(u[2:6], u[3:6])))
        self.assertAlmostEqual(u[4], 2.0, places=5)
        self.assertEqual(u[6], 4.0)  # factor capped at 2
        self.assertEqual(u[7], 4.0)


class Consumers(unittest.TestCase):
    def test_short_gust_is_integrated_across_lag_taps(self):
        gust = dict(ONE_GUST[0], arrival_s=0, peak_mps=30, rise_s=.001, decay_s=.001)
        f = field(controls={**CALM, "speed_mps": 0}, gusts=[gust])
        for row in wind.probe(f, [("l", 0, 0, 0, t, 1.) for t in (.15625, .15725)]):
            self.assertAlmostEqual(row[0], .039, delta=.002)

    def test_lag_passes_steady_and_zero_lag_is_direct(self):
        f = field(controls={**CALM, "speed_mps": 2.5})
        self.assertAlmostEqual(wind.probe(f, [("l", 0, 0, 0, 10, 1.5)])[0][0], 2.5, places=5)
        g = field("meadow-breeze")
        self.assertEqual(wind.probe(g, [("l", 1, 1, 1, 3, 0)]), wind.probe(g, [("v", 1, 1, 1, 3)]))

    def test_two_consumers_answer_one_gust_differently(self):
        f = field(controls={**CALM, "speed_mps": 1.0}, gusts=ONE_GUST)
        ts = [k * 0.01 for k in range(0, 1200)]

        def response(x, lag):
            return [r[0] for r in wind.probe(f, [("l", x, 0.3, 0, t, lag) for t in ts])]

        blade = response(0.0, 0.1)   # stiff short stem at the origin
        seed = response(6.0, 1.2)    # loose seed head 6 m downwind
        tb, ts_ = ts[blade.index(max(blade))], ts[seed.index(max(seed))]
        self.assertAlmostEqual(tb, 2.0 + 0.5 + 0.1, delta=0.25)      # front + rise + small lag
        self.assertGreater(ts_ - tb, 6.0 / 5.0 + 0.5)                 # propagation plus slower response
        self.assertLess(max(seed), max(blade) - 0.5)                  # the slow consumer smooths the peak
        self.assertEqual(blade[0], 1.0)                               # steady before the gust
        self.assertAlmostEqual(seed[int(2.0 / 0.01)], 1.0, places=6)  # front has not reached x = 6 m
        self.assertAlmostEqual(blade[-1], 1.0, delta=0.02)            # both settle back
        self.assertAlmostEqual(seed[-1], 1.0, delta=0.05)

    def test_examples_show_staggered_responses(self):
        seen = set()
        for e in M["examples"]:
            ex = json.loads((EXT / e).read_text())
            seen.add(ex["wind"]["preset"])
            rep = wind.run_example(M, ex)
            first = {k: v[0] for k, v in rep.items()}
            peaks = [first[c]["peak_s"] for c in ex["expect_peak_order"]]
            self.assertEqual(peaks, sorted(peaks), e)
            self.assertEqual(len(set(peaks)), len(peaks), e)
            for row in first.values():
                self.assertGreater(row["peak_s"], row["arrival_s"])
        self.assertEqual(len(seen), 2)

    def test_out_of_range_preset_fails_check(self):
        m = copy.deepcopy(M)
        m["presets"]["answering-ripple"]["gusts"][0]["peak_mps"] = 99
        with self.assertRaises(wind.Invalid):
            wind.check(m)


if __name__ == "__main__":
    unittest.main()
