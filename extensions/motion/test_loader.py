"""aether.motion under the shared extension loader (PR #9) and bound to aether.wind (PR #8). CPU and offline only.

    AETHER_LOADER_ROOT=/path/to/interface-checkout AETHER_WIND_EXT=/path/to/wind-checkout/extensions/wind \\
        python3 -B -m unittest discover -s extensions/motion

Each loader test copies the loader root's starter data and extensions/interface, the wind extension and
this folder into a temporary directory. Defaults: this checkout and its extensions/wind, once merged.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import bind

EXT = bind.ROOT
REPO = EXT.parents[1]
EXAMPLES = sorted((EXT / "examples").glob("*.json"))
POSE = "struct Pose {\n    float3 pos, right, up, fwd;\n};\n"


def loader_root():
    for root in (os.environ.get("AETHER_LOADER_ROOT"), REPO):
        if root and "def extension_dirs" in Path(root, "tools/aetherlib.py").read_text():
            return Path(root)
    return None


def wind_ext():
    for folder in (os.environ.get("AETHER_WIND_EXT"), REPO / "extensions" / "wind"):
        if folder and Path(folder, "aether-extension.json").is_file():
            return Path(folder)
    return None


def load_lib(root):
    spec = importlib.util.spec_from_file_location("aether_loader", root / "tools" / "aetherlib.py")
    lib = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lib)
    return lib


def combined(root, dest):
    for name in ("aether-package.json", "presets.json", "components", "fixtures", "extensions/interface"):
        src = root / name
        if src.exists():
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            (shutil.copytree if src.is_dir() else shutil.copy)(src, dest / name)
    for name, folder in (("wind", wind_ext()), ("motion", EXT)):
        shutil.copytree(folder, dest / "extensions" / name, ignore=shutil.ignore_patterns("__pycache__"))
    return dest


def fills(var, comp, values):
    out = []
    for c in comp["controls"]:
        v = values[c["name"]]
        if c["type"] == "float3":
            out.append(f"{var}.{c['name']} = simd_make_float3({float(v[0])!r}f, {float(v[1])!r}f, {float(v[2])!r}f);")
        elif c["type"] == "int":
            out.append(f"{var}.{c['name']} = {v};")
        else:
            out.append(f"{var}.{c['name']} = {float(v)!r}f;")
    return "\n    ".join(out)


def bind_run(lib, pkg, result, motion, wind, times):
    """Build the composed wind.field and meadow.motion sources on the CPU. Prints the two wind samples
    at release and after the transition, then per time the bound and the baked position. Asserts the
    bound entry equals evaluate() with those samples, bit for bit."""
    w, m = pkg.components["wind.field"], pkg.components["meadow.motion"]
    checks = "".join(f"""    {{
        Pose p = meadow_flight_in_wind(c, {t}f, w), q = meadow_flight_motion(c, {t}f);
        meadow_motion::Sample s = meadow_motion::evaluate(mc, uint(c.subject), c.slot, {t}f, a, b);
        assert(simd_equal(p.pos, s.position) && simd_equal(p.fwd, s.forward) && simd_equal(p.up, s.up));
        out(p.pos); out(q.pos);
    }}
""" for t in times)
    cpp = f"""#include <simd/simd.h>
