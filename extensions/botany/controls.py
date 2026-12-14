"""Local botany preset resolution for hosts and offline checks."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPEC = json.loads((HERE / "botany.json").read_text())


def resolve(section, name, *, interface=False, **overrides):
    group = SPEC[section]
    if name not in group["presets"]:
        raise ValueError(name)
    controls = dict(group["controls"])
    if interface:
        kind = "geometry" if section == "geometry" else "shading"
        extra = SPEC["interface_entries"][kind]["extra_control"]
        controls[extra["name"]] = extra
    values = {key: spec["default"] for key, spec in controls.items()}
    values.update(group["presets"][name])
    values.update(overrides)
    for key, value in values.items():
        if key not in controls:
            raise ValueError(key)
        spec = controls[key]
        if spec["type"] == "float3":
            if not isinstance(value, list) or len(value) != 3:
                raise ValueError(key)
        else:
            value = [value]
        types = (int,) if spec["type"] == "int" else (int, float)
        for x in value:
            if type(x) not in types or not spec["min"] <= x <= spec["max"]:
                raise ValueError(key)
    if section == "geometry" and values["width_m"] > .75 * values["length_m"]:
        raise ValueError("width_m")
    return values
