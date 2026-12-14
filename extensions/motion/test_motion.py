import copy
from pathlib import Path
import subprocess
import tempfile
import unittest

import bind


class Motion(unittest.TestCase):
    def test_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            inc = Path(tmp, "examples.inc")
            controls = bind.instance(bind.EXAMPLES["firefly_gathering"])
            inc.write_text("\n".join(bind.examples()) +
                           f"\ninline meadow_motion::Controls gathering() {{ return {controls}; }}\n")
            exe = Path(tmp, "verify")
            subprocess.run(["clang++", "-std=c++17", "-I", tmp, str(bind.ROOT / "verify.cpp"),
                            "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)

    def test_presets(self):
        for preset in bind.SPEC["presets"]:
            bind.resolve(dict(bind.EXAMPLES["seed_release"], preset=preset))
        path = copy.deepcopy(bind.EXAMPLES["firefly_gathering"])
        controls = bind.instance(path)
        path["subjects"].reverse()
        self.assertEqual(controls, bind.instance(path))

    def test_rejections(self):
        for key, value in [
            ("preset", "missing"), ("wind_mps", [[0, 0, 0]]),
            ("wind_mps", [[0, 0, float("inf")], [0, 0, 0]]),
            ("subjects", []), ("subjects", [[1, 25]]), ("subjects", [[-1, 1]]),
            ("subjects", [[1, 2], [1, 3]]), ("subjects", [[1, 2], [3, 2]]),
            ("subjects", [[1, -1], [3, 2]]), ("subjects", [[True, 2]]),
            ("controls", {"seed": 0.1}), ("controls", {"join_s": 0}),
            ("controls", {"gather_s": 1, "release_s": 2}),
            ("controls", {"spacing_m": 0.15}), ("controls", {"spread_m": 0.2}),
            ("controls", {"radius_m": 0.1}), ("controls", {"speed": 1}),
            ("controls", {"speed_mps": float("nan")}), ("controls", {"origin_m": [1, 2]})
        ]:
            with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                bind.resolve(dict(bind.EXAMPLES["firefly_gathering"], **{key: value}))


if __name__ == "__main__":
    unittest.main()