#include <cassert>
#include <cmath>
#include <cstdio>
using namespace simd;
typedef unsigned int uint;
using std::sin; using std::cos; using std::atan2; using std::sqrt; using std::exp; using std::pow;
#define float3(...) simd_make_float3(__VA_ARGS__)
#define constant const
{POSE}{lib.control_struct(w)}{pkg.source("wind.field")}
{lib.control_struct(m)}{pkg.source("meadow.motion")}
#undef float3
static void out(float3 v) {{ std::printf("%.9g %.9g %.9g\\n", v.x, v.y, v.z); }}
int main() {{
    WindFieldControls w;
    {fills("w", w, result["controls"][wind])}
    MeadowFlightControls c;
    {fills("c", m, result["controls"][motion])}
    meadow_motion::Controls mc = meadow_flight_controls(c);
    assert(simd_equal(mc.origin_m, c.origin_m) && mc.seed == c.seed && mc.spacing_m == c.spacing_m);
    float end = mc.release_s + mc.ramp_s + mc.transition_s;
    float3 a = wind_velocity(wind_field_view(w), mc.origin_m, mc.release_s);
    float3 b = wind_velocity(wind_field_view(w), mc.origin_m, end);
    out(a); out(b);
{checks}}}
"""
    with tempfile.TemporaryDirectory() as d:
        Path(d, "bound.cpp").write_text(cpp)
        subprocess.run(["clang++", "-std=c++17", "-O1", "bound.cpp", "-o", "bound"], cwd=d, check=True)
        rows = subprocess.run(["./bound"], cwd=d, capture_output=True, text=True, check=True).stdout.splitlines()
    return [[float(x) for x in row.split()] for row in rows]


class Export(unittest.TestCase):
    def test_loader_files_match_component_json_and_sources(self):
        for name in bind.COPIED:
            self.assertEqual((bind.COMPONENT / name).read_text(), (EXT / name).read_text(), name)
        self.assertTrue(bind.fragment().startswith((bind.COMPONENT / "controls.metal").read_text()))
        self.assertEqual(json.loads((EXT / "presets.json").read_text()), bind.loader_presets())
        comp = json.loads((bind.COMPONENT / "component.json").read_text())
        self.assertEqual(comp, bind.loader_component(lambda folder, c: comp["digest"]))


@unittest.skipUnless(loader_root() and wind_ext(),
                     "set AETHER_LOADER_ROOT (PR #9 checkout) and AETHER_WIND_EXT (PR #8 extensions/wind)")
class Loader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib = load_lib(loader_root())
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = combined(loader_root(), Path(cls.tmp.name))
        cls.pkg = cls.lib.check_package(cls.dir, ["aether.motion"])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_check_discovers_motion_after_wind(self):
        self.assertEqual(list(self.pkg.extensions), ["aether.wind", "aether.motion"])
        done = self.lib.check_extensions(self.dir)
        self.assertTrue(any(line.startswith("aether.motion@0.1.0 ") for line in done), done)
        self.assertIn(POSE, self.pkg.source("scene.interface"))  # the CPU stub below is the real Pose

    def test_examples_compose_pinned_and_pass_bind_rules(self):
        for path in EXAMPLES:
            with self.subTest(example=path.name):
                p = json.loads(path.read_text())
                r = self.lib.compose(p, self.pkg)
                self.assertEqual(set(r["lock"]["extensions"]), {"aether.wind", "aether.motion"})
                members = [i for i in p["instances"] if i["component"].startswith("meadow.motion@")]
                self.assertTrue(members)
                for inst in members:
                    self.assertIn(f"meadow_flight_in_wind(i_{inst['id']}, t, i_{inst['attach']['wind']})", r["metal"])
                    v = r["controls"][inst["id"]]
                    subjects = [[r["controls"][i["id"]]["subject"], r["controls"][i["id"]]["slot"]] for i in members]
                    bind.resolve({"preset": "valley", "subjects": subjects,
                                  "controls": {k: v[k] for k in bind.FIELDS},
                                  "wind_mps": [v["wind_start_mps"], v["wind_end_mps"]]})

    def test_unique_members_within_each_formation(self):
        for field in ("slot", "subject"):
            p = json.loads((EXT / "examples/gathering-pair.json").read_text())
            lead, friend = [x["controls"] for x in p["instances"] if x["component"].startswith("meadow.motion@")]
            friend[field] = lead[field]
            with self.assertRaisesRegex(self.lib.Invalid, "duplicate subject or slot"):
                self.lib.compose(p, self.pkg)
            friend["seed"] += 1
            self.lib.compose(p, self.pkg)

    def test_selected_wind_drives_pose_and_anchor(self):
        p = json.loads((EXT / "examples/released-in-the-gust.json").read_text())
        p["instances"].append(dict(id="other", component="wind.field@0.1.0", controls={"heading_deg": 180}))
        path = next(i for i in p["instances"] if i["id"] == "leaf_path")
        for key in ("air", "other", None):
            path["attach"] = {"wind": key} if key else {}
            src = self.lib.compose(p, self.pkg, pinned=False)["metal"]
            for t in ("t", "i_camera.anchor_time_s"):
                call = (f"meadow_flight_in_wind(i_leaf_path, {t}, i_{key})" if key
                        else f"meadow_flight_motion(i_leaf_path, {t})")
                self.assertIn(call, src)
        path["controls"].update(slot=2, gather_s=0)
        with self.assertRaisesRegex(self.lib.Invalid, "gather precedes"):
            self.lib.compose(p, self.pkg, pinned=False)

    def test_baked_wind_is_the_attached_wind_field(self):
        """Real binding: meadow_flight_in_wind() on the composed wind.field equals evaluate() with its two
        samples, and each example's baked wind_start/end_mps are exactly those samples."""
        for path in EXAMPLES:
            p = json.loads(path.read_text())
            r = self.lib.compose(p, self.pkg)
            for inst in p["instances"]:
                if not inst["component"].startswith("meadow.motion@"):
                    continue
                with self.subTest(example=path.name, instance=inst["id"]):
                    rows = bind_run(self.lib, self.pkg, r, inst["id"], inst["attach"]["wind"], (0.5, 2.0, 4.5, 9.0))
                    v = r["controls"][inst["id"]]
                    self.assertEqual(rows[:2], [v["wind_start_mps"], v["wind_end_mps"]])
                    self.assertGreater(sum(x * x for x in rows[1]), 0.01)  # the wind does move it
                    for bound, baked in zip(rows[2::2], rows[3::2]):
                        self.assertEqual(bound, baked)

    def test_projects_must_name_motion(self):
        p = json.loads(EXAMPLES[0].read_text())
        p["extensions"] = ["aether.wind@0.1.0"]
        with self.assertRaisesRegex(self.lib.Invalid, "does not name"):
            self.lib.compose(p, self.pkg, pinned=False)

    def test_composed_motion_compiles_as_metal(self):
        if subprocess.run(["xcrun", "-sdk", "macosx", "metal", "-v"], capture_output=True).returncode:
            self.skipTest("Metal Toolchain not installed")
        p = json.loads(EXAMPLES[0].read_text())
        r = self.lib.compose(p, self.pkg)
        head, inst = r["metal"].split("\n// Instances\n")
        parts = re.split(r"^(// [\w.-]+@\S+ sha256:\w+\n)", head, flags=re.M)
        blocks = {mark.split("@")[0][3:]: mark + body for mark, body in zip(parts[1::2], parts[2::2])}
        consts = "".join(line + "\n" for line in inst.splitlines() if line.startswith(
            ("constant WindFieldControls", "constant MeadowFlightControls")))
        motion = next(i for i in p["instances"] if i["component"].startswith("meadow.motion@"))
        m, w = motion["id"], motion["attach"]["wind"]
        src = ("#include <metal_stdlib>\nusing namespace metal;\n" + POSE + blocks["wind.field"] + blocks["meadow.motion"] +
               consts + "kernel void probe(device float3* o [[buffer(0)]], uint i [[thread_position_in_grid]]) {\n"
               f"    o[i] = meadow_flight_in_wind(i_{m}, float(i), i_{w}).pos + meadow_flight_motion(i_{m}, float(i)).fwd;\n}}\n")
        with tempfile.TemporaryDirectory() as d:
            Path(d, "m.metal").write_text(src)
            subprocess.run(["xcrun", "-sdk", "macosx", "metal", "-std=metal3.0", "-Werror", "-Wno-unused-const-variable", "-c", "m.metal", "-o", "m.air"],
                           cwd=d, check=True)


if __name__ == "__main__":
    unittest.main()
