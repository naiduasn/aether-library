"""Offline validation, control resolution and CPU sampling for the wind.field extension.

    python extensions/wind/tools/wind.py check                 validate extension.json, presets, examples, digest
    python extensions/wind/tools/wind.py seal                  rewrite the digest after a reviewed change, then export
    python extensions/wind/tools/wind.py export                regenerate presets.json and components/wind.field/
    python extensions/wind/tools/wind.py example <file>        print gust arrivals and consumer response peaks
    python extensions/wind/tools/wind.py sample <preset> x y z t [lag_s]

Sampling compiles tools/probe.cpp, which includes the exact wind.metal, with clang++. No GPU, no rendering.
"""
import json
import math
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXT = HERE.parent
MANIFEST = EXT / "extension.json"
sys.path.insert(0, str(EXT.parent.parent / "tools"))
import aetherlib  # noqa: E402  reuse the starter's digest rules: manifest without digest + source bytes


class Invalid(ValueError):
    pass


def load(path=MANIFEST):
    return json.loads(Path(path).read_text())


def digest(m, folder=EXT):
    return aetherlib.component_digest(Path(folder), m)


def _number(v, where):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise Invalid(f"{where}: expected a finite number, got {v!r}")
    return float(v)


def check_value(spec, v, where):
    t = spec["type"]
    if t == "float3":
        if not isinstance(v, list) or len(v) != 3:
            raise Invalid(f"{where}: expected 3 numbers")
        vals = [_number(x, where) for x in v]
    else:
        vals = [_number(v, where)]
        if t == "int" and vals[0] != int(vals[0]):
            raise Invalid(f"{where}: expected an integer, got {v!r}")
    for x in vals:
        if not spec["min"] <= x <= spec["max"]:
            raise Invalid(f"{where}: {x} outside [{spec['min']}, {spec['max']}] {spec['unit']}")
    return v


def _cue(v, cues, where):
    if isinstance(v, dict):
        if set(v) != {"cue"} or v["cue"] not in cues:
            raise Invalid(f"{where}: unknown cue {v!r}")
        return cues[v["cue"]]
    return v


def resolve(m, preset=None, controls=None, gusts=None, cues=None):
    """Defaults, then the preset, then overrides. Gust overrides merge onto preset gusts by index."""
    cues = cues or {}
    specs = {c["name"]: c for c in m["controls"]}
    gspecs = {f["name"]: f for f in m["gusts"]["fields"]}
    out = {n: s["default"] for n, s in specs.items()}
    glist = []
    layers = []
    if preset is not None:
        if preset not in m["presets"]:
            raise Invalid(f"unknown preset {preset!r}")
        p = m["presets"][preset]
        layers.append((f"preset {preset}", p.get("controls", {}), p.get("gusts", [])))
    layers.append(("controls", controls or {}, gusts or []))
    for where, ctrl, gl in layers:
        for k, v in ctrl.items():
            if k not in specs:
                raise Invalid(f"{where}: unknown control {k!r}")
            out[k] = check_value(specs[k], v, f"{where}.{k}")
        if not isinstance(gl, list) or len(gl) > m["gusts"]["max"]:
            raise Invalid(f"{where}: gusts must be a list of at most {m['gusts']['max']}")
        for i, g in enumerate(gl):
            if i == len(glist):
                glist.append({n: s["default"] for n, s in gspecs.items()})
            for k, v in g.items():
                if k not in gspecs:
                    raise Invalid(f"{where}.gusts[{i}]: unknown field {k!r}")
                if gspecs[k].get("cue"):
                    v = _cue(v, cues, f"{where}.gusts[{i}].{k}")
                glist[i][k] = check_value(gspecs[k], v, f"{where}.gusts[{i}].{k}")
    return out, glist


def pack(m, controls, gusts):
    """Flatten in struct order: controls, then max gusts x fields (unused slots have peak 0)."""
    vals = []
    for c in m["controls"]:
        v = controls[c["name"]]
        vals += v if c["type"] == "float3" else [v]
    blank = {f["name"]: f["default"] for f in m["gusts"]["fields"]}
    for i in range(m["gusts"]["max"]):
        g = gusts[i] if i < len(gusts) else blank
        vals += [g[f["name"]] for f in m["gusts"]["fields"]]
    return [float(v) for v in vals]


