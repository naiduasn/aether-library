"""Fast structural checks for the L0.1 starter package. No rendering, shader compilation or audio."""

import copy
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import aetherlib as lib  # noqa: E402

FILMS = {"wait": ROOT / "fixtures/wait-for-me.json", "rain": ROOT / "fixtures/after-the-rain.json"}


def film(name):
    return lib.load_json(FILMS[name])


def component_blocks(metal):
    """Component source blocks keyed by id, as compose_metal marks them."""
    body = metal.split("\n// Instances\n")[0]
    parts = re.split(r"^// ([\w.-]+)@\S+ sha256:\w+\n", body, flags=re.M)
    return dict(zip(parts[1::2], parts[2::2]))


class Copy:
    """A throwaway copy of the package for tamper tests."""

    def __enter__(self):
        self.dir = Path(tempfile.mkdtemp())
        for name in (lib.PACKAGE_FILE, lib.PRESETS_FILE, "components", "fixtures"):
            src = ROOT / name
            (shutil.copytree if src.is_dir() else shutil.copy)(src, self.dir / name)
        return self.dir

    def __exit__(self, *exc):
        shutil.rmtree(self.dir)


class Package(unittest.TestCase):
    def test_lock_covers_transitive_interface(self):
        for name in FILMS:
            result = lib.compose(film(name))
            self.assertIn("scene.interface", result["lock"]["components"])

    def test_source_must_stay_local(self):
        with Copy() as d:
            f = d / "components/lake.surface/component.json"
            m = lib.load_json(f)
            m["sources"] = ["../boat.shape/boat.metal"]
            f.write_text(json.dumps(m))
            with self.assertRaisesRegex(lib.Invalid, "local Metal"):
                lib.check_package(d)

    def test_cycle_rejected(self):
        pkg = lib.Package()
        pkg.components["scene.interface"]["dependencies"] = [{"id": "lake.surface", "version":"0.1.0"}]
        with self.assertRaisesRegex(lib.Invalid, "cycle"):
            lib.ordered_components(pkg, ["lake.surface"])

    def test_duplicate_presets_rejected(self):
        with Copy() as d:
            f = d / "presets.json"
            data = lib.load_json(f)
            data["presets"].append(data["presets"][0])
            f.write_text(json.dumps(data))
            with self.assertRaisesRegex(lib.Invalid, "duplicate preset"):
                lib.Package(d)

    def test_package_and_fixtures_validate(self):
        pkg = lib.check_package()
        lib.check_fixtures(pkg)

    def test_every_component_has_the_required_description(self):
        pkg = lib.Package()
        for cid, m in pkg.components.items():
            with self.subTest(cid):
                self.assertTrue(m["digest"].startswith("sha256:"))
                self.assertEqual(m["license"]["status"], "unselected")
                self.assertIn(m["preview_cost"]["status"], ("pending", "not-applicable"))
                for c in m["controls"]:
                    self.assertTrue(c["unit"] and c["description"])

    def test_digest_is_stable_and_ignores_studies_fixtures_and_tests(self):
        with Copy() as d:
            before = lib.package_digest(d)
            (d / "studies").mkdir()
            (d / "studies" / "rings.metal").write_text("float studies_rings() { return 1.; }\n")
            (d / "fixtures" / "extra.json").write_text("{}\n")
            self.assertEqual(lib.package_digest(d), before)
            self.assertEqual(lib.package_digest(d), lib.package_digest(d))

    def test_source_edit_changes_digests_and_is_caught(self):
        with Copy() as d:
            before = lib.package_digest(d)
            src = d / "components/lake.surface/lake.metal"
            src.write_text(src.read_text().replace("1.65", "1.7"))
            self.assertNotEqual(lib.package_digest(d), before)
            with self.assertRaisesRegex(lib.Invalid, "lake.surface: digest"):
                lib.check_package(d)

    def test_projects_pin_the_current_package(self):
        digest = lib.package_digest()
        for name in FILMS:
            self.assertEqual(film(name)["library"]["digest"], digest)

    def test_studies_cannot_join_the_starter(self):
        with Copy() as d:
            pkg = json.loads((d / lib.PACKAGE_FILE).read_text())
            pkg["components"].append("studies/rings")
            (d / lib.PACKAGE_FILE).write_text(json.dumps(pkg))
            with self.assertRaisesRegex(lib.Invalid, "studies"):
                lib.check_package(d)

    def test_no_film_specific_code_in_components(self):
        words = set()
        for name in FILMS:
            p = film(name)
            words |= {p["title"].lower(), *p["cues"]}
        for path in (ROOT / "components").rglob("*.metal"):
            text = path.read_text().lower()
            for w in words:
                self.assertNotIn(w, text, f"{path.name} mentions {w}")

    def test_undeclared_base_helper_is_rejected(self):
        with Copy() as d:
            m = json.loads((d / "components/mist.atmosphere/component.json").read_text())
            m["engine_helpers"].remove("fb")
            m["digest"] = lib.component_digest(d / "components/mist.atmosphere", m)
            (d / "components/mist.atmosphere/component.json").write_text(json.dumps(m))
            with self.assertRaisesRegex(lib.Invalid, r"uses base helpers \['fb'\]"):
                lib.check_package(d)

    def test_subjects_must_name_their_parts(self):
        tip = {"id": 22, "name": "wing.right.tip", "tags": ["wing", "wings", "right wing", "wingtip", "wingtips", "tip"]}
        cases = {
            "must name its parts": lambda parts: [],
            "unused ids": lambda parts: parts + [{"id": 22, "name": "wing.right.extra"}],
            "dotted snake_case": lambda parts: [p for p in parts if p["id"] != 22] + [dict(tip, name="Wing Tip")],
            "within 0-63": lambda parts: parts + [{"id": 64, "name": "beyond"}],
            "tags must be": lambda parts: [p for p in parts if p["id"] != 22] + [dict(tip, tags=[""])],
        }
        for error, change in cases.items():
            with self.subTest(error=error), Copy() as d:
                f = d / "components/glider.shape/component.json"
                m = lib.load_json(f)
                self.assertIn(tip, m["parts"])
                m["parts"] = change(m["parts"])
                m["digest"] = lib.component_digest(d / "components/glider.shape", m)
                f.write_text(json.dumps(m))
                with self.assertRaisesRegex(lib.Invalid, error):
                    lib.check_package(d)

    def test_surface_that_names_parts_needs_a_part_function(self):
        with Copy() as d:
            f = d / "components/lake.surface/component.json"
            m = lib.load_json(f)
            m["parts"] = [{"id": 0, "name": "water.lake"}]
            m["digest"] = lib.component_digest(d / "components/lake.surface", m)
            f.write_text(json.dumps(m))
            with self.assertRaisesRegex(lib.Invalid, r"needs int lake_part\(\)"):
                lib.check_package(d)
            src = d / "components/lake.surface/lake.metal"
            src.write_text(src.read_text() + "\nint lake_part(constant LakeControls& c, float3 o, float3 d, float t) { return 0; }\n")
            m["digest"] = lib.component_digest(d / "components/lake.surface", m)
            f.write_text(json.dumps(m))
            lib.check_package(d)

    def test_include_is_rejected(self):
        with Copy() as d:
            src = d / "components/boat.shape/boat.metal"
            src.write_text('#include "outside.metal"\n' + src.read_text())
            m = json.loads((d / "components/boat.shape/component.json").read_text())
            m["digest"] = lib.component_digest(d / "components/boat.shape", m)
            (d / "components/boat.shape/component.json").write_text(json.dumps(m))
            with self.assertRaisesRegex(lib.Invalid, "include"):
                lib.check_package(d)


