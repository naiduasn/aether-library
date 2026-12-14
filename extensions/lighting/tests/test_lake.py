"""CPU checks of skyfill_lake: lake.surface's waves plus the skyfill lake.metal compiled as C++ with mock
callbacks. No GPU, no rendering, no Metal compile. SCRATCH=<dir> sets where the temporary build goes."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "tools"))
import aetherlib as lib

SURFACE = REPO / "components/lake.surface"
SKYFILL = HERE.parent / "components/skyfill.illumination"


def sources():
    scene = (REPO / "components/scene.interface/scene.metal").read_text()
    structs, defaults = [], []
    for folder, name in ((SURFACE, "DEFAULTS"), (SKYFILL, "SKY_DEFAULTS")):
        m = lib.load_json(folder / "component.json")
        structs.append(lib.control_struct(m))
        values = ", ".join(lib.metal_literal(c, c["default"]) for c in m["controls"])
        defaults.append(f"#define {name} {{{values}}}")
    lakes = [(SURFACE / "lake.metal").read_text(), (SKYFILL / "lake.metal").read_text()]
    return scene, structs, lakes, defaults


@unittest.skipUnless(sys.platform == "darwin", "Apple SIMD headers required")
class Lake(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=os.environ.get("SCRATCH"))
        self.addCleanup(self.tmp.cleanup)
        self.out = Path(self.tmp.name)

    def test_cpu(self):
        scene, structs, lakes, defaults = sources()
        # The pose and fold helpers are unused by the lake; keep the types and scene_sky.
        types = scene[:scene.index("PaperSample scene_paper_miss")]
        sky = re.search(r"(?ms)^float3 scene_sky\(.*?^}", scene)[0]
        hooks = "float surface_disturbance(float2 p, float t);\n"
        code = "\n".join((types, sky, *structs, hooks, *lakes, *defaults))
        # Metal reads unsuffixed floating literals as float; C++ would read double.
        code = re.sub(r"//[^\n]*", "", code)
        code = re.sub(r"(?<![\w.])((?:\d+\.\d*|\.\d+)(?:[eE][+-]?\d+)?|\d+[eE][+-]?\d+)(?![\w.])", r"\1f", code)
        (self.out / "composed.h").write_text(code)
        (self.out / "lake_harness.cpp").write_text((HERE / "lake_harness.cpp").read_text())
        exe = self.out / "lake"
        build = subprocess.run(["clang++", "-std=c++17", "-O2", "-ffp-contract=off", str(self.out / "lake_harness.cpp"),
                                "-o", str(exe)], capture_output=True, text=True)
        self.assertEqual(build.returncode, 0, build.stderr)
        run = subprocess.run([str(exe)], capture_output=True, text=True, timeout=600)
        print("\n" + run.stdout)
        self.assertEqual(run.returncode, 0, "CPU checks failed, see FAIL lines above")


if __name__ == "__main__":
    unittest.main()
