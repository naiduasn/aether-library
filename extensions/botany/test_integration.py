"""Check the sealed package against the standalone API and the shared composer."""
import json
import sys
import unittest

from controls import HERE, SPEC, resolve

sys.path.insert(0, str(HERE.parents[1] / "tools"))
import aetherlib as lib


class Integration(unittest.TestCase):
    def test_sources(self):
        components = HERE / "components"
        for name in [*SPEC["sources"], "hit_adapter.metal"]:
            self.assertEqual((components / "botany.interface" / name).read_bytes(),
                             (HERE / name).read_bytes())
        wrappers = (HERE / "interface_entries.metal").read_text()
        for kind in ("geometry", "shading"):
            source = components / ("botany." + kind) / (kind + ".metal")
            self.assertIn(source.read_text().strip(), wrappers)

    def test_examples(self):
        records = json.loads((HERE / "examples.json").read_text())
        for name in ("closeup", "meadow"):
            project = lib.load_json(HERE / "examples" / (name + ".json"))
            result = lib.compose(project)
            metal = result["metal"]
            self.assertEqual(metal.count("struct BotanyPlantControls"), 1)
            self.assertEqual(metal.count("struct BotanyFinishControls"), 1)
            self.assertEqual(metal.count("hit_to_world(h, p)"), len(records[name]))
            for i, row in enumerate(records[name]):
                key = row["geometry"] + str(i)
                values = result["controls"]
                self.assertEqual(values["root" + str(i)]["root_m"], row["root_m"])
                self.assertEqual(values[key], resolve(
                    "geometry", row["geometry"], interface=True, seed=row["seed"],
                    wind_mps=[.8, 0, .25] if name == "meadow" else [0, 0, 0],
                    **row.get("controls", {})))
                self.assertEqual(values[row["material"]], resolve(
                    "material", row["material"], interface=True))
                self.assertIn("botany_plant_hit(i_" + key + ",", metal)
                self.assertIn("botany_finish_shade(i_" + row["material"] + ",", metal)

    def test_swap_and_capability(self):
        project = lib.load_json(HERE / "examples/closeup.json")
        palette = next(i for i in project["instances"] if i["id"] == "parchment")
        palette.update(preset="botany.green")
        swap = lib.compose(project, pinned=False)
        self.assertEqual(swap["controls"]["parchment"], resolve("material", "green", interface=True))
        self.assertIn("botany_plant_hit(i_maple0,", swap["metal"])
        palette.update(component="matte.shading@0.1.0", preset="matte.dry-husk")
        with self.assertRaisesRegex(lib.Invalid, "edge"):
            lib.compose(project, pinned=False)
        palette.update(component="glow.shading@0.1.0", preset="glow.warm-lamp")
        with self.assertRaisesRegex(lib.Invalid, "thickness"):
            lib.compose(project, pinned=False)


if __name__ == "__main__":
    unittest.main()
