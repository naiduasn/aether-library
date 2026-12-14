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


if __name__ == "__main__":
    print("#include <metal_stdlib>\nusing namespace metal;")
    print(*examples(), sep="\n")
