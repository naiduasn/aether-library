"""Offline, searchable catalog of Aether Library component descriptions.

One machine-readable entry point, `query(catalog, request) -> dict`, serves both
Studio and its AI assistant. The CLI wraps the same function:

    python catalog/aether_catalog.py --root catalog/fixtures/components search rain
    python catalog/aether_catalog.py --root DIR show rain-rings
    python catalog/aether_catalog.py --root DIR check rain-rings --target catalog/fixtures/targets/lake.json
    python catalog/aether_catalog.py --root DIR apply rain-rings --target T.json --set strength=0.4
    echo '{"op":"search","text":"rain"}' | python catalog/aether_catalog.py --root DIR json

Stdlib only. Reads descriptions; never renders, previews or generates media.

INTEGRATION GATE (L0.1): the component format is owned by L0.1 and is not
published yet. `normalize()` is the only code that knows raw field names; the
fixtures under catalog/fixtures are synthetic stand-ins. When L0.1 lands,
rewrite `normalize()` against its description and point the tests at the real
starter package. No other function should need to change.
"""
import argparse
import json
import re
import sys
from pathlib import Path

MISSING = "missing"


# ---- adapter seam -----------------------------------------------------------

def normalize(raw, source):
    """Map one raw package description to a catalog entry. The only place that
    knows the description's field names (see INTEGRATION GATE above)."""
    for key in ("id", "kind", "version", "attaches_to"):
        if key not in raw:
            raise ValueError(f"{source}: missing required field '{key}'")
    base = Path(source).parent
    preview = raw.get("preview")
    if not preview:
        preview_state = {"status": MISSING, "reason": "no preview clip declared"}
    elif (base / preview).is_file():
        preview_state = {"status": "available", "path": preview}
    else:
        preview_state = {"status": MISSING, "reason": f"declared clip '{preview}' not found; not generated"}
    cost = raw.get("preview_cost")
    cost_state = ({"status": "measured", **cost} if cost
                  else {"status": MISSING, "reason": "no measured preview cost recorded"})
    return {
        "id": raw["id"],
        "name": raw.get("name", raw["id"]),
        "kind": raw["kind"],
        "version": raw["version"],
        "summary": raw.get("summary", ""),
        "tags": raw.get("tags", []),
        "engine": raw.get("engine", {}),
        "attaches_to": raw["attaches_to"],
        "controls": raw.get("controls", {}),
        "dependencies": raw.get("dependencies", []),
        "digest": raw.get("digest") or MISSING,
        "credits": raw.get("credits") or [],
        "license": raw.get("license") or MISSING,
        "preview": preview_state,
        "preview_cost": cost_state,
        "source": Path(source).name,
    }


# ---- catalog ----------------------------------------------------------------

def load(root):
    """Load every *.json description under root into {id: entry}."""
    catalog = {}
    for path in sorted(Path(root).rglob("*.json")):
        entry = normalize(json.loads(path.read_text()), path)
        if entry["id"] in catalog:
            raise ValueError(f"duplicate component id '{entry['id']}' in {path}")
        catalog[entry["id"]] = entry
    return catalog


