"""Structural checks for the aether.interface extension. No rendering, shader compilation or audio.

    python -m unittest discover -s extensions/interface/tests
CPU logic checks of the Metal and the offline compile live in run.zsh beside this file.
"""

import copy
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
import aetherlib as lib  # noqa: E402

EXT = ROOT / "extensions" / "interface"
EXT_ID = "aether.interface"
STARTER = "sha256:53cae806799fe594ec1e184d249990da5b60eb1fcb05aa4492084fbe52e90219"
# sha256 of the composed Metal and of the whole canonical compose() result, taken at origin/main e914593 and
# retaken when subjects gained named parts (PaperSample.part); rendered frames stayed bit-identical.
ORIGINAL = {
    "wait-for-me": ("fe3e8bcb5194d0bd24339e14b1026b19c549a73bb5002edf6e5dcf05d6e9258c",
                    "00c08324e9a474de709bd19b59bb8f1e758dc1cba6f6c2104b556e9009d1de9b"),
    "after-the-rain": ("2ffb5c4db9904487847c39228fb3cd9784241aee9b22ac5fce4e40e499d4b1b4",
                       "3a2da02be67efcde8b4dca0404b1a36f1c580006f06ee8b6637c5b166d728616"),
}


def example(name):
    return lib.load_json(EXT / "examples" / f"{name}.json")


def sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode()).hexdigest()


def blocks(metal):
    """Component source blocks keyed by id, as compose_metal marks them."""
    parts = re.split(r"^// ([\w.-]+)@\S+ sha256:\w+\n", metal.split("\n// Instances\n")[0], flags=re.M)
    return dict(zip(parts[1::2], parts[2::2]))


def instance(project, iid):
    return next(i for i in project["instances"] if i["id"] == iid)


class Copy:
    """A throwaway copy of the repository data (no tools) for tamper tests."""

    def __enter__(self):
        self.dir = Path(tempfile.mkdtemp())
        for name in (lib.PACKAGE_FILE, lib.PRESETS_FILE, "components", "fixtures", "extensions"):
            src = ROOT / name
            (shutil.copytree if src.is_dir() else shutil.copy)(src, self.dir / name)
        return self.dir

    def __exit__(self, *exc):
        shutil.rmtree(self.dir)


def edit(path, fn):
    data = lib.load_json(path)
    fn(data)
    path.write_text(json.dumps(data, indent=1) + "\n")


class Preservation(unittest.TestCase):
    def test_starter_digest_and_original_films_are_untouched(self):
        self.assertEqual(lib.package_digest(), STARTER)
        starter = lib.check_package()
        with_ext = lib.check_package(extensions=[EXT_ID])
        for name, (metal, whole) in ORIGINAL.items():
            project = lib.load_json(ROOT / "fixtures" / f"{name}.json")
            self.assertNotIn("extensions", project)
            for pkg in (starter, with_ext):  # loading the extension changes nothing for them
                r = lib.compose(project, pkg)
                self.assertEqual(sha(r["metal"]), metal, name)
                self.assertEqual(sha(lib.canonical(r)), whole, name)
                self.assertNotIn("extensions", r["lock"])

    def test_extension_is_opt_in(self):
        self.assertNotIn("geometry", lib.Package().kinds)
        self.assertIn("geometry", lib.Package(extensions=[EXT_ID]).kinds)
        project = example("seed-adrift")
        del project["extensions"]
        with self.assertRaisesRegex(lib.Invalid, "does not name"):
            lib.compose(project, lib.check_package(extensions=[EXT_ID]), pinned=False)
        with self.assertRaisesRegex(lib.Invalid, "load extension"):
            lib.compose(example("seed-adrift"), lib.check_package())

    def test_extension_digest_is_stable_and_scoped(self):
        d = lib.extension_digest(EXT)
        self.assertEqual(d, lib.extension_digest(EXT))
        with Copy() as root:
            ext = root / "extensions" / "interface"
            (ext / "README.md").write_text("changed")
            (ext / "examples" / "seed-adrift.json").write_text("{}")
            (ext / "tests" / "extra.txt").write_text("x")
            self.assertEqual(lib.extension_digest(ext), d)
            (ext / "components" / "hit.interface" / "hit.metal").write_text("// edited\n")
            self.assertNotEqual(lib.extension_digest(ext), d)
            with self.assertRaisesRegex(lib.Invalid, "digest does not match"):
                lib.check_package(root, [EXT_ID])


