"""Offline checks for aether_catalog: python -m unittest discover -s catalog -v"""
import contextlib
import io
import json
import runpy
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from aether_catalog import MISSING, apply, check, load, main, query, search  # noqa: E402

COMPONENTS = HERE / "fixtures" / "components"
TARGETS = HERE / "fixtures" / "targets"
LAKE = json.loads((TARGETS / "lake.json").read_text())
HULL = json.loads((TARGETS / "boat-hull.json").read_text())


def desc(cid="a", **extra):
    return {"id": cid, "kind": "effect", "version": "0.1.0", "attaches_to": ["water-surface"], **extra}


class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.cat = load(COMPONENTS)

    def temp_load(self, *raws):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for i, raw in enumerate(raws):
            (Path(tmp.name) / f"{i}.json").write_text(json.dumps(raw))
        return load(tmp.name)

    def assert_rejected(self, verdict, *needles):
        self.assertFalse(verdict["ok"])
        for needle in needles:
            self.assertIn(needle, " | ".join(verdict["reasons"]))

    def test_search(self):
        self.assertEqual(search(self.cat, "rain")[0]["id"], "rain-rings")
        self.assertEqual([h["id"] for h in search(self.cat, attaches_to="water-surface")], ["rain-rings"])
        self.assertEqual([h["id"] for h in search(self.cat, kind="material")], ["paper"])
        self.assertEqual(search(self.cat, "rain", kind="material"), [])
        self.assertEqual({h["id"] for h in search(self.cat, "")}, set(self.cat))

    def test_show(self):
        e = query(self.cat, {"op": "show", "id": "rain-rings"})
        self.assertEqual(e["controls"]["strength"], {"default": 0.3, "unit": "", "min": 0, "max": 1})
        self.assertEqual(e["version"], "0.1.0")
        self.assertEqual(e["dependencies"], [{"id": "lake-surface", "version": "0.1.0"}])
        self.assertEqual(e["credits"], [{"role": "author", "name": "Synthetic fixture"}])
        self.assertEqual(e["digest"], "sha256:fixture-rain-rings-not-a-real-digest")
        self.assertEqual(e["preview"]["status"], MISSING)
        self.assertIn("previews/rain-rings.mp4", e["preview"]["reason"])
        self.assertEqual(e["preview_cost"]["status"], MISSING)
        self.assertEqual(self.cat["lake-surface"]["preview_cost"]["status"], "measured")
        self.assertEqual(self.cat["paper"]["license"], MISSING)
        self.assertEqual(self.cat["paper"]["credits"], [])

    def test_preview_available_when_file_exists(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        (root / "rain-rings.json").write_text((COMPONENTS / "rain-rings.json").read_text())
        (root / "previews").mkdir()
        (root / "previews" / "rain-rings.mp4").touch()  # empty placeholder, no media
        self.assertEqual(load(root)["rain-rings"]["preview"],
                         {"status": "available", "path": "previews/rain-rings.mp4"})

    def test_apply_to_lake(self):
        out = apply(self.cat, "rain-rings", LAKE, {"strength": 0.5})
        self.assertTrue(out["applied"])
        self.assertEqual(out["edit"], {
            "op": "attach",
            "target": "lake-1",
            "component": {"id": "rain-rings", "version": "0.1.0",
                          "digest": "sha256:fixture-rain-rings-not-a-real-digest"},
            "dependencies": [{"id": "lake-surface", "version": "0.1.0"}],
            "controls": {"rate": 40, "strength": 0.5, "fade_out": 2.0},
        })

    def test_hull_rejected(self):
        self.assert_rejected(check(self.cat, "rain-rings", HULL), "water-surface", "folded-shape")
        out = apply(self.cat, "rain-rings", HULL)
        self.assertFalse(out["applied"])
        self.assertTrue(out["reasons"])
        self.assertNotIn("edit", out)

    def test_rejections(self):
        cases = [
            ({**LAKE, "engine": "0.2.0"}, None, "outside supported range"),
            ({**LAKE, "engine": "0.0.9"}, None, "outside supported range"),
            ({"id": "x", "provides": ["water-surface"]}, None, "engine version"),
            (LAKE, {"strength": 2}, "outside 0..1"),
            (LAKE, {"rate": -1}, "outside 0..400"),
            (LAKE, {"strength": float("nan")}, "outside"),
            (LAKE, {"strength": "high"}, "expects a number"),
            (LAKE, {"strength": True}, "expects a number"),
            (LAKE, {"bogus": 1}, "unknown control 'bogus'"),
        ]
        for target, controls, needle in cases:
            with self.subTest(needle=needle, controls=controls):
                self.assert_rejected(check(self.cat, "rain-rings", target, controls), needle)
                self.assertFalse(apply(self.cat, "rain-rings", target, controls)["applied"])
        self.assert_rejected(check(self.cat, "nope", LAKE), "unknown component 'nope'")

    def test_dependency_rejections(self):
        eng = {"min": "0.1.0", "below": "0.2.0"}
        top = desc("top", engine=eng, dependencies=[{"id": "base", "version": "0.1.0"}])
        self.assert_rejected(check(self.temp_load(top), "top", LAKE), "'base' not in catalog")
        cat = self.temp_load(top, desc("base", version="0.2.0"))
        self.assert_rejected(check(cat, "top", LAKE), "needs 0.1.0, catalog has 0.2.0")

    def test_load_errors(self):
        with self.assertRaisesRegex(ValueError, "duplicate component id 'a'"):
            self.temp_load(desc(), desc())
        for key in ("id", "kind", "version", "attaches_to"):
            raw = desc()
            del raw[key]
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, f"missing required field '{key}'"):
                self.temp_load(raw)

    def test_unknown_op(self):
        self.assertIn("unknown op", query(self.cat, {"op": "delete"})["error"])

    def test_cli_exit_codes(self):
        for op, target, code, key in (("apply", "lake", 0, "applied"), ("check", "boat-hull", 1, "ok")):
            out = io.StringIO()
            with self.subTest(op=op), contextlib.redirect_stdout(out):
                rc = main(["--root", str(COMPONENTS), op, "rain-rings",
                           "--target", str(TARGETS / f"{target}.json")])
                self.assertEqual(rc, code)
                self.assertEqual(json.loads(out.getvalue())[key], code == 0)

    def test_walkthrough_runs(self):
        saved = sys.path[:]  # the example inserts into sys.path
        self.addCleanup(sys.path.__setitem__, slice(None), saved)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            runpy.run_path(str(HERE / "examples" / "rain_walkthrough.py"))
        self.assertIn("## 4.", out.getvalue())


if __name__ == "__main__":
    unittest.main()


class RequestValidation(unittest.TestCase):
    def test_malformed_requests_return_errors(self):
        cat = load(Path(__file__).parent / "fixtures" / "components")
        self.assertIn("error", query(cat, {"op": "show"}))
        self.assertIn("error", query(cat, {"op": "apply", "id": "rain-rings"}))
        bad = check(cat, "rain-rings", {"id": "x", "provides": ["water-surface"], "engine": "zero"})
        self.assertFalse(bad["ok"])
        self.assertIn("unreadable engine version", bad["reasons"][0])
