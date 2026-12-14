"""Offline checks for aether_catalog against the real starter package:

    python -m unittest discover -s catalog -v

No rendering, shader compilation or audio. Tamper tests use throwaway copies of the package.
"""
import contextlib
import copy
import io
import json
import runpy
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from aether_catalog import (MISSING, REPO, apply, apply_edit, check, dependencies, lib, load, main,  # noqa: E402
                            query, search)

WAIT = REPO / "fixtures" / "wait-for-me.json"
AFTER = REPO / "fixtures" / "after-the-rain.json"
RAIN = "rain-rings.effect"


def film(path):
    return json.loads(path.read_text())


class Copy:
    """A throwaway copy of the package (data only) for tamper tests."""

    def __enter__(self):
        self.dir = Path(tempfile.mkdtemp())
        for name in ("aether-package.json", "presets.json", "components", "fixtures"):
            src = REPO / name
            (shutil.copytree if src.is_dir() else shutil.copy)(src, self.dir / name)
        return self.dir

    def __exit__(self, *exc):
        shutil.rmtree(self.dir)


def edit_json(path, fn):
    data = json.loads(path.read_text())
    fn(data)
    path.write_text(json.dumps(data))


class Catalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cat = load(REPO)

    def setUp(self):
        self.wait, self.after = film(WAIT), film(AFTER)

    def assert_rejected(self, verdict, *needles):
        self.assertFalse(verdict["ok"])
        for needle in needles:
            self.assertIn(needle, " | ".join(verdict["reasons"]))

    # -- loading and digests --

    def test_load_matches_trusted_tooling(self):
        self.assertEqual(set(self.cat), set(lib.Package(REPO).components))
        self.assertEqual(self.cat.digest, lib.package_digest(REPO))
        self.assertEqual(self.cat.digest, self.wait["library"]["digest"])  # the films pin this package
        for cid, e in self.cat.items():
            self.assertEqual(e["digest"], lib.component_digest(REPO / "components" / cid, self.cat.pkg.components[cid]))

    def test_expected_package_digest(self):
        self.assertEqual(load(REPO, self.cat.digest).digest, self.cat.digest)
        with self.assertRaisesRegex(ValueError, "is not the expected sha256:0"):
            load(REPO, "sha256:0")

    def test_tampered_source_rejected(self):
        with Copy() as d:
            with open(d / "components" / RAIN / "rain.metal", "a") as f:
                f.write("\n// tampered\n")
            with self.assertRaisesRegex(ValueError, "failed verification.*digest does not match"):
                load(d)

    def test_tampered_manifest_rejected(self):
        with Copy() as d:
            edit_json(d / "components" / RAIN / "component.json", lambda m: m["controls"][0].update(default=[1, 0, 0]))
            with self.assertRaisesRegex(ValueError, "digest does not match"):
                load(d)

    def test_missing_dependency_rejected(self):
        with Copy() as d:
            edit_json(d / "aether-package.json", lambda p: p["components"].remove("scene.interface"))
            with self.assertRaisesRegex(ValueError, "scene.interface@0.1.0 is not in this package"):
                load(d)

    def test_package_root_code_never_imported(self):
        with Copy() as d:
            (d / "tools").mkdir()
            sentinel = d / "imported"
            (d / "tools" / "aetherlib.py").write_text(f"open({str(sentinel)!r}, 'w').close()\nraise SystemExit(9)\n")
            self.assertEqual(load(d).digest, self.cat.digest)  # tools/ is outside the package digest
            self.assertFalse(sentinel.exists())
        self.assertEqual(Path(lib.__file__).resolve(), REPO / "tools" / "aetherlib.py")

    # -- search and show --

    def test_search(self):
        self.assertEqual(search(self.cat, "rain")[0]["id"], RAIN)
        self.assertEqual([h["id"] for h in search(self.cat, attaches_to="water-surface")], ["bob.motion", RAIN])
        self.assertEqual([h["id"] for h in search(self.cat, kind="material")], ["paper.material"])
        self.assertEqual(search(self.cat, "rain", kind="material"), [])
        self.assertEqual({h["id"] for h in search(self.cat, "")}, set(self.cat))

    def test_show(self):
        e = query(self.cat, {"op": "show", "id": RAIN})
        self.assertEqual(e["controls"]["strength_m"]["unit"], "m")
        self.assertEqual((e["controls"]["strength_m"]["min"], e["controls"]["strength_m"]["max"]), (0, 0.1))
        self.assertEqual(e["version"], "0.1.0")
        self.assertEqual(e["attach"], {"surface": {"kind": "surface", "capability": "water-surface"}})
        self.assertEqual(e["dependencies"], [{"id": "scene.interface", "version": "0.1.0"}])
        self.assertEqual([d["id"] for d in e["transitive_dependencies"]], ["scene.interface"])
        self.assertEqual(e["engine"], ">=1.0.0 <2.0.0")
        self.assertEqual(e["license"]["status"], "unselected")
        self.assertEqual(e["preview"]["status"], MISSING)
        self.assertEqual(e["preview_cost"]["status"], "pending")
        lake = self.cat["lake.surface"]
        self.assertEqual(lake["credits"][0]["repository"], "https://github.com/naiduasn/Aether")

    def test_transitive_dependencies(self):
        pkg = self.cat.pkg
        saved = copy.deepcopy(pkg.components)
        self.addCleanup(pkg.components.update, saved)
        # make the chain rain -> lake -> scene.interface; dependencies() must follow it in load order
        pkg.components[RAIN]["dependencies"] = [{"id": "lake.surface", "version": "0.1.0"}]
        self.assertEqual([d["id"] for d in dependencies(self.cat, RAIN)], ["scene.interface", "lake.surface"])
        self.assertEqual(dependencies(self.cat, "scene.interface"), [])

    # -- check and apply on the real films --

    def test_apply_rain_to_wait_for_me(self):
        out = apply(self.cat, RAIN, self.wait, {"surface": "lake"}, {"strength_m": 0.006}, "rain-rings.passing-shower")
        self.assertTrue(out["applied"], out)
        self.assertEqual(out["edit"]["instance"], {
            "id": "rain_rings", "component": "rain-rings.effect@0.1.0", "preset": "rain-rings.passing-shower",
            "controls": {"strength_m": 0.006}, "attach": {"surface": "lake"}})
        self.assertEqual(out["component"]["digest"], self.cat[RAIN]["digest"])
        self.assertEqual([d["id"] for d in out["dependencies"]], ["scene.interface"])
        lock = out["edit"]["library"]
        self.assertEqual(lock["digest"], self.cat.digest)
        self.assertEqual(lock["components"][RAIN], f"{RAIN}@0.1.0 {self.cat[RAIN]['digest']}")
        self.assertEqual(set(lock["components"]) - set(self.wait["library"]["components"]), {RAIN})
        # independent verification: the edited film composes against its new pin, rain feeds the lake
        edited = apply_edit(self.wait, out["edit"])
        composed = lib.compose(edited, lib.check_package(REPO))
        self.assertIn("float surface_disturbance(float2 p, float t) { return rain_rings_disturbance(i_rain_rings, p, t); }",
                      composed["metal"])
        self.assertEqual(composed["controls"]["rain_rings"]["strength_m"], 0.006)
        self.assertEqual(composed["controls"]["rain_rings"]["rate_per_m2s"], 3.0)  # from the preset
        self.assertEqual(self.wait, film(WAIT), "apply must not mutate the project")
        with self.assertRaises(lib.Invalid):  # the old pin no longer covers the edited film
            lib.compose({**edited, "library": self.wait["library"]}, self.cat.pkg)

    def test_second_rain_on_after_the_rain(self):
        out = apply(self.cat, RAIN, self.after, {"surface": "lake"}, instance="drizzle")
        self.assertTrue(out["applied"], out)
        self.assertEqual(out["edit"]["library"], self.after["library"])  # already pinned, lock unchanged
        self.assert_rejected(check(self.cat, RAIN, self.after, {"surface": "lake"}, instance="rain"),
                             "must be unique")

    def test_boat_rejects_rain(self):
        self.assert_rejected(check(self.cat, RAIN, self.after, {"surface": "boat"}), "needs a surface", "boat is a shape")
        out = apply(self.cat, RAIN, self.after, {"surface": "boat"})
        self.assertFalse(out["applied"])
        self.assertNotIn("edit", out)

    def test_rejections(self):
        lake = {"surface": "lake"}
        cases = [
            ({**self.wait, "engine": {"aether": "2.0.0"}}, lake, None, "outside >=1.0.0 <2.0.0"),
            ({**self.wait, "engine": {"aether": "0.9.0"}}, lake, None, "outside"),
            ({k: v for k, v in self.wait.items() if k != "engine"}, lake, None, "engine version"),
            ({**self.wait, "library": self.after["library"]}, lake, None, "library pin differs"),
            (self.wait, None, None, "must attach surface to a surface"),
            (self.wait, {"surface": "pond"}, None, "unknown instance pond"),
            (self.wait, {"sky": "lake"}, None, "no attach slot sky"),
            (self.wait, lake, {"strength_m": 2}, "outside [0, 0.1] m"),
            (self.wait, lake, {"rate_per_m2s": -1}, "outside"),
            (self.wait, lake, {"strength_m": float("nan")}, "outside"),
            (self.wait, lake, {"strength_m": "high"}, "must be a number"),
            (self.wait, lake, {"strength_m": True}, "must be a number"),
            (self.wait, lake, {"bogus": 1}, "has no control bogus"),
            (self.wait, lake, {"start_s": {"cue": "nope"}}, "cue reference"),
        ]
        for project, attach, controls, needle in cases:
            with self.subTest(needle=needle, controls=controls):
                self.assert_rejected(check(self.cat, RAIN, project, attach, controls), needle)
                self.assertFalse(apply(self.cat, RAIN, project, attach, controls)["applied"])
        self.assert_rejected(check(self.cat, RAIN, self.wait, {"surface": "lake"}, preset="mist.low-lake"), "preset")
        self.assert_rejected(check(self.cat, "nope", self.wait), "unknown component 'nope'")
        self.assert_rejected(check(self.cat, RAIN, {"engine": {"aether": "1.0.0"}}), "malformed project")

    def test_cue_control(self):
        out = apply(self.cat, RAIN, self.wait, {"surface": "lake"}, {"fade_start_s": {"cue": "friend_enters"},
                                                              "fade_end_s": {"cue": "friend_enters", "offset_s": 3}})
        self.assertTrue(out["applied"], out)
        composed = lib.compose(apply_edit(self.wait, out["edit"]), self.cat.pkg)
        self.assertEqual(composed["controls"]["rain_rings"]["fade_start_s"], 8.0)
        self.assertEqual(composed["controls"]["rain_rings"]["fade_end_s"], 11.0)

    # -- query and CLI --

    def test_malformed_requests_return_errors(self):
        self.assertIn("error", query(self.cat, {"op": "show"}))
        self.assertIn("error", query(self.cat, {"op": "apply", "id": RAIN}))
        self.assertIn("unknown op", query(self.cat, {"op": "delete"})["error"])
        self.assertIn("unknown component", query(self.cat, {"op": "show", "id": "nope"})["error"])

    def test_attach_kind_and_stale_catalog(self):
        self.assertIn(RAIN, [h["id"] for h in search(self.cat, attaches_to="surface")])
        stale = copy.copy(self.cat)
        stale.digest = "old"
        self.assert_rejected(check(stale, RAIN, self.wait, {"surface": "lake"}), "package changed")

    def test_stale_edit(self):
        edit = apply(self.cat, RAIN, self.wait, {"surface": "lake"})["edit"]
        with self.assertRaisesRegex(ValueError, "revision"):
            apply_edit({**self.wait, "cues": {"friend_enters": 9}}, edit)

    def test_bad_query_types(self):
        for request in (None, [], {"op":"search","text":None}, {"op":"apply","attach":["surface"]},
                        {"op":"apply","controls":[]}, {"op": []}, {"op": "search", "text": 1}, {"op": "show", "id": []},
                        {"op": "apply", "id": RAIN, "project": self.wait, "controls": "invalid"}):
            self.assertIn("error", query(self.cat, request))

    def test_cli_exit_codes(self):
        cases = (("apply", WAIT, "surface=lake", 0, "applied"), ("check", AFTER, "surface=boat", 1, "ok"))
        for op, project, attach, code, key in cases:
            out = io.StringIO()
            with self.subTest(op=op), contextlib.redirect_stdout(out):
                rc = main([op, RAIN, "--project", str(project), "--attach", attach, "--set", "strength_m=0.005",
                           "--digest", self.cat.digest])
                self.assertEqual(rc, code)
                self.assertEqual(json.loads(out.getvalue())[key], code == 0)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["--digest", "sha256:0", "package"]), 1)
        self.assertIn("not the expected", json.loads(out.getvalue())["error"])

    def test_walkthrough_runs(self):
        saved = sys.path[:]  # the example inserts into sys.path
        self.addCleanup(sys.path.__setitem__, slice(None), saved)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            runpy.run_path(str(HERE / "examples" / "rain_walkthrough.py"))
        self.assertIn("boat is a shape", out.getvalue())
        self.assertIn("return rain_rings_disturbance(i_rain_rings, p, t);", out.getvalue())


if __name__ == "__main__":
    unittest.main()
