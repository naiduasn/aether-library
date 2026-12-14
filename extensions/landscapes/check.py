"""Serial CPU checks and optional offline compilation against the shared loader."""
import hashlib
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tools"))
import aetherlib as lib

API = lib.load_json(HERE / "public-api.json")
PKG = lib.check_package(extensions=["aether.landscapes"])
LAND = PKG.components["landscape.surface"]
SKY = PKG.components["weather.atmosphere"]
EXAMPLES = sorted((HERE / "examples").glob("*.json"))


def public_source():
    # Public callers use one aggregate. Get both halves from the real resolver.
    controls = LAND["controls"] + [c for c in SKY["controls"] if c["name"] not in ("seed", "wind_mps")]
    parts = [lib.control_struct(dict(LAND, controls=controls))]
    parts.extend((HERE / path).read_text() for path in API["sources"])
    for name in ("meadow_valley", "cloud_ridge"):
        project = lib.load_json(HERE / "examples" / (name.replace("_", "-") + ".json"))
        for inst in project["instances"]:
            inst.pop("controls", None)
        resolved = lib.resolve(project, PKG)
        land, sky = (resolved[i]["controls"] for i in ("valley", "sky"))
        assert land["seed"] == sky["seed"]
        values = {**land, **sky}
        args = ", ".join(lib.metal_literal(c, values[c["name"]]) for c in controls)
        parts.append(f"constant LandscapeControls {name} = {{{args}}};")
    parts.append((HERE / "examples.metal").read_text())
    return "\n".join(parts)


def offline(root):
    prelude = []
    for item in API["engine"]["prelude"] + [m["provenance"]["sources"][0] for m in (LAND, SKY)]:
        data = (root / item["path"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != item["sha256"]:
            raise ValueError(item["path"])
        if item in API["engine"]["prelude"]:
            prelude.append(data.decode())
    visibility(prelude[0])
    sources = {"public": "\n".join(prelude + [public_source()])}
    for example in EXAMPLES:
        sources[example.stem] = prelude[0] + "\n" + lib.compose(lib.load_json(example))["metal"]
    with tempfile.TemporaryDirectory() as tmp:
        for name, source in sources.items():
            path = Path(tmp) / (name + ".metal")
            path.write_text(source)
            subprocess.run(["xcrun", "metal", "-c", "-Werror", "-Wno-unused-const-variable",
                            str(path), "-o", str(path.with_suffix(".air"))], check=True)
            print("Compiled", name)


def visibility(base):
    # Compile the pinned engine's actual noise functions as single-precision
    # C++ alongside the composed surface. Count loop visits in this copy only.
    noise = base[base.index("float hash("):base.index("float ridge(")]
    noise = re.sub(r"(?<![\w.])(\d+\.\d*|\.\d+)", r"\1f", noise)
    adapters = """
#include <cstdio>
float fract(float v) { return v - std::floor(v); }
float2 fract(float2 v) { return v - floor(v); }
float3 fract(float3 v) {
    return v - float3(std::floor(v.x), std::floor(v.y), std::floor(v.z));
}
int maxSteps = 0, maxCells = 0;
"""
    surface = PKG.source(LAND["id"])
    for bound, counter in [(288, "maxSteps"), (96, "maxCells")]:
        loop = f"for (int i = 0; i < {bound}; ++i) {{"
        assert surface.count(loop) == 1
        surface = surface.replace(loop, loop + f" {counter} = max({counter}, i+1);")
    source = (HERE / "scene.cpp").read_text() + adapters + noise + lib.control_struct(LAND) + surface
    run_cpu(source, (HERE / "visibility.cpp").read_text(), engine_noise=True)


def run_cpu(source, main, engine_noise=False):
    harness = (HERE / "queries.cpp").read_text().replace("// INSERT SOURCE", source)
    if engine_noise:
        harness = harness[:harness.index("float noise")] + source + "\n// PUBLIC TESTS"
    if main:
        harness = harness.split("// PUBLIC TESTS")[0] + main
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "queries"
        subprocess.run(["clang++", "-std=c++17", "-x", "c++", "-", "-o", str(exe)],
                       input=harness, text=True, check=True)
        subprocess.run([str(exe)], check=True)


class Tests(unittest.TestCase):
    def test_controls(self):
        for m in (LAND, SKY):
            for c in m["controls"]:
                for v in [True, None, "1", float("nan"), float("inf"), c["min"]-1, c["max"]+1]:
                    with self.assertRaises(lib.Invalid):
                        lib.check_value(c, v, m["id"])
        project = lib.load_json(EXAMPLES[0])
        for edits in [{"seed": 1.5}, {"unknown": 2}]:
            project["instances"][1]["controls"] = edits
            with self.assertRaises(lib.Invalid):
                lib.resolve(project, PKG)

    def test_public_queries(self):
        run_cpu(public_source(), None)

    def test_source_parity(self):
        # Loader sources must be regular files inside each component directory.
        terrain = (HERE / "terrain.metal").read_text().split("float3 landscape_normal")[0]
        forest = (HERE / "forest.metal").read_text()
        clouds = (HERE / "clouds.metal").read_text().split("// Optional")[0]
        clouds = clouds.replace("LandscapeControls", "WeatherControls").replace(
            "landscape_weather", "weather_density").replace("landscape_", "weather_")
        for m, expected in [(LAND, terrain), (LAND, forest), (SKY, clouds)]:
            self.assertIn(expected.strip(), PKG.source(m["id"]))

    def test_composed_queries(self):
        for path in EXAMPLES:
            metal = lib.compose(lib.load_json(path))["metal"]
            self.assertIn("landscape_shade(i_valley", metal)
            self.assertIn("weather_apply(i_sky", metal)
            parts = [(HERE / "scene.cpp").read_text()]
            for m, iid in [(LAND, "valley"), (SKY, "sky")]:
                parts.extend([lib.control_struct(m), PKG.source(m["id"])])
                parts.append(next(line for line in metal.splitlines() if f" i_{iid} = " in line))
            parts.append(lib.control_struct(PKG.components["camera.rig"]))
            parts.append(next(line for line in metal.splitlines() if " i_camera = " in line))
            run_cpu("\n".join(parts), (HERE / "hits.cpp").read_text())


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--offline":
        offline(Path(sys.argv[2]))
    else:
        unittest.main()