class Examples(unittest.TestCase):
    def setUp(self):
        self.pkg = lib.check_package(extensions=[EXT_ID])

    def test_examples_compose_against_their_pins(self):
        for name in ("escort-light", "seed-adrift"):
            r = lib.compose(example(name), self.pkg)
            self.assertEqual(r["lock"]["digest"], STARTER)
            self.assertEqual(r["lock"]["extensions"], {EXT_ID: f"{EXT_ID}@0.1.0 {lib.extension_digest(EXT)}"})
            for cid in ("hit.interface", "ellipsoid.geometry", "scene.interface"):
                self.assertIn(cid, r["lock"]["components"])
            # compose(project) alone loads the extension the project names.
            self.assertEqual(lib.compose(example(name))["metal"], r["metal"])

    def test_compose_is_repeatable(self):
        a = lib.compose(example("escort-light"), self.pkg)
        b = lib.compose(example("escort-light"), lib.check_package(extensions=[EXT_ID]))
        self.assertEqual(lib.canonical(a), lib.canonical(b))

    def test_paper_and_geometry_share_depth_and_shadows(self):
        metal = lib.compose(example("escort-light"), self.pkg)["metal"]
        self.assertIn("float4 casters[2] = {float4(pose_glider.pos, i_glider.scale_m), "
                      "float4(pose_lantern.pos, ellipsoid_bound(i_lantern))};", metal)
        self.assertIn("casters, 2, depth);", metal)
        paper = metal.index("glider_shape(i_glider")
        geo = metal.index("SurfaceHit h = ellipsoid_hit(i_lantern, scene_local(ray.o - p.pos, p), scene_local(ray.d, p), t);")
        mist = metal.index("col = mist_apply(i_mist")
        self.assertLess(paper, geo)
        self.assertLess(geo, mist)
        self.assertIn("if (h.t < depth) {\n            depth = h.t;\n"
                      "            col = glow_shade(i_lamp, hit_to_world(h, p), ray.d, L, t);", metal)

    def test_geometry_can_be_the_camera_target(self):
        metal = lib.compose(example("seed-adrift"), self.pkg)["metal"]
        self.assertIn("CameraRay ray = camera_rig_ray(i_camera, uv, t, pose_seed, anchor);", metal)

    def test_material_swaps_without_touching_geometry(self):
        base = example("seed-adrift")
        glow = copy.deepcopy(base)
        instance(glow, "husk").update(component="glow.shading@0.1.0", preset="glow.answering-light")
        a = lib.compose(base, self.pkg)
        b = lib.compose(glow, self.pkg, pinned=False)
        ba, bb = blocks(a["metal"]), blocks(b["metal"])
        self.assertEqual(ba["ellipsoid.geometry"], bb["ellipsoid.geometry"])
        self.assertEqual(ba["hit.interface"], bb["hit.interface"])
        self.assertIn("matte.shading", ba)
        self.assertNotIn("matte.shading", bb)
        self.assertIn("glow.shading", bb)
        self.assertEqual(a["controls"]["seed"], b["controls"]["seed"])
        changed = [(x, y) for x, y in zip(a["metal"].split("\n// Instances\n")[1].splitlines(),
                                          b["metal"].split("\n// Instances\n")[1].splitlines()) if x != y]
        self.assertEqual(len(changed), 2)  # the husk constant and the shade call, nothing else
        self.assertTrue(changed[0][0].startswith("constant MatteControls i_husk"))
        self.assertTrue(changed[0][1].startswith("constant GlowControls i_husk"))
        self.assertIn("matte_shade(i_husk", changed[1][0])
        self.assertIn("glow_shade(i_husk", changed[1][1])
        # The lock follows: the swapped project pins glow and drops matte.
        self.assertIn("glow.shading", b["lock"]["components"])
        self.assertNotIn("matte.shading", b["lock"]["components"])

    def test_same_material_on_two_geometries(self):
        project = example("escort-light")
        project["instances"].append({"id": "mote", "component": "ellipsoid.geometry@0.1.0",
                                     "preset": "ellipsoid.glow-mote", "attach": {"material": "lamp", "motion": "glider_path"}})
        metal = lib.compose(project, self.pkg, pinned=False)["metal"]
        self.assertEqual(metal.count("// glow.shading@"), 1)
        self.assertIn("glow_shade(i_lamp, hit_to_world(h, p)", metal)
        self.assertEqual(metal.count("glow_shade(i_lamp"), 2)


