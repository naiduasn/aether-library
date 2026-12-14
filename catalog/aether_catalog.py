"""Offline, searchable catalog of an Aether Library package's components.

One machine-readable entry point, `query(catalog, request) -> dict`, serves both
Studio and its AI assistant. The CLI wraps the same function:

    python catalog/aether_catalog.py search rain
    python catalog/aether_catalog.py show rain-rings.effect
    python catalog/aether_catalog.py check rain-rings.effect --project fixtures/after-the-rain.json --attach surface=boat
    python catalog/aether_catalog.py apply rain-rings.effect --project fixtures/wait-for-me.json --attach surface=lake \\
        --preset rain-rings.passing-shower --set strength_m=0.006
    echo '{"op":"search","text":"rain"}' | python catalog/aether_catalog.py json

`--root` selects the package (default: this repository). Loading verifies every
manifest, preset, component digest and test scene with this repository's own
tools/aetherlib.py; `--digest` also pins the package digest. Code is never
imported from the selected package root, only data is read from it.

Check and apply add the component as a new instance of a real project, compose
the edited project with aetherlib and return the edit, its refreshed library
lock and the transitive dependencies, or the reasons it was rejected.

Stdlib only. Reads descriptions; never renders, previews, compiles or generates media.
"""
import argparse
import copy
import hashlib
import importlib.util
import json
import re
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
MISSING = "missing"