def _words(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def search(catalog, text="", kind=None, attaches_to=None):
    """Rank entries by query words found in id, name, summary, tags and subjects."""
    want = _words(text)
    hits = []
    for e in catalog.values():
        if kind and e["kind"] != kind:
            continue
        if attaches_to and attaches_to not in e["attaches_to"]:
            continue
        strong = _words(" ".join([e["id"], e["name"], *e["tags"]]))
        weak = _words(" ".join([e["summary"], e["kind"], *e["attaches_to"]]))
        score = 2 * len(want & strong) + len(want & weak - strong)
        if want and not score:
            continue
        hits.append((score, e["id"]))
    # ponytail: word-overlap ranking; add stemming/fuzzy match when the catalog outgrows exact words
    return [{"id": i, "name": catalog[i]["name"], "kind": catalog[i]["kind"],
             "version": catalog[i]["version"], "attaches_to": catalog[i]["attaches_to"],
             "summary": catalog[i]["summary"], "score": s}
            for s, i in sorted(hits, key=lambda h: (-h[0], h[1]))]


def _ver(v):
    try:
        return tuple(int(p) for p in str(v).split("."))
    except ValueError:
        return None


def check(catalog, component_id, target, controls=None):
    """Explain whether component_id can attach to target. Returns ok + reasons."""
    e = catalog.get(component_id)
    if e is None:
        return {"ok": False, "component": component_id, "target": target.get("id"),
                "reasons": [f"unknown component '{component_id}'"]}
    reasons = []
    provides = target.get("provides", [])
    if not set(e["attaches_to"]) & set(provides):
        reasons.append(f"'{e['id']}' attaches to {e['attaches_to']} but target "
                       f"'{target.get('id')}' provides {provides}")
    eng, lo, hi = target.get("engine"), e["engine"].get("min"), e["engine"].get("below")
    if eng is None:
        reasons.append("target does not state its engine version")
    elif None in (_ver(eng), lo and _ver(lo), hi and _ver(hi)):
        reasons.append(f"unreadable engine version: target {eng!r}, supported >={lo} <{hi}")
    elif (lo and _ver(eng) < _ver(lo)) or (hi and _ver(eng) >= _ver(hi)):
        reasons.append(f"engine {eng} outside supported range >={lo} <{hi}")
    for dep in e["dependencies"]:
        d = catalog.get(dep["id"])
        if d is None:
            reasons.append(f"dependency '{dep['id']}' not in catalog")
        elif d["version"] != dep["version"]:
            reasons.append(f"dependency '{dep['id']}' needs {dep['version']}, catalog has {d['version']}")
    for name, value in (controls or {}).items():
        spec = e["controls"].get(name)
        if spec is None:
            reasons.append(f"unknown control '{name}'")
        elif "min" in spec or "max" in spec:
            lo_c, hi_c = spec.get("min", float("-inf")), spec.get("max", float("inf"))
            if not isinstance(value, (int, float)) or isinstance(value, bool):
                reasons.append(f"control '{name}' expects a number, got {value!r}")
            elif not lo_c <= value <= hi_c:
                reasons.append(f"control '{name}'={value} outside {lo_c}..{hi_c} {spec.get('unit', '')}".rstrip())
    return {"ok": not reasons, "component": e["id"], "version": e["version"],
            "target": target.get("id"), "reasons": reasons}


def apply(catalog, component_id, target, controls=None):
    """Return the project edit (as data) that attaches component to target, or the rejection."""
    verdict = check(catalog, component_id, target, controls)
    if not verdict["ok"]:
        return {"applied": False, **verdict}
    e = catalog[component_id]
    values = {k: s.get("default") for k, s in e["controls"].items()}
    values.update(controls or {})
    return {"applied": True, "edit": {
        "op": "attach",
        "target": target["id"],
        "component": {"id": e["id"], "version": e["version"], "digest": e["digest"]},
        "dependencies": e["dependencies"],
        "controls": values,
    }}


def query(catalog, request):
    """Single machine-readable entry point for Studio and the AI assistant."""
    op = request.get("op")
    if op == "search":
        return {"results": search(catalog, request.get("text", ""), request.get("kind"), request.get("attaches_to"))}
    missing = [k for k in ("id", "target")[: {"show": 1, "check": 2, "apply": 2}.get(op, 0)] if k not in request]
    if missing:
        return {"error": f"'{op}' request needs {missing}"}
    if op == "show":
        e = catalog.get(request["id"])
        return e if e else {"error": f"unknown component '{request['id']}'"}
    if op in ("check", "apply"):
        fn = check if op == "check" else apply
        return fn(catalog, request["id"], request["target"], request.get("controls"))
    return {"error": f"unknown op '{op}'; expected search, show, check or apply"}


# ---- CLI --------------------------------------------------------------------

def _controls(pairs):
    out = {}
    for p in pairs or []:
        k, _, v = p.partition("=")
        out[k] = json.loads(v)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", required=True, help="directory of component descriptions")
    ap.add_argument("op", choices=["search", "show", "check", "apply", "json"])
    ap.add_argument("arg", nargs="?", default="", help="search text or component id")
    ap.add_argument("--kind")
    ap.add_argument("--attaches-to")
    ap.add_argument("--target", help="JSON file describing the target subject")
    ap.add_argument("--set", action="append", help="control=value (JSON value)")
    a = ap.parse_args(argv)
    catalog = load(a.root)
    if a.op == "json":
        req = json.load(sys.stdin)
    elif a.op == "search":
        req = {"op": "search", "text": a.arg, "kind": a.kind, "attaches_to": a.attaches_to}
    else:
        req = {"op": a.op, "id": a.arg, "controls": _controls(a.set)}
        if a.op in ("check", "apply"):
            if not a.target:
                ap.error(f"{a.op} needs --target")
            req["target"] = json.loads(Path(a.target).read_text())
    out = query(catalog, req)
    print(json.dumps(out, indent=2))
    return 0 if not out.get("error") and out.get("ok", True) and out.get("applied", True) else 1


if __name__ == "__main__":
    sys.exit(main())
