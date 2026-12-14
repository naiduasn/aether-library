"""Serial offline contract and geometry checks. No renderer or device."""
import json
import math
from pathlib import Path
import subprocess
import tempfile
import unittest

from controls import HERE, SPEC, resolve

EXAMPLES = json.loads((HERE / "examples.json").read_text())


class Botany(unittest.TestCase):
    def test_bad_inputs(self):
        for key, value in (("seed", True), ("seed", -1), ("quality", 0), ("quality", 4),
                           ("quality", 1.5), ("species", 4), ("length_m", math.inf),
                           ("width_m", .035), ("curl_rad", math.nan), ("gust", 1)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                resolve("geometry", "maple", **{key: value})
        for color in ([0, 1], [0, -1, 0], [0, 1, math.nan], "rgb"):
            with self.assertRaises(ValueError):
                resolve("material", "green", sheet=color)
        with self.assertRaises(ValueError):
            resolve("material", "maple")

    def test_adapter(self):
        self.assertEqual(resolve("geometry", "field", interface=True)["wind_mps"], [0, 0, 0])
        with self.assertRaises(ValueError):
            resolve("geometry", "field", interface=True, wind_mps=[math.nan, 0, 0])
        with self.assertRaises(ValueError):
            resolve("material", "green", interface=True, footprint=-1)

    def test_examples(self):
        self.assertEqual(EXAMPLES["extension"], SPEC["id"] + "@" + SPEC["version"])
        rows = []
        for scene in ("meadow", "closeup"):
            for item in EXAMPLES[scene]:
                plant = resolve("geometry", item["geometry"], seed=item["seed"],
                                **item.get("controls", {}))
                palette = resolve("material", item["material"])
                root = item["root_m"]
                self.assertEqual(len(root), 3)
                self.assertTrue(all(math.isfinite(x) for x in root))
                fields = [*plant.values(), *palette.values(), root]
                rows.append(" ".join(str(x) for f in fields
                                     for x in (f if isinstance(f, list) else [f])))
        with tempfile.TemporaryDirectory(dir=HERE) as temp:
            exe = Path(temp) / "geometry"
            subprocess.run(["clang++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                            HERE / "test_geometry.cpp", "-o", exe], check=True)
            subprocess.run([exe], input="\n".join(rows), text=True, check=True, cwd=temp)


if __name__ == "__main__":
    unittest.main()