@lru_cache(maxsize=1)
def probe_binary():
    out = Path(tempfile.mkdtemp(prefix="wind-probe-")) / "probe"
    subprocess.run(["clang++", "-std=c++17", "-O1", "-Wall", "-Wextra", "-Werror", str(HERE / "probe.cpp"), "-o", str(out)],
                   check=True)
    return out


def probe(packed, queries):
    """Run query tuples ("v", x, y, z, t) etc. through the CPU build of wind.metal. Returns rows of floats."""
    lines = [" ".join(repr(v) for v in packed)]
    for q in queries:
        for v in q[1:]:
            _number(v, f"query {q!r}")
        lines.append(" ".join(str(v) for v in q))
    r = subprocess.run([str(probe_binary())], input="\n".join(lines) + "\n", capture_output=True, text=True)
    if r.returncode:
        raise Invalid(f"probe failed ({r.returncode}): {r.stderr.strip()}")
    return [[float(x) for x in row.split()] for row in r.stdout.splitlines()]


def run_example(m, ex):
    """Gust arrival and lagged along-wind response peak for every consumer and active gust."""
    w = ex["wind"]
    controls, gusts = resolve(m, w.get("preset"), w.get("controls"), w.get("gusts"), w.get("cues"))
    packed = pack(m, controls, gusts)
    h = math.radians(controls["heading_deg"])
    d = (math.cos(h), 0.0, math.sin(h))
    step = ex["step_s"]
    report = {}
    for c in ex["consumers"]:
        p, lag = c["position_m"], c["lag_s"]
        arrivals = [r[0] for r in probe(packed, [("a", i, *p) for i in range(len(gusts))])]
        rows = []
        for i, g in enumerate(gusts):
            if g["peak_mps"] <= 0:
                continue
            start = arrivals[i]
            end = start + g["rise_s"] + 4 * g["decay_s"] + 5 * lag
            later = [a for a in arrivals if a > start]
            end = min([end] + later)
            ts = [start + k * step for k in range(int((end - start) / step) + 1)]
            vs = probe(packed, [("l", *p, t, lag) for t in ts])
            along = [sum(a * b for a, b in zip(v, d)) for v in vs]
            k = max(range(len(ts)), key=along.__getitem__)
            rows.append({"gust": i, "arrival_s": start, "peak_s": ts[k], "peak_mps": along[k]})
        report[c["id"]] = rows
    return report


def check(m=None, folder=EXT):
    m = m or load(Path(folder) / "extension.json")
    for key in ("format", "id", "version", "summary", "sources", "controls", "gusts", "presets", "examples",
                "provenance", "license", "digest"):
        if key not in m:
            raise Invalid(f"missing {key}")
    for c in m["controls"] + m["gusts"]["fields"]:
        for key in ("name", "type", "default", "min", "max", "unit", "description"):
            if key not in c:
                raise Invalid(f"{c.get('name')}: missing {key}")
        check_value(c, c["default"], f"default {c['name']}")
    for name, p in m["presets"].items():
        resolve(m, name)
        if not p.get("summary"):
            raise Invalid(f"preset {name}: missing summary")
    for e in m["examples"]:
        ex = json.loads((Path(folder) / e).read_text())
        resolve(m, ex["wind"].get("preset"), ex["wind"].get("controls"), ex["wind"].get("gusts"), ex["wind"].get("cues"))
    if m["digest"] != digest(m, folder):
        raise Invalid("digest does not match the manifest and sources; run seal after review")
    return m


# Shared loader (aether.extension/0.1) view ---------------------------------------------------------
# extension.json and wind.metal stay the source of truth. `wind.py export` derives the loader files:
# presets.json and components/wind.field/ (component.json, field.metal = wind.metal without its
# metal_stdlib guard, which the loader forbids). tests/test_loader.py fails if they drift.

