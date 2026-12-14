"""Local test harness only. No scene, renderer or package registration."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tools"))
from aetherlib import check_value, Invalid, metal_literal, struct_name

SPEC = json.loads((HERE / "extension.json").read_text())
PRESETS = json.loads((HERE / SPEC["presets"]).read_text())
CONTROLS = SPEC["controls"]


def instance(name, overrides=None):
    values = {x["name"]: x["default"] for x in CONTROLS}
    edits = {**PRESETS["presets"][name], **(overrides or {})}
    if edits.keys() - values.keys():
        raise Invalid("unknown landscape control")
    values.update(edits)
    for x in CONTROLS:
        check_value(x, values[x["name"]], name)
    return ", ".join(metal_literal(x, values[x["name"]]) for x in CONTROLS)


def source():
    typ = struct_name(SPEC)
    fields = "".join(f"    {x['type']} {x['name']};\n" for x in CONTROLS)
    parts = [f"struct {typ} {{\n{fields}}};"]
    parts.extend((HERE / path).read_text() for path in SPEC["sources"])
    for name in PRESETS["presets"]:
        parts.append(f"constant {typ} {name} = {{{instance(name)}}};")
    parts.append((HERE / "examples.metal").read_text())
    return "\n".join(parts)


def offline(root):
    prelude = []
    for item in SPEC["engine"]["prelude"] + SPEC["provenance"]:
        data = (root / item["path"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != item["sha256"]:
            raise ValueError(item["path"])
        if item in SPEC["engine"]["prelude"]:
            prelude.append(data.decode())
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "check.metal"
        path.write_text("\n".join(prelude + [source()]))
        subprocess.run(["xcrun", "metal", "-c", str(path), "-o", str(path.with_suffix(".air"))],
                       check=True)


class Tests(unittest.TestCase):
    def test_controls(self):
        self.assertEqual(PRESETS["component"], SPEC["id"] + "@" + SPEC["version"])
        for x in CONTROLS:
            check_value(x, x["default"], "default")
            for v in [True, None, "1", float("nan"), float("inf"), x["min"]-1, x["max"]+1]:
                with self.assertRaises(Invalid):
                    instance("cloud_ridge", {x["name"]: v})
        for edits in [{"seed": 1.5}, {"unknown": 2}]:
            with self.assertRaises(Invalid):
                instance("meadow_valley", edits)

    def test_queries(self):
        harness = (HERE / "queries.cpp").read_text().replace("// INSERT SOURCE", source())
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp) / "queries"
            subprocess.run(["clang++", "-std=c++17", "-x", "c++", "-", "-o", str(exe)],
                           input=harness, text=True, check=True)
            subprocess.run([str(exe)], check=True)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--offline":
        offline(Path(sys.argv[2]))
    else:
        unittest.main()