class Rejections(unittest.TestCase):
    def setUp(self):
        self.pkg = lib.check_package(extensions=[EXT_ID])

    def reject(self, project, pattern):
        with self.assertRaisesRegex(lib.Invalid, pattern):
            lib.compose(project, self.pkg, pinned=False)

    def test_kind_mismatches(self):
        p = example("seed-adrift")
        instance(p, "seed")["attach"]["material"] = "lake"
        self.reject(p, "material needs a shading, but lake is a surface")
        p = example("escort-light")
        instance(p, "glider")["attach"]["material"] = "lamp"
        self.reject(p, "material needs a material, but lamp is a shading")
        p = example("escort-light")
        instance(p, "lantern")["attach"]["material"] = "paper"
        self.reject(p, "material needs a shading, but paper is a material")
        # Geometry stands in for a shape only where no capability is asked: never as water.
        p = example("seed-adrift")
        instance(p, "drift")["attach"]["surface"] = "seed"
        self.reject(p, "surface needs a surface, but seed is a geometry")

    def test_missing_hit_attribute_is_rejected(self):
        with Copy() as root:
            path = root / "extensions/interface/components/ellipsoid.geometry/component.json"
            edit(path, lambda m: m["hit_attributes"].remove("thickness"))
            pkg = lib.Package(root, [EXT_ID])
            m = pkg.components["ellipsoid.geometry"]
            m["digest"] = lib.component_digest(path.parent, m)
            path.write_text(json.dumps(m, indent=1) + "\n")
            with self.assertRaisesRegex(lib.Invalid, r"glow.shading reads hit attributes \['thickness'\]"):
                lib.check_package(root, [EXT_ID])  # glow's own test scene
            pkg = lib.Package(root, [EXT_ID])
            lib.compose(example("seed-adrift"), pkg, pinned=False)  # matte needs no thickness

    def test_unknown_hit_attribute_is_rejected(self):
        with Copy() as root:
            path = root / "extensions/interface/components/matte.shading/component.json"
            edit(path, lambda m: m["requires_hit"].append("colour"))
            with self.assertRaisesRegex(lib.Invalid, "requires_hit must list"):
                lib.check_package(root, [EXT_ID])

    def test_invalid_controls(self):
        for iid, name, value, pattern in [("seed", "ribs", 0, "outside"), ("seed", "ribs", 2.5, "integer"),
                                          ("seed", "radii_m", [0.01, -0.01, 0.01], "outside"),
                                          ("seed", "radii_m", [0.01, 0.01], "three numbers"),
                                          ("husk", "albedo", [1.2, 0.5, 0.5], "outside"),
                                          ("seed", "swell_hz", float("nan"), "outside")]:
            p = example("seed-adrift")
            instance(p, iid).setdefault("controls", {})[name] = value
            self.reject(p, pattern)
        p = example("escort-light")
        instance(p, "lamp")["controls"] = {"seed": 70000}
        self.reject(p, "outside")
        instance(p, "lamp")["controls"] = {"glow": 1}
        self.reject(p, "has no control glow")

    def test_preset_for_other_shading_is_rejected(self):
        p = example("seed-adrift")
        instance(p, "husk")["preset"] = "glow.warm-lamp"
        self.reject(p, "is for glow.shading")

    def test_bad_extension_references(self):
        for refs, pattern in [(["aether.interface"], "id@version"), (["aether.interface@0.1"], "id@version"),
                              (["aether.interface@0.1.0", "aether.interface@0.1.0"], "unique"),
                              (["aether.interface@0.2.0"], "load extension")]:
            p = example("seed-adrift")
            p["extensions"] = refs
            self.reject(p, pattern)
        with self.assertRaisesRegex(lib.Invalid, "unknown extension"):
            lib.Package(extensions=["missing.fake"])
        with self.assertRaisesRegex(lib.Invalid, "is 0.1.0, not 9.9.9"):
            lib.Package(extensions=["aether.interface@9.9.9"])