COMPONENT = EXT / "components" / "wind.field"
STDLIB_GUARD = "#ifdef __METAL_VERSION__\n#include <metal_stdlib>\nusing namespace metal;\n#endif\n"
LOADER_SCENE = {"duration_s": 4, "instances": [
    {"id": "sun", "component": "sunlight.light@0.1.0", "preset": "sunlight.dawn-glow"},
    {"id": "camera", "component": "camera.rig@0.1.0"},
    {"id": "wind", "component": "wind.field@0.1.0", "preset": "wind.answering-ripple"}]}


def field_source():
    src = (EXT / "wind.metal").read_text()
    if STDLIB_GUARD not in src:
        raise Invalid("wind.metal lost its metal_stdlib guard; update STDLIB_GUARD")
    return src.replace(STDLIB_GUARD, "#ifdef __METAL_VERSION__\n#define WIND_CONSTANT thread const\n#endif\n")


def loader_controls(m):
    """Controls in wind.py pack order: the struct WindFieldControls is byte-identical to WindControls."""
    out = [dict(c, type="float", description=c["description"] + " Integer; packed as float like wind.py pack.")
           if c["name"] == "seed" else dict(c) for c in m["controls"]]
    for i in range(m["gusts"]["max"]):
        out += [{k: v for k, v in dict(f, name=f"gust{i}_{f['name']}", description=f"Gust slot {i}. {f['description']}").items()
                 if k != "cue"} for f in m["gusts"]["fields"]]
    return out


def loader_values(controls=None, gusts=()):
    """wind.py controls and gust list as loader control values (gust<i>_<field>)."""
    out = dict(controls or {})
    for i, g in enumerate(gusts):
        out.update({f"gust{i}_{k}": v for k, v in g.items()})
    return out


def loader_presets(m):
    return {"format": "aether.presets/0.1", "presets": [
        {"id": f"wind.{name}", "component": "wind.field", "version": m["version"], "summary": p["summary"],
         "controls": loader_values(p.get("controls"), p.get("gusts", []))} for name, p in m["presets"].items()]}


def loader_component(m):
    c = {"format": "aether.component/0.1", "id": "wind.field", "version": m["version"], "kind": "wind",
         "summary": m["summary"], "symbol": "wind_field", "sources": ["field.metal", "entries.metal"],
         "dependencies": [], "engine_helpers": [], "provides": m["provides"], "attach": {},
         "controls": loader_controls(m), "test_scene": LOADER_SCENE, "preview_cost": m["preview_cost"],
         "provenance": dict(m["provenance"], modifications=[]), "license": m["license"]}
    c["digest"] = aetherlib.component_digest(COMPONENT, c)
    return c


def export(m):
    COMPONENT.mkdir(parents=True, exist_ok=True)
    (COMPONENT / "field.metal").write_text(field_source())
    dump = lambda obj: json.dumps(obj, indent=1, ensure_ascii=False) + "\n"
    (EXT / "presets.json").write_text(dump(loader_presets(m)))
    (COMPONENT / "component.json").write_text(dump(loader_component(m)))


def main(argv):
    cmd = argv[0] if argv else "check"
    m = load()
    if cmd == "check":
        check(m)
        print(f"ok {m['id']}@{m['version']} {m['digest']}")
    elif cmd == "seal":
        m["digest"] = digest(m)
        MANIFEST.write_text(json.dumps(m, indent=1, ensure_ascii=False) + "\n")
        export(m)
        print(m["digest"])
    elif cmd == "export":
        export(m)
    elif cmd == "example":
        print(json.dumps(run_example(m, json.loads(Path(argv[1]).read_text())), indent=1))
    elif cmd == "sample":
        controls, gusts = resolve(m, argv[1])
        nums = [float(x) for x in argv[2:]]
        q = ("l", *nums) if len(nums) == 5 else ("v", *nums)
        print(*probe(pack(m, controls, gusts), [q])[0])
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Invalid as e:
        print(f"invalid: {e}", file=sys.stderr)
        sys.exit(1)