def _trusted_aetherlib():
    """Import aetherlib from this repository by exact path, never via sys.path or the package root."""
    path = REPO / "tools" / "aetherlib.py"
    spec = importlib.util.spec_from_file_location("aether_catalog_trusted_aetherlib", path)
    if spec is None or not path.is_file():
        raise ImportError(f"trusted library tooling not found at {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


lib = _trusted_aetherlib()


# ---- adapter seam -----------------------------------------------------------

def normalize(m, engine):
    """Map one verified aether.component/0.1 manifest to a catalog entry."""
    slots = m["attach"]
    prov = m["provenance"]
    return {
        "id": m["id"],
        "name": m["id"],
        "kind": m["kind"],
        "version": m["version"],
        "summary": m["summary"],
        "symbol": m["symbol"],
        "tags": [m["symbol"], *m["provides"]],
        "provides": m["provides"],
        "engine": engine,
        "attach": slots,
        "attaches_to": sorted({v for s in slots.values() for v in (s["kind"], s.get("capability")) if v}),
        "controls": {c["name"]: {k: v for k, v in c.items() if k != "name"} for c in m["controls"]},
        "dependencies": m["dependencies"],
        "digest": m["digest"],
        "credits": prov.get("sources", []),
        "provenance": prov,
        "license": m["license"],
        # ponytail: aether.component/0.1 declares no preview clip; add one when the format does
        "preview": {"status": MISSING, "reason": "no preview clip declared; not generated"},
        "preview_cost": m["preview_cost"],
    }


# ---- catalog ----------------------------------------------------------------

class Catalog(dict):
    """{component id: entry} plus the verified package it came from."""

    def __init__(self, pkg, digest):
        super().__init__()
        self.pkg, self.digest = pkg, digest


def load(root=REPO, expect_digest=None, extensions=()):
    """Verify the package at root with trusted aetherlib, then index its components.

    extensions: opt-in extension ids under root/extensions/ (data only), indexed alongside the starter."""
    root = Path(root)
    try:
        pkg = lib.check_package(root, extensions)
        digest = lib.package_digest(root)
    except (ValueError, KeyError, TypeError, OSError) as e:
        raise ValueError(f"{root}: package failed verification: {e}") from e
    if expect_digest and digest != expect_digest:
        raise ValueError(f"{root}: package digest {digest} is not the expected {expect_digest}")
    cat = Catalog(pkg, digest)
    engine = pkg.manifest["engine"]["compatible"]
    for cid, m in pkg.components.items():
        cat[cid] = normalize(m, engine)
        if cid in pkg.origin:  # opt-in extension entries say where they come from and their hit contract
            x = pkg.extensions[pkg.origin[cid]]
            cat[cid]["extension"] = f"{pkg.origin[cid]}@{x['manifest']['version']} {x['digest']}"
            cat[cid].update({k: m[k] for k in ("hit_attributes", "requires_hit") if k in m})
    return cat


def _words(text):
    return set(re.findall(r"[a-z0-9]+", text.lower()))


def search(catalog, text="", kind=None, attaches_to=None):
    """Rank entries by query words found in id, name, tags, summary and attach targets."""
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


def dependencies(catalog, component_id):
    """Transitive dependencies in load order, each with its verified version and digest."""
    order = lib.ordered_components(catalog.pkg, {component_id})
    return [{"id": d, "version": catalog[d]["version"], "digest": catalog[d]["digest"]}
            for d in order if d != component_id]


def _attempt(catalog, component_id, project, attach=None, controls=None, preset=None, instance=None):
    """Compose the project with the component added. Returns (reasons, instance, lock)."""
    if not isinstance(component_id, str) or any(x is not None and not isinstance(x, dict) for x in (attach, controls)):
        return ["expected a component id and object attachments and controls"], None, None
    e = catalog.get(component_id)
    if e is None:
        return [f"unknown component '{component_id}'"], None, None
    if not isinstance(project, dict) or not isinstance(project.get("engine"), dict) or "aether" not in project["engine"]:
        return ["project does not state its Aether engine version"], None, None
    inst = {"id": instance or e["symbol"], "component": f"{e['id']}@{e['version']}"}
    if preset:
        inst["preset"] = preset
    if controls:
        inst["controls"] = copy.deepcopy(controls)
    if attach:
        inst["attach"] = dict(attach)
    try:
        lib.compose(project, catalog.pkg)  # the project must already match this package's pin
        edited = copy.deepcopy(project)
        edited["instances"] = [*edited["instances"], inst]
        lock = lib.compose(edited, catalog.pkg, pinned=False)["lock"]
        if lock["digest"] != catalog.digest:
            raise lib.Invalid("package changed after catalog load")
    except (ValueError, KeyError, TypeError, AttributeError, OSError, OverflowError) as err:
        return [str(err) if isinstance(err, lib.Invalid) else f"malformed project: {type(err).__name__} {err}"], inst, None
    return [], inst, lock


def _verdict(catalog, component_id, project, attach, reasons, inst):
    e = catalog.get(component_id, {})
    return {"ok": not reasons, "component": component_id, "version": e.get("version"),
            "project": project.get("title") if isinstance(project, dict) else None,
            "instance": inst and inst["id"], "attach": attach or {}, "reasons": reasons}


def check(catalog, component_id, project, attach=None, controls=None, preset=None, instance=None):
    """Explain whether component_id can join project with these attachments. Returns ok + reasons."""
    reasons, inst, _ = _attempt(catalog, component_id, project, attach, controls, preset, instance)
    return _verdict(catalog, component_id, project, attach, reasons, inst)


def apply(catalog, component_id, project, attach=None, controls=None, preset=None, instance=None):
    """Return the project edit (as data) that adds the component, or the rejection."""
    reasons, inst, lock = _attempt(catalog, component_id, project, attach, controls, preset, instance)
    if reasons:
        return {"applied": False, **_verdict(catalog, component_id, project, attach, reasons, inst)}
    e = catalog[component_id]
    return {"applied": True,
            "component": {"id": e["id"], "version": e["version"], "digest": e["digest"]},
            "dependencies": dependencies(catalog, component_id),
            "edit": {"op": "add_instance", "instance": inst, "library": lock,
                     "base_sha256": hashlib.sha256(lib.canonical(project)).hexdigest()},
            "verified": f"composed by tools/aetherlib.py against package digest {catalog.digest}"}


def apply_edit(project, edit):
    """Return a copy of project with an apply() edit made: the instance appended, the lock replaced."""
    if edit.get("op") != "add_instance" or edit.get("base_sha256") != hashlib.sha256(lib.canonical(project)).hexdigest():
        raise ValueError("edit does not match the current project revision")
    edit = copy.deepcopy(edit)
    out = copy.deepcopy(project)
    out["instances"] = [*out["instances"], edit["instance"]]
    out["library"] = edit["library"]
    return out


def query(catalog, request):
    """Single machine-readable entry point for Studio and the AI assistant."""
    if not isinstance(request, dict) or not isinstance(request.get("op"), str):
        return {"error": "expected a request object with a string op"}
    if not isinstance(request.get("text", ""), str):
        return {"error": "text must be a string"}
    for key in ("id", "instance", "preset", "kind", "attaches_to"):
        if request.get(key) is not None and not isinstance(request[key], str):
            return {"error": f"{key} must be a string"}
    for key in ("attach", "controls"):
        if key in request and not isinstance(request[key], dict):
            return {"error": f"{key} must be an object"}
    op = request.get("op")
    if op == "search":
        return {"results": search(catalog, request.get("text", ""), request.get("kind"), request.get("attaches_to"))}
    if op == "package":
        return {"id": catalog.pkg.manifest["id"], "version": catalog.pkg.manifest["version"],
                "digest": catalog.digest, "components": sorted(catalog)}
    missing = [k for k in ("id", "project")[: {"show": 1, "check": 2, "apply": 2}.get(op, 0)] if k not in request]
    if missing:
        return {"error": f"'{op}' request needs {missing}"}
    if op == "show":
        e = catalog.get(request["id"])
        return {**e, "transitive_dependencies": dependencies(catalog, e["id"])} if e \
            else {"error": f"unknown component '{request['id']}'"}
    if op in ("check", "apply"):
        fn = check if op == "check" else apply
        return fn(catalog, request["id"], request["project"], request.get("attach"), request.get("controls"),
                  request.get("preset"), request.get("instance"))
    return {"error": f"unknown op '{op}'; expected search, show, check, apply or package"}


# ---- CLI --------------------------------------------------------------------

def _pairs(pairs, parse):
    out = {}
    for p in pairs or []:
        k, _, v = p.partition("=")
        out[k] = parse(v)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=str(REPO), help="package root holding aether-package.json")
    ap.add_argument("--digest", help="expected package digest (sha256:...)")
    ap.add_argument("--extension", action="append", default=[], help="also index an opt-in extension by id")
    ap.add_argument("op", choices=["search", "show", "check", "apply", "package", "json"])
    ap.add_argument("arg", nargs="?", default="", help="search text or component id")
    ap.add_argument("--kind")
    ap.add_argument("--attaches-to")
    ap.add_argument("--project", help="project JSON file to add the component to")
    ap.add_argument("--attach", action="append", help="slot=instance")
    ap.add_argument("--preset")
    ap.add_argument("--instance", help="new instance id (default: the component's symbol)")
    ap.add_argument("--set", action="append", help="control=value (JSON value)")
    a = ap.parse_args(argv)
    try:
        catalog = load(a.root, a.digest, a.extension)
    except ValueError as e:
        print(json.dumps({"error": str(e)}, indent=2))
        return 1
    try:
        return _dispatch(a, catalog, ap)
    except (OSError, ValueError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 1


def _dispatch(a, catalog, ap):
    if a.op == "json":
        req = json.load(sys.stdin)
    elif a.op == "search":
        req = {"op": "search", "text": a.arg, "kind": a.kind, "attaches_to": a.attaches_to}
    else:
        req = {"op": a.op, "id": a.arg, "controls": _pairs(a.set, json.loads), "attach": _pairs(a.attach, str),
               "preset": a.preset, "instance": a.instance}
        if a.op in ("check", "apply"):
            if not a.project:
                ap.error(f"{a.op} needs --project")
            req["project"] = json.loads(Path(a.project).read_text())
    out = query(catalog, req)
    print(json.dumps(out, indent=2))
    return 0 if not out.get("error") and out.get("ok", True) and out.get("applied", True) else 1


if __name__ == "__main__":
    sys.exit(main())
