"""aether.wind under the shared extension loader (PR #9, aether.extension/0.1). CPU and offline only.

    AETHER_LOADER_ROOT=/path/to/interface-checkout .venv/bin/python -m unittest discover -s extensions/wind/tests

The loader root is any checkout whose tools/aetherlib.py loads extensions (this one, once #9 merges).
Each test copies that root's starter data and extensions/interface plus this folder into a temporary
directory, so nothing outside this folder is edited. Without a loader the loader tests are skipped.
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

EXT = Path(__file__).resolve().parents[1]
REPO = EXT.parents[1]
sys.path.insert(0, str(EXT / "tools"))
import wind  # noqa: E402

M = wind.load()
EXAMPLES = sorted((EXT / "examples").glob("*.json"))


def loader_root():
    for root in (os.environ.get("AETHER_LOADER_ROOT"), REPO):
        if root and "def extension_dirs" in Path(root, "tools/aetherlib.py").read_text():
            return Path(root)
    return None


def load_lib(root):
    spec = importlib.util.spec_from_file_location("aether_loader", root / "tools" / "aetherlib.py")
    lib = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lib)
    return lib


def combined(root, dest, extensions=(("wind", EXT),)):
    """Starter data and extensions/interface from the loader root, plus the given extension folders."""
    for name in ("aether-package.json", "presets.json", "components", "fixtures", "extensions/interface"):
        src = root / name
        if src.exists():
            (dest / name).parent.mkdir(parents=True, exist_ok=True)
            (shutil.copytree if src.is_dir() else shutil.copy)(src, dest / name)
    for name, folder in extensions:
        shutil.copytree(folder, dest / "extensions" / name, ignore=shutil.ignore_patterns("__pycache__"))
    return dest


class Export(unittest.TestCase):
    def test_loader_files_match_extension_json_and_wind_metal(self):
        self.assertEqual((wind.COMPONENT / "field.metal").read_text(), wind.field_source())
        self.assertEqual(json.loads((EXT / "presets.json").read_text()), wind.loader_presets(M))
        self.assertEqual(json.loads((wind.COMPONENT / "component.json").read_text()), wind.loader_component(M))


@unittest.skipUnless(loader_root(), "set AETHER_LOADER_ROOT to a checkout with the extension loader (PR #9)")
class Loader(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = loader_root()
        cls.lib = load_lib(cls.root)
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = combined(cls.root, Path(cls.tmp.name))
        cls.pkg = cls.lib.check_package(cls.dir, ["aether.wind"])

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_check_discovers_wind_beside_interface(self):
        done = self.lib.check_extensions(self.dir)
        self.assertTrue(any(line.startswith("aether.wind@0.1.0 ") for line in done), done)

    def test_examples_compose_pinned_and_match_wind_py(self):
        for path in EXAMPLES:
            with self.subTest(example=path.name):
                ex = json.loads(path.read_text())
                r = self.lib.compose(ex, self.pkg)
                self.assertIn("constant WindFieldControls i_wind = {", r["metal"])
                self.assertEqual(set(r["lock"]["extensions"]), {"aether.wind"})
                comp = self.pkg.components["wind.field"]
                flat = []
                for c in comp["controls"]:
                    v = r["controls"]["wind"][c["name"]]
                    flat += v if c["type"] == "float3" else [v]
                w = ex["wind"]
                self.assertEqual([float(v) for v in flat],
                                 wind.pack(M, *wind.resolve(M, w.get("preset"), w.get("controls"), w.get("gusts"), w.get("cues"))))

    def test_projects_must_opt_in(self):
        p = json.loads(EXAMPLES[0].read_text())
        p["extensions"] = []
        with self.assertRaisesRegex(self.lib.Invalid, "does not name"):
            self.lib.compose(p, self.pkg, pinned=False)
        for path in sorted((self.dir / "fixtures").glob("*.json")):
            self.assertNotIn("extensions", self.lib.compose(self.lib.load_json(path), self.pkg)["lock"])

    def test_composed_layout_runs_the_public_api(self):
        """The composer's struct, field.metal and entries.metal on the CPU: the view gives the probe's answers."""
        comp = self.pkg.components["wind.field"]
        packed = wind.pack(M, *wind.resolve(M, "valley-crossing", {"seed": 4242}))
        it = iter(packed)
        fills = []
        for c in comp["controls"]:
            if c["type"] == "float3":
                fills.append(f"c.{c['name']} = simd_make_float3({next(it)!r}f, {next(it)!r}f, {next(it)!r}f);")
            else:
                fills.append(f"c.{c['name']} = {next(it)!r}f;")
        queries = [(0.0, 0.4, 0.0, 4.8), (3.0, 25.0, 30.0, 9.9), (-5.0, 0.3, 80.0, 15.0)]
        calls = "".join(f"    out(wind_velocity(wind_field_view(c), simd_make_float3({x}f, {y}f, {z}f), {t}f));\n"
                        for x, y, z, t in queries)
        cpp = ("#include <simd/simd.h>\n#include <cmath>\n#include <cstdio>\nusing namespace simd;\ntypedef unsigned int uint;\n"
               "#define WIND_CONSTANT const\n#define float3(...) simd_make_float3(__VA_ARGS__)\n"
               + self.lib.control_struct(comp) + self.pkg.source("wind.field") +
               "\n#undef float3\nstatic void out(float3 v) { std::printf(\"%.9g %.9g %.9g\\n\", v.x, v.y, v.z); }\n"
               "int main() {\n    WindFieldControls c;\n    " + "\n    ".join(fills) + "\n" + calls + "}\n")
        with tempfile.TemporaryDirectory() as d:
            Path(d, "view.cpp").write_text(cpp)
            subprocess.run(["clang++", "-std=c++17", "-O3", "-Wall", "-Werror", "view.cpp", "-o", "view"], cwd=d, check=True)
            got = [[float(x) for x in row.split()] for row in subprocess.run(
                ["./view"], cwd=d, capture_output=True, text=True, check=True).stdout.splitlines()]
        self.assertEqual(got, wind.probe(packed, [("v", *q) for q in queries]))

    def test_complete_scenes_compile(self):
        if not os.environ.get("AETHER_ROOT"):
            self.skipTest("set AETHER_ROOT to compile complete scenes")
        base = Path(os.environ["AETHER_ROOT"], "engine/base.metal").read_text()
        for path in EXAMPLES:
            metal = self.lib.compose(json.loads(path.read_text()), self.pkg)["metal"]
            subprocess.run(["xcrun", "-sdk", "macosx", "metal", "-std=metal3.0", "-Werror",
                            "-Wno-unused-const-variable", "-x", "metal", "-c", "-", "-o", "/dev/null"],
                           input=base+"\n"+metal, text=True, check=True)

    def test_composed_wind_compiles_as_metal(self):
        if subprocess.run(["xcrun", "-sdk", "macosx", "metal", "-v"], capture_output=True).returncode:
            self.skipTest("Metal Toolchain not installed")
        r = self.lib.compose(json.loads(EXAMPLES[0].read_text()), self.pkg)
        head, inst = r["metal"].split("\n// Instances\n")
        block = head[head.index("// wind.field@"):]
        const = next(line for line in inst.splitlines() if line.startswith("constant WindFieldControls"))
        src = ("#include <metal_stdlib>\nusing namespace metal;\n" + block + const +
               "\nkernel void probe(device float3* o [[buffer(0)]], uint i [[thread_position_in_grid]]) {\n"
               "    o[i] = wind_lagged(wind_field_view(i_wind), float3(i), 4.f, .5f) * wind_speed_bound(wind_field_view(i_wind));\n}\n")
        with tempfile.TemporaryDirectory() as d:
            Path(d, "w.metal").write_text(src)
            subprocess.run(["xcrun", "-sdk", "macosx", "metal", "-std=metal3.0", "-Werror", "-c", "w.metal", "-o", "w.air"],
                           cwd=d, check=True)


if __name__ == "__main__":
    unittest.main()
