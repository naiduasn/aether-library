"""Local fragment emitter for meadow.motion, independent of the starter composer."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPEC = json.loads((ROOT / "component.json").read_text())
EXAMPLES = json.loads((ROOT / "examples.json").read_text())
FIELDS = {field["name"]: field for field in SPEC["controls"]}


def number(value, low, high, integer=False):
    types = (int,) if integer else (int, float)
    if type(value) not in types or not low <= value <= high:
        raise ValueError(f"expected {'integer' if integer else 'number'} in [{low}, {high}]")
    return value


def vector(value, low, high):
    if not isinstance(value, list) or len(value) != 3:
        raise ValueError("expected a 3-vector")
    return [number(x, low, high) for x in value]


def resolve(path):
    if not isinstance(path, dict) or set(path) != {"preset", "controls", "subjects", "wind_mps"}:
        raise ValueError("invalid path fields")
    preset = path["preset"]
    if not isinstance(preset, str) or preset not in SPEC["presets"]:
        raise ValueError("unknown preset")
    values = {}
    defaults = {key: field["default"] for key, field in FIELDS.items()}
    for edits in (defaults, SPEC["presets"][preset], path["controls"]):
        if not isinstance(edits, dict) or edits.keys() - FIELDS.keys():
            raise ValueError("unknown control")
        for key, value in edits.items():
            field = FIELDS[key]
            bounds = field["min"], field["max"]
            if field["type"] == "float3":
                values[key] = vector(value, *bounds)
            else:
                values[key] = number(value, *bounds, field["type"] == "int")

    wind = path["wind_mps"]
    if not isinstance(wind, list) or len(wind) != 2:
        raise ValueError("expected two wind samples")
    for sample in wind:
        vector(sample, -50, 50)
    subjects = path["subjects"]
    if not isinstance(subjects, list) or not 1 <= len(subjects) <= 25:
        raise ValueError("expected 1 to 25 subjects")
    ids, slots = set(), set()
    for pair in subjects:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("expected [subject, slot]")
        identity = number(pair[0], 0, 4294967295, True)
        slot = number(pair[1], -1 if len(subjects) == 1 else 0, 24, True)
        if identity in ids or slot in slots:
            raise ValueError("duplicate identity or slot")
        ids.add(identity)
        slots.add(slot)
    if -1 not in slots:
        if values["gather_s"] < values["release_s"]:
            raise ValueError("gather precedes release")
        if values["spread_m"] < values["spacing_m"]:
            raise ValueError("formation must contract or hold")
        # Each member can depart horizontally by 2 radii plus one sway.
        if values["spacing_m"] <= 4 * values["radius_m"] + 2 * values["sway_m"]:
            raise ValueError("formation envelopes overlap")
    return values


def literal(value):
    if isinstance(value, list):
        return "float3(" + ", ".join(map(literal, value)) + ")"
    return repr(float(value)) + "f"


def fragment():
    fields = "".join(f"    {f['type']} {key};\n" for key, f in FIELDS.items())
    source = (ROOT / SPEC["sources"][0]).read_text()
    return "namespace meadow_motion {\nstruct Controls {\n" + fields + "};\n}\n" + source


def instance(path):
    values = resolve(path)
    args = [str(v) if FIELDS[k]["type"] == "int" else literal(v) for k, v in values.items()]
    return "meadow_motion::Controls{" + ", ".join(args) + "}"


def examples():
    yield fragment()
    for name, path in EXAMPLES.items():
        winds = ", ".join(map(literal, path["wind_mps"]))
        for subject, slot in path["subjects"]:
            yield (f"inline meadow_motion::Sample {name}_{subject}(float t) {{\n"
                   f"    return meadow_motion::evaluate({instance(path)}, "
                   f"{subject}u, {slot}, t, {winds});\n}}")


# Shared loader (aether.extension/0.1) view. component.json and the root .metal files stay the source
# of truth; `python3 -B bind.py export` derives presets.json and components/meadow.motion/ from them
# (the loader reads Metal only from a component folder). test_loader.py fails if they drift.
COMPONENT = ROOT / "components" / "meadow.motion"
COPIED = ("performance.metal", "wind_adapter.metal")
LOADER_EXTRA = [
    {"name": "subject", "type": "int", "unit": "id", "min": 0, "max": 2147483647, "default": 0,
     "description": "Persistent subject identity; with seed it sets the phase. Keep it across edits."},
    {"name": "slot", "type": "int", "unit": "cell", "min": -1, "max": 24, "default": -1,
     "description": "-1 solo, otherwise a persistent cell of the 5x5 formation centred on 12."},
    {"name": "wind_start_mps", "type": "float3", "unit": "m/s", "min": -50, "max": 50, "default": [0, 0, 0],
     "description": "Wind at release, used when no wind is bound. tools bake it from an attached wind."},
    {"name": "wind_end_mps", "type": "float3", "unit": "m/s", "min": -50, "max": 50, "default": [0, 0, 0],
     "description": "Wind after ramp_s + transition_s, used when no wind is bound."},
]
PRESET_SUMMARIES = {
    "valley": "Samara: sinks at 0.68 m/s while autorotating at 2.3 Hz on a 3.7 cm orbit.",
    "meadow": "Firefly hover: slow forward travel, soft sway, light wind follow; a group gathers to 0.32 m.",
    "petal": "Petal fall: slow sink with wide flutter and sway.",
    "crossing": "Directed flight at 3 m/s with pitch following the climb.",
}
LOADER_SCENE = {"duration_s": 6, "instances": [
    {"id": "sun", "component": "sunlight.light@0.1.0", "preset": "sunlight.dawn-glow"},
    {"id": "air", "component": "wind.field@0.1.0", "preset": "wind.dandelion-gust"},
    {"id": "paper", "component": "paper.material@0.1.0", "preset": "paper.windward-cream"},
    {"id": "drift", "component": "meadow.motion@0.5.0", "preset": "meadow.petal",
     "controls": {"origin_m": [0, 2, 0], "release_s": 1}, "attach": {"wind": "air"}},
    {"id": "glider", "component": "glider.shape@0.1.0", "preset": "glider.windward",
     "attach": {"material": "paper", "motion": "drift"}},
    {"id": "camera", "component": "camera.rig@0.1.0", "attach": {"target": "glider"}}]}


def loader_component(digest):
    c = {"format": "aether.component/0.1", "id": SPEC["id"], "version": SPEC["version"], "kind": "motion",
         "summary": SPEC["summary"], "symbol": "meadow_flight",
         "sources": ["controls.metal", *COPIED, "entries.metal"],
         "dependencies": [{"id": "scene.interface", "version": "0.1.0"}, {"id": "wind.field", "version": "0.1.0"}],
         "engine_helpers": [], "provides": SPEC["provides"],
         "attach": {"wind": {"kind": "wind", "optional": True}},
         "controls": SPEC["controls"] + LOADER_EXTRA, "test_scene": LOADER_SCENE,
         "preview_cost": {"status": "pending", "reason": "No GPU timing during L0.5."},
         "provenance": {"origin": "native", "sources": [], "modifications": [], "notes": SPEC["provenance"]["origin"],
                        "history": [{"version": SPEC["version"], "change": "First loader registration for L0.5."}]},
         "license": {"status": SPEC["provenance"]["license"], "notices": []}}
    c["digest"] = digest(COMPONENT, c)
    return c


def loader_presets():
    return {"format": "aether.presets/0.1", "presets": [
        {"id": f"meadow.{name}", "component": SPEC["id"], "version": SPEC["version"],
         "summary": PRESET_SUMMARIES[name], "controls": values} for name, values in SPEC["presets"].items()]}


def export(digest):
    COMPONENT.mkdir(parents=True, exist_ok=True)
    (COMPONENT / "controls.metal").write_text(fragment().split("};\n}\n")[0] + "};\n}\n")
    for name in COPIED:
        (COMPONENT / name).write_text((ROOT / name).read_text())
    dump = lambda obj: json.dumps(obj, indent=1, ensure_ascii=False) + "\n"
    (ROOT / "presets.json").write_text(dump(loader_presets()))
    (COMPONENT / "component.json").write_text(dump(loader_component(digest)))


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["export"]:  # needs the starter's tools/aetherlib.py for the digest rule
        sys.path.insert(0, str(ROOT.parents[1] / "tools"))
        import aetherlib
        export(aetherlib.component_digest)
    else:
        print("#include <metal_stdlib>\nusing namespace metal;")
        print(*examples(), sep="\n")