class Composition(unittest.TestCase):
    def setUp(self):
        self.pkg = lib.Package()

    def test_both_films_share_lake_and_paper_source_exactly(self):
        a = component_blocks(lib.compose(film("wait"), self.pkg)["metal"])
        b = component_blocks(lib.compose(film("rain"), self.pkg)["metal"])
        for cid in ("scene.interface", "lake.surface", "paper.material", "mist.atmosphere", "sunlight.light", "camera.rig"):
            self.assertEqual(a[cid], b[cid], cid)
        self.assertIn("glider.shape", a)
        self.assertNotIn("glider.shape", b)
        self.assertIn("boat.shape", b)
        self.assertIn("rain-rings.effect", b)

    def test_scene_glue_follows_attachments(self):
        rain = lib.compose(film("rain"), self.pkg)["metal"]
        self.assertIn("return rain_rings_disturbance(i_rain, p, t);", rain)
        self.assertIn("lake_height(i_lake, p, t) + surface_disturbance(p, t)", rain)
        self.assertIn("Pose pose_boat = bob_motion(i_float, t);", rain)
        self.assertIn("camera_rig_ray(i_camera, uv, t, pose_boat, anchor)", rain)
        wait = lib.compose(film("wait"), self.pkg)["metal"]
        self.assertIn("float surface_disturbance(float2 p, float t) { return 0.; }", wait)
        self.assertIn("paper_shade(i_friend_paper, s,", wait)
        self.assertEqual(wait.count("glider_shape(i_"), 8)

    def test_same_paper_preset_resolves_identically_in_both_films(self):
        a = lib.compose(film("wait"), self.pkg)["controls"]["paper"]
        b = lib.compose(film("rain"), self.pkg)["controls"]["paper"]
        self.assertEqual(a, b)

    def test_revision_moves_the_friend_and_its_music_only(self):
        """Studio S0.1: move the friend's entrance from frame 192 to 216 with its linked attacks."""
        first = lib.compose(film("wait"), self.pkg)
        p = film("wait")
        p["cues"]["friend_enters"] = 9.0
        second = lib.compose(p, self.pkg)
        changed = {i for i in first["controls"] if first["controls"][i] != second["controls"][i]}
        self.assertEqual(changed, {"friend_path", "strings", "piano_resolve", "flutter_1", "flutter_2", "held_chord"})
        self.assertEqual(round(first["controls"]["friend_path"]["enter_s"] * 24), 192)
        self.assertEqual(round(second["controls"]["friend_path"]["enter_s"] * 24), 216)
        strings = lambda r: next(e for e in r["sound"] if e["instance"] == "strings")["notes"][0]["start_sample"]
        for x, y in zip(first["sound"], second["sound"]):
            if x["instance"] not in changed:
                self.assertEqual(x, y)
                continue
            for a,b in zip(x.get("notes", [x]), y.get("notes", [y])):
                self.assertEqual(b["start_sample"] - a["start_sample"], 48000)
                self.assertLessEqual(b.get("end_sample", b["start_sample"] + b.get("length_samples", 0)), 576000)
        self.assertEqual((strings(first), strings(second)), (384000, 432000))
        self.assertEqual(first["lock"], second["lock"])
        diff = [(x, y) for x, y in zip(first["metal"].splitlines(), second["metal"].splitlines()) if x != y]
        self.assertEqual(len(diff), 1)
        self.assertTrue(diff[0][0].startswith("constant FlightControls i_friend_path"))

    def test_invalid_cue_times(self):
        p = film("rain")
        p["cues"]["sun_on_hull"] = 6
        with self.assertRaisesRegex(lib.Invalid, "ramp_end"):
            lib.compose(p, self.pkg)
        p = film("wait")
        p["cues"]["friend_enters"] = 10
        with self.assertRaises(lib.Invalid):
            lib.compose(p, self.pkg)

    def test_parameter_change_reaches_the_constant_and_not_the_library(self):
        p = film("rain")
        lake = next(i for i in p["instances"] if i["id"] == "lake")
        lake["controls"] = {"wave_height_m": 0.08}
        r = lib.compose(p, self.pkg)
        self.assertEqual(r["controls"]["lake"]["wave_height_m"], 0.08)
        line = next(l for l in r["metal"].splitlines() if l.startswith("constant LakeControls i_lake"))
        self.assertIn("0.08", line)
        self.assertEqual(r["lock"]["digest"], lib.package_digest())

    def test_sound_plan_uses_sample_positions(self):
        plan = lib.compose(film("rain"), self.pkg)["sound"]
        rain = next(e for e in plan if e["instance"] == "rain_sound")
        self.assertEqual(rain["call"], "resonance.foley.rain")
        self.assertEqual(rain["args"]["surface"], "water")
        self.assertEqual((rain["start_sample"], rain["end_sample"]), (0, 384000))
        piano = next(e for e in plan if e["instance"] == "piano_light")
        self.assertEqual(piano["notes"][0]["start_sample"], round(9.2 * 48000))

    def test_out_of_range_control_is_rejected(self):
        p = film("rain")
        next(i for i in p["instances"] if i["id"] == "rain")["controls"] = {"strength_m": 5}
        with self.assertRaisesRegex(lib.Invalid, r"rain.strength_m = 5 is outside"):
            lib.compose(p, self.pkg)

    def test_wrong_component_version_is_rejected(self):
        p = film("rain")
        p["instances"][1]["component"] = "lake.surface@0.2.0"
        with self.assertRaisesRegex(lib.Invalid, "lake.surface is 0.1.0"):
            lib.compose(p, self.pkg)

    def test_preset_for_another_component_is_rejected(self):
        p = film("rain")
        p["instances"][1]["preset"] = "paper.windward-cream"
        with self.assertRaisesRegex(lib.Invalid, "preset paper.windward-cream is for paper.material"):
            lib.compose(p, self.pkg)

    def test_rain_rejects_a_surface_without_water(self):
        p = film("rain")
        next(i for i in p["instances"] if i["id"] == "rain")["attach"] = {"surface": "mist"}
        with self.assertRaisesRegex(lib.Invalid, "surface needs a surface, but mist is a atmosphere"):
            lib.compose(p, self.pkg)
        pkg = copy.deepcopy(self.pkg)
        pkg.components["lake.surface"]["provides"] = ["dry-ground"]
        with self.assertRaisesRegex(lib.Invalid, "needs water-surface"):
            lib.compose(film("rain"), pkg, pinned=False)

    def test_missing_attachment_and_unknown_cue_are_rejected(self):
        p = film("wait")
        next(i for i in p["instances"] if i["id"] == "lead")["attach"].pop("motion")
        with self.assertRaisesRegex(lib.Invalid, "lead: glider.shape must attach motion"):
            lib.compose(p, self.pkg)
        p = film("wait")
        next(i for i in p["instances"] if i["id"] == "strings")["controls"]["start_s"] = {"cue": "nope"}
        with self.assertRaisesRegex(lib.Invalid, "cue reference"):
            lib.compose(p, self.pkg)

    def test_changed_package_needs_a_new_pin(self):
        with Copy() as d:
            presets = json.loads((d / lib.PRESETS_FILE).read_text())
            presets["presets"][0]["controls"]["day_to"] = 0.6
            (d / lib.PRESETS_FILE).write_text(json.dumps(presets))
            with self.assertRaisesRegex(lib.Invalid, "library pin differs"):
                lib.compose(film("wait"), lib.Package(d))

    def test_engine_compatibility(self):
        self.assertTrue(lib.in_range("1.4.2", ">=1.0.0 <2.0.0"))
        self.assertFalse(lib.in_range("2.0.0", ">=1.0.0 <2.0.0"))
        p = film("wait")
        p["engine"]["aether"] = "2.0.0"
        with self.assertRaisesRegex(lib.Invalid, "outside"):
            lib.compose(p, self.pkg)


if __name__ == "__main__":
    unittest.main()