class ExtensionRules(unittest.TestCase):
    def tamper(self, fn, pattern, file="aether-extension.json"):
        with Copy() as root:
            edit(root / "extensions/interface" / file, fn)
            with self.assertRaisesRegex(lib.Invalid, pattern):
                lib.check_package(root, [EXT_ID])

    def test_extension_cannot_replace_a_starter_kind(self):
        self.tamper(lambda x: x["kinds"].update(shape={"entries": []}), "redefines kind shape")

    def test_extension_pins_the_starter(self):
        self.tamper(lambda x: x["requires"]["package"].update(digest="sha256:" + "0" * 64), "written against")
        self.tamper(lambda x: x["requires"]["package"].update(version="0.2.0"), "requires aether.starter@0.2.0")

        self.tamper(lambda x: x["requires"]["package"].pop("digest"), "written against")

    def test_nested_links_rejected_before_loading_or_digesting(self):
        for name in ("presets.json", "components", "components/glow.shading/extra"):
            with self.subTest(name=name), Copy() as root:
                folder = root / "extensions/interface"
                path = folder / name
                if path.exists():
                    path.rename(root / "outside")
                path.symlink_to(root / "outside")
                with self.assertRaisesRegex(lib.Invalid, "symlink"):
                    lib.check_package(root, [EXT_ID])
                with self.assertRaisesRegex(lib.Invalid, "symlink"):
                    lib.extension_digest(folder)

    def test_malformed_manifest_is_rejected(self):
        self.tamper(lambda x: x.pop("requires"), "needs requires.package")
        self.tamper(lambda x: x.update(format="aether.extension/9"), "format must be")

    def test_presets_stay_inside_the_extension(self):
        self.tamper(lambda x: x["presets"].append({"id": "lake.mine", "component": "lake.surface", "version": "0.1.0",
                                                   "summary": "", "controls": {}}), "own components", "presets.json")
        self.tamper(lambda x: x["presets"].append(dict(x["presets"][0])), "duplicate preset", "presets.json")

    def test_component_ids_cannot_collide(self):
        with Copy() as root:
            ext = root / "extensions/interface"
            shutil.copytree(root / "components/lake.surface", ext / "components/lake.surface")
            edit(ext / "aether-extension.json", lambda x: x["components"].append("lake.surface"))
            with self.assertRaisesRegex(lib.Invalid, "duplicate component lake.surface"):
                lib.Package(root, [EXT_ID])

    def test_outside_code_needs_license_and_notices(self):
        def outside(m):
            m["provenance"].update(origin="extracted", modifications=["x"], sources=[{
                "repository": "https://github.com/gokayfem/glsl-studies", "commit": "1" * 40, "path": "a.glsl",
                "sha256": "0" * 64, "symbols": ["f"], "lines": "1-2"}])
        self.tamper(outside, "needs a license and shipped notices", "components/matte.shading/component.json")

    def test_required_slots_and_entries(self):
        self.tamper(lambda m: m["attach"].pop("motion"), "requires attach slot motion",
                    "components/ellipsoid.geometry/component.json")
        with Copy() as root:
            src = root / "extensions/interface/components/ellipsoid.geometry/ellipsoid.metal"
            src.write_text(src.read_text().replace("ellipsoid_bound(", "ellipsoid_size("))
            with self.assertRaisesRegex(lib.Invalid, "missing entry ellipsoid_bound"):
                lib.check_package(root, [EXT_ID])

    def test_symlinked_extension_is_rejected(self):
        with Copy() as root:
            (root / "extensions/linked").symlink_to(root / "extensions/interface")
            with self.assertRaisesRegex(lib.Invalid, "symlink"):
                lib.extension_dirs(root)


class TestAdapter(unittest.TestCase):
    """The pattern for sibling workstreams: a test-only extension folder, passed by path, that requires
    aether.interface and stands in for a dependency that has not merged yet."""

    def test_sibling_extension_builds_on_the_interface(self):
        with tempfile.TemporaryDirectory() as tmp:
            stub = Path(tmp) / "stub"
            comp = stub / "components" / "stub-glow.shading"
            comp.mkdir(parents=True)
            src = (EXT / "components/glow.shading")
            shutil.copy(src / "glow.metal", comp / "stub.metal")
            (comp / "stub.metal").write_text((comp / "stub.metal").read_text().replace("glow_shade(constant GlowControls&",
                                                                                     "stub_shade(constant StubControls&"))
            m = lib.load_json(src / "component.json")
            m.update(id="stub-glow.shading", symbol="stub", sources=["stub.metal"],
                     test_scene={"duration_s": 1, "instances": []})
            m["digest"] = lib.component_digest(comp, m)
            (comp / "component.json").write_text(json.dumps(m))
            (stub / "presets.json").write_text('{"format": "aether.presets/0.1", "presets": []}')
            x = {"format": "aether.extension/0.1", "id": "test.stub", "version": "0.0.1",
                 "requires": {"package": {"id": "aether.starter", "version": "0.1.0", "digest": STARTER},
                              "extensions": [{"id": EXT_ID, "version": "0.1.0"}]},
                 "components": ["stub-glow.shading"], "kinds": {}}
            (stub / "aether-extension.json").write_text(json.dumps(x))
            pkg = lib.check_package(ROOT, [stub])
            self.assertEqual(list(pkg.extensions), [EXT_ID, "test.stub"])  # dependency loaded first
            p = example("seed-adrift")
            p["extensions"].append("test.stub@0.0.1")
            p["instances"].append({"id": "stub", "component": "stub-glow.shading@0.1.0"})
            instance(p, "seed")["attach"]["material"] = "stub"
            r = lib.compose(p, pkg, pinned=False)
            self.assertIn("stub_shade(i_stub, hit_to_world(h, p)", r["metal"])
            self.assertEqual(set(r["lock"]["extensions"]), {EXT_ID, "test.stub"})
            indirect = lib.lock({"extensions": ["test.stub@0.0.1"]}, pkg, {})
            self.assertEqual(indirect["extensions"], r["lock"]["extensions"])
            # Sibling projects that skip the interface cannot use its kinds.
            p["extensions"] = ["test.stub@0.0.1"]
            with self.assertRaisesRegex(lib.Invalid, "does not name"):
                lib.compose(p, pkg, pinned=False)


if __name__ == "__main__":
    unittest.main()
