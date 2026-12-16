"""Offline validation, digests and reference composition for Aether Library packages.

Standard library only. Nothing here renders, compiles shaders or synthesizes audio.

    python tools/aetherlib.py check                  validate the package and fixtures
    python tools/aetherlib.py digest                 print the package digest
    python tools/aetherlib.py seal                   rewrite component digests after an edit
    python tools/aetherlib.py lock PROJECT.json [WORLD.json]     pin a project to the current package
    python tools/aetherlib.py compose PROJECT.json [WORLD.json]  print the resolved scene, sound plan and lock as JSON

A connected project needs a Director world v1 (WORLD.json, or examples/worlds/<name>.json beside an example).
    python tools/aetherlib.py seal EXTENSION_ID      rewrite one extension's component digests

Extensions are opt-in, data-only overlays under extensions/<dir>/ (see extensions/interface/README.md).
A project names them in "extensions"; the starter package and its digest never change.
"""

from hashlib import sha256
import json
import math
from pathlib import Path
import re
import struct
import sys

ROOT = Path(__file__).resolve().parent.parent
PACKAGE_FILE = "aether-package.json"
PRESETS_FILE = "presets.json"
EXTENSION_FILE = "aether-extension.json"
# Names defined by Aether's engine/base.metal at the tested commit. Components may call only these
# outside their own source and scene.interface.
BASE_HELPERS = ("PI", "TAU", "sq", "sat", "ss", "rot", "hash", "hash2", "noise", "fb", "ridge")
TYPES = {"float", "int", "float3", "enum", "ints"}
SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
NAME = re.compile(r"^[a-z][a-z0-9_]*$")
PART = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$")
DEFINITION = re.compile(r"^(?!struct\b|constant\b|return\b)[A-Za-z_][\w<>]*\s+([A-Za-z_]\w*)\s*\(", re.M)


class Invalid(ValueError):
    pass


def digest_bytes(data):
    return "sha256:" + sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def load_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def version_tuple(v):
    m = SEMVER.match(v or "")
    if not m:
        raise Invalid(f"not a semantic version: {v!r}")
    return tuple(map(int, m.groups()))


def in_range(version, spec):
    """spec is a space-separated list of comparisons such as '>=1.0.0 <2.0.0'."""
    v = version_tuple(version)
    for term in spec.split():
        op, bound = re.match(r"(>=|<=|>|<|=)?(.*)", term).groups()
        b = version_tuple(bound)
        ok = {">=": v >= b, "<=": v <= b, ">": v > b, "<": v < b}.get(op, v == b)
        if not ok:
            return False
    return True


def source_path(folder, name):
    path = folder / name
    if not re.fullmatch(r"[A-Za-z0-9_-]+[.]metal", name) or path.is_symlink() or not path.is_file():
        raise Invalid(f"expected a local Metal source in {folder}: {name!r}")
    return path


def component_digest(folder, manifest):
    """Digest of a manifest without its digest field, plus every source file's bytes."""
    body = {k: v for k, v in manifest.items() if k != "digest"}
    sources = {name: digest_bytes(source_path(folder, name).read_bytes()) for name in manifest.get("sources", [])}
    return digest_bytes(canonical({"manifest": body, "sources": sources}))


def package_files(root=ROOT):
    """Files that make up the package. studies/, fixtures/, tests/ and tools/ are never included."""
    pkg = load_json(root / PACKAGE_FILE)
    files = [root / PACKAGE_FILE, root / PRESETS_FILE]
    for cid in pkg["components"]:
        files += sorted(p for p in (root / "components" / cid).rglob("*") if p.is_file() and not p.name.startswith("."))
    return files


def package_digest(root=ROOT):
    lines = sorted(f"{p.relative_to(root).as_posix()} {digest_bytes(p.read_bytes())}\n" for p in package_files(root))
    return digest_bytes("".join(lines).encode())


def reject_extension_links(folder):
    if folder.is_symlink() or any(p.is_symlink() for p in folder.rglob("*")):
        raise Invalid(f"symlink in extension {folder.name}")


def extension_digest(folder):
    """Digest of an extension: its manifest, presets and listed component folders, like package_digest."""
    folder = Path(folder)
    reject_extension_links(folder)
    ext = load_json(folder / EXTENSION_FILE)
    files = [folder / EXTENSION_FILE, folder / PRESETS_FILE]
    for cid in ext["components"]:
        files += sorted(p for p in (folder / "components" / cid).rglob("*") if p.is_file() and not p.name.startswith("."))
    lines = sorted(f"{p.relative_to(folder).as_posix()} {digest_bytes(p.read_bytes())}\n" for p in files)
    return digest_bytes("".join(lines).encode())


def extension_dirs(root=ROOT):
    """{extension id: folder} for every extensions/<dir>/aether-extension.json, one level deep only."""
    found = {}
    if (Path(root) / "extensions").is_symlink():
        raise Invalid("symlink in extensions directory")
    for path in sorted(Path(root).glob(f"extensions/*/{EXTENSION_FILE}")):
        if path.is_symlink() or path.parent.is_symlink():
            raise Invalid(f"symlink in extension {path.parent.name}")
        eid = load_json(path).get("id")
        if eid in found:
            raise Invalid(f"duplicate extension id {eid}")
        found[eid] = path.parent
    return found


def _load_components(folder, cids, components, folders, where):
    for cid in cids:
        if not re.fullmatch(r"[a-z][a-z0-9-]*\.[a-z][a-z0-9-]*", cid):
            raise Invalid(f"component {cid!r} must be a folder under components/; studies/ belongs to L0.2")
        sub = folder / "components" / cid
        if cid in components:
            raise Invalid(f"duplicate component {cid} in {where}")
        if sub.is_symlink() or (sub / "component.json").is_symlink():
            raise Invalid(f"symlink in component {cid}")
        components[cid] = load_json(sub / "component.json")
        folders[cid] = sub


class Package:
    """The starter package, plus any opt-in extensions named by id (found under extensions/) or by folder.

    An extension only adds components, presets and kinds. It never replaces or edits anything, and the
    loader only ever reads JSON and Metal from it.
    """

    def __init__(self, root=ROOT, extensions=()):
        self.root = Path(root)
        self.manifest = load_json(self.root / PACKAGE_FILE)
        self.components, self.folders, self.origin = {}, {}, {}
        _load_components(self.root, self.manifest["components"], self.components, self.folders, "package")
        presets = load_json(self.root / PRESETS_FILE)["presets"]
        self.presets = {p["id"]: p for p in presets}
        if len(self.presets) != len(presets):
            raise Invalid("duplicate preset id")
        self.kinds = dict(self.manifest["kinds"])
        self.extensions = {}  # id -> {"manifest", "folder", "digest"} in load order
        for ext in extensions:
            self.add_extension(ext)

    def add_extension(self, ext, _chain=()):
        """Load one extension by id or folder, after the extensions it requires."""
        if isinstance(ext, Path):
            folder = ext
        else:
            ext_id, _, version = str(ext).partition("@")
            if ext_id in self.extensions:
                if version and self.extensions[ext_id]["manifest"]["version"] != version:
                    raise Invalid(f"extension {ext_id} is loaded at another version than {version}")
                return
            folder = extension_dirs(self.root).get(ext_id)
            if folder is None:
                raise Invalid(f"unknown extension {ext_id!r}; expected extensions/<dir>/{EXTENSION_FILE}")
        reject_extension_links(folder)
        x = load_json(folder / EXTENSION_FILE)
        eid = x.get("id", "")
        where = f"extension {eid}"
        if x.get("format") != "aether.extension/0.1" or not re.fullmatch(r"[a-z][a-z0-9-]*\.[a-z][a-z0-9-]*", eid):
            raise Invalid(f"{folder}: format must be aether.extension/0.1 with a dotted lowercase id")
        version_tuple(x["version"])
        if not isinstance(ext, Path) and ext.partition("@")[2] not in ("", x["version"]):
            raise Invalid(f"{where} is {x['version']}, not {ext.partition('@')[2]}")
        if eid in self.extensions:
            return
        if eid in _chain:
            raise Invalid(f"extension cycle at {eid}")
        base = x.get("requires", {}).get("package")
        if not isinstance(base, dict) or not isinstance(x.get("components"), list) or not isinstance(x.get("kinds", {}), dict):
            raise Invalid(f"{where}: needs requires.package, a components list and a kinds object")
        if (base["id"], base["version"]) != (self.manifest["id"], self.manifest["version"]):
            raise Invalid(f"{where} requires {base['id']}@{base['version']}, not {self.manifest['id']}@{self.manifest['version']}")
        if base.get("digest") != package_digest(self.root):
            raise Invalid(f"{where} was written against package digest {base.get('digest')}")
        for dep in x["requires"].get("extensions", []):
            self.add_extension(f"{dep['id']}@{dep['version']}", _chain + (eid,))
        for kind in x.get("kinds", {}):
            if kind in self.kinds:
                raise Invalid(f"{where} redefines kind {kind}; extensions add kinds, never replace them")
        _load_components(folder, x["components"], self.components, self.folders, where)
        for cid in x["components"]:
            self.origin[cid] = eid
        self.kinds.update(x.get("kinds", {}))
        for p in load_json(folder / PRESETS_FILE)["presets"]:
            if p["id"] in self.presets:
                raise Invalid(f"{where}: duplicate preset id {p['id']}")
            if self.origin.get(p["component"]) != eid:
                raise Invalid(f"{where}: preset {p['id']} must target one of this extension's own components")
            self.presets[p["id"]] = p
        self.extensions[eid] = {"manifest": x, "folder": folder, "digest": extension_digest(folder)}

    def source(self, cid):
        m = self.components[cid]
        return "".join(source_path(self.folders[cid], s).read_text(encoding="utf-8") for s in m["sources"])

    def find(self, ref):
        cid, _, version = ref.partition("@")
        m = self.components.get(cid)
        if m is None:
            raise Invalid(f"unknown component {cid!r}")
        if version != m["version"]:
            raise Invalid(f"{cid} is {m['version']} in this package, not {version or 'unversioned'}")
        return m


# Validation ---------------------------------------------------------------------------------------

def check_value(ctrl, value, where):
    t, name = ctrl["type"], f"{where}.{ctrl['name']}"
    lo, hi = ctrl.get("min"), ctrl.get("max")

    def number(x, integer=False):
        if isinstance(x, bool) or not isinstance(x, (int, float)) or (integer and not isinstance(x, int)):
            raise Invalid(f"{name} must be {'an integer' if integer else 'a number'}, not {x!r}")
        if x != x or (lo is not None and x < lo) or (hi is not None and x > hi):
            raise Invalid(f"{name} = {x} is outside [{lo}, {hi}] {ctrl['unit']}")

    if t == "float":
        number(value)
    elif t == "int":
        number(value, True)
    elif t == "float3":
        if not isinstance(value, list) or len(value) != 3:
            raise Invalid(f"{name} must be three numbers")
        for x in value:
            number(x)
    elif t == "ints":
        if not isinstance(value, list) or not value:
            raise Invalid(f"{name} must be a non-empty list of integers")
        for x in value:
            number(x, True)
    elif t == "enum":
        if value not in ctrl["values"]:
            raise Invalid(f"{name} must be one of {ctrl['values']}, not {value!r}")


def check_component(pkg, cid):
    m = pkg.components[cid]
    folder = pkg.folders[cid]
    where = f"component {cid}"
    if m.get("format") != "aether.component/0.1" or m.get("id") != cid:
        raise Invalid(f"{where}: format must be aether.component/0.1 and id must match its folder")
    version_tuple(m["version"])
    kind = pkg.kinds.get(m["kind"])
    if kind is None:
        raise Invalid(f"{where}: unknown kind {m['kind']!r}")
    if not NAME.match(m["symbol"]):
        raise Invalid(f"{where}: symbol must be snake_case")
    for key in ("summary", "provides", "controls", "test_scene", "preview_cost", "provenance", "license", "digest"):
        if key not in m:
            raise Invalid(f"{where}: missing {key}")
    names = [c["name"] for c in m["controls"]]
    if len(set(names)) != len(names):
        raise Invalid(f"{where}: duplicate control names")
    for ctrl in m["controls"]:
        if ctrl["type"] not in TYPES or not NAME.match(ctrl["name"]) or not ctrl.get("unit") or not ctrl.get("description"):
            raise Invalid(f"{where}: control {ctrl['name']} needs a known type, snake_case name, unit and description")
        if m["kind"] != "sound" and ctrl["type"] in ("enum", "ints"):
            raise Invalid(f"{where}: visual controls must be scalar or float3")
        if ctrl["type"] in ("float", "int", "float3", "ints") and ("min" not in ctrl or "max" not in ctrl):
            raise Invalid(f"{where}: numeric control {ctrl['name']} needs min and max")
        check_value(ctrl, ctrl["default"], where)
    for slot in kind.get("required_attach", []):
        if slot not in m["attach"] or m["attach"][slot].get("optional"):
            raise Invalid(f"{where}: kind {m['kind']} requires attach slot {slot}")
    for req in kind.get("required_controls", []):
        if req not in names:
            raise Invalid(f"{where}: kind {m['kind']} requires control {req}")
    for dep in m["dependencies"]:
        other = pkg.components.get(dep["id"])
        if other is None or other["version"] != dep["version"]:
            raise Invalid(f"{where}: dependency {dep['id']}@{dep['version']} is not in this package")
    for slot, spec in m["attach"].items():
        if spec["kind"] not in pkg.kinds:
            raise Invalid(f"{where}: attach slot {slot} names unknown kind {spec['kind']}")
    for dep in m["dependencies"]:
        if cid not in pkg.origin and dep["id"] in pkg.origin:
            raise Invalid(f"{where}: a starter component cannot depend on extension component {dep['id']}")
    # Hit contract: geometry lists the hit attributes it fills, shading lists the ones it reads.
    vocab = kind.get("hit_attributes") or pkg.kinds.get(kind.get("hit_from", ""), {}).get("hit_attributes")
    for field in ("hit_attributes", "requires_hit"):
        if field in kind or (field == "requires_hit" and "hit_from" in kind):
            got = m.get(field)
            if not isinstance(got, list) or not set(got) <= set(vocab or ()) or len(set(got)) != len(got):
                raise Invalid(f"{where}: {field} must list distinct names from {vocab}")
    # Named parts: a subject names every part id its PaperSample or SurfaceHit can report.
    if kind.get("parts") and not m.get("parts"):
        raise Invalid(f"{where}: kind {m['kind']} must name its parts")
    if "parts" in m:
        if "hit_attributes" in kind and "part" not in m["hit_attributes"]:
            raise Invalid(f"{where}: named parts need part in hit_attributes")
        taken, names = set(), set()
        for part in m["parts"]:
            first, last = part["ids"] if "ids" in part else (part.get("id"), part.get("id"))
            if not all(isinstance(i, int) and not isinstance(i, bool) and 0 <= i <= 63 for i in (first, last)) or first > last:
                raise Invalid(f"{where}: part {part.get('name')} needs an id or an ids range within 0-63")
            span = set(range(first, last + 1))
            if span & taken or not PART.match(part.get("name", "")) or part["name"] in names:
                raise Invalid(f"{where}: part {part.get('name')} needs a unique dotted snake_case name and unused ids")
            tags = part.get("tags", [])
            if not isinstance(tags, list) or not all(isinstance(t, str) and t.strip() for t in tags):
                raise Invalid(f"{where}: part {part['name']} tags must be non-empty strings")
            taken |= span
            names.add(part["name"])
        if "hit_attributes" not in kind and m["kind"] != "shape" and not re.search(rf"\bint\s+{m['symbol']}_part\s*\(", pkg.source(cid)):
            raise Invalid(f"{where}: a {m['kind']} that names parts needs int {m['symbol']}_part()")
    if m["kind"] == "sound":
        if m["sources"] or m.get("binding", {}).get("engine") != "resonance":
            raise Invalid(f"{where}: sound components are data-only Resonance bindings")
    else:
        src = re.sub(r"//[^\n]*", "", pkg.source(cid))
        if re.search(r"^\s*#\s*(include|import)", src, re.M):
            raise Invalid(f"{where}: sources may not include or import other files")
        for entry in kind["entries"]:
            if not re.search(rf"\b{m['symbol']}_{entry}\s*\(", src):
                raise Invalid(f"{where}: missing entry {m['symbol']}_{entry}()")
        own = set()
        for match in DEFINITION.finditer(src):
            rest = src[match.end():]
            brace, semi = rest.find("{"), rest.find(";")
            if brace >= 0 and (semi < 0 or brace < semi):
                own.add(match[1])
                if not match[1].startswith(m["symbol"] + "_"):
                    raise Invalid(f"{where}: function {match[1]} must start with {m['symbol']}_")
        declared = set(m["engine_helpers"])
        if not declared <= set(BASE_HELPERS):
            raise Invalid(f"{where}: engine_helpers {sorted(declared - set(BASE_HELPERS))} are not in base.metal")
        used = {h for h in BASE_HELPERS if re.search(rf"\b{h}\b(?!\w)" + (r"\s*\(" if h not in ("PI", "TAU") else ""), src)}
        if used - own - declared:
            raise Invalid(f"{where}: uses base helpers {sorted(used - own - declared)} without declaring them")
    prov = m["provenance"]
    if prov.get("origin") not in ("native", "extracted") or not prov.get("history"):
        raise Invalid(f"{where}: provenance needs an origin of native or extracted and a history")
    if prov["origin"] == "extracted":
        if not prov["sources"] or not prov["modifications"]:
            raise Invalid(f"{where}: extracted components list their sources and modifications")
        for s in prov["sources"]:
            if not all(s.get(k) for k in ("repository", "commit", "path", "sha256", "symbols", "lines")):
                raise Invalid(f"{where}: each provenance source needs repository, commit, path, sha256, symbols and lines")
            if s["repository"] != pkg.manifest["engine"]["repository"]:
                if cid not in pkg.origin:
                    raise Invalid(f"{where}: L0.1 adopts no outside code; {s['repository']} is not Aether")
                if not m["license"].get("notices") or not s.get("license"):
                    raise Invalid(f"{where}: outside source {s['repository']} needs a license and shipped notices")
    if m["digest"] != component_digest(folder, m):
        raise Invalid(f"{where}: digest does not match its manifest and sources; run seal after review")


def check_preset(pkg, preset):
    where = f"preset {preset['id']}"
    m = pkg.find(f"{preset['component']}@{preset['version']}")
    controls = {c["name"]: c for c in m["controls"]}
    for name, value in preset["controls"].items():
        if name not in controls:
            raise Invalid(f"{where}: {m['id']}@{m['version']} has no control {name}")
        check_value(controls[name], value, where)


def check_package(root=ROOT, extensions=()):
    pkg = Package(root, extensions)
    p = pkg.manifest
    if p.get("format") != "aether.package/0.1":
        raise Invalid("package format must be aether.package/0.1")
    version_tuple(p["version"])
    for cid in pkg.components:
        check_component(pkg, cid)
    ordered_components(pkg, pkg.components)
    for preset in pkg.presets.values():
        check_preset(pkg, preset)
    for cid, m in pkg.components.items():
        scene = dict(m["test_scene"], title=f"{cid} test scene")
        if cid in pkg.origin:
            scene.setdefault("extensions", [f"{e}@{x['manifest']['version']}" for e, x in pkg.extensions.items()])
        compose(scene, pkg, pinned=False)
    return pkg


# Composition --------------------------------------------------------------------------------------

def check_emitter(component_id, v, where):
    """Cross-control rules the per-control ranges cannot express."""
    if component_id != "firefly.emitter":
        return
    if v["release_s"] <= v["lock_s"]:
        raise Invalid(f"{where}: release_s must follow lock_s")
    if v["lock_ramp_s"] < 2 * v["period_s"]:
        raise Invalid(f"{where}: lock_ramp_s must be at least 2 period_s, or a catching-up phase could run backward")
    if v["flash_s"] > 0.8 * v["period_s"]:
        raise Invalid(f"{where}: flash_s must be at most 0.8 period_s")
    if v["light_count"] > v["count"]:
        raise Invalid(f"{where}: light_count cannot exceed count")


def resolve(project, pkg, world=None):
    """Return active instances with merged controls: defaults, then preset, then project values with cues resolved.

    With a Director world, cues come from world.cues and {"contact": id} from world.contacts. {"choice": name,
    "values": {...}} picks by the project's top-level choices. A sound bound to an absent contact is left out (compose() lists it under "omitted")."""
    return _resolve(project, pkg, world)[0]


def _choose(value, choices, where):
    if set(value) != {"choice", "values"} or not isinstance(value["values"], dict):
        raise Invalid(f"{where}: a choice needs exactly choice and values")
    picked = choices.get(value["choice"])
    if picked not in value["values"]:
        raise Invalid(f"{where}: choice {value['choice']} is {picked!r}, which has no value here")
    return value["values"][picked]


def _resolve(project, pkg, world=None):
    cues = project.get("cues", {})
    if world is not None:
        missing = sorted(set(cues) - set(world["cues"]))
        if missing:
            raise Invalid(f"{project.get('title')}: the world has no time for cues {missing}")
        cues = dict(cues, **world["cues"])
    choices = project.get("choices", {})  # Director pre-resolves these; kept so examples compose standalone
    omitted = []
    declared = project_extensions(project)
    for eid, version in declared.items():
        loaded = pkg.extensions.get(eid)
        if loaded is None or loaded["manifest"]["version"] != version:
            raise Invalid(f"{project.get('title')}: load extension {eid}@{version} to compose this project")
    out = {}
    for inst in project["instances"]:
        iid = inst["id"]
        if not NAME.match(iid) or iid in out:
            raise Invalid(f"instance id {iid!r} must be unique snake_case")
        m = pkg.find(inst["component"])
        if m["id"] in pkg.origin and pkg.origin[m["id"]] not in declared:
            raise Invalid(f"{iid}: {m['id']} comes from extension {pkg.origin[m['id']]}, which the project does not name")
        controls = {c["name"]: c for c in m["controls"]}
        values = {c["name"]: c["default"] for c in m["controls"]}
        events, winds, absent = {}, {}, None
        if "preset" in inst:
            preset = pkg.presets.get(inst["preset"])
            if preset is None:
                raise Invalid(f"{iid}: unknown preset {inst['preset']}")
            if (preset["component"], preset["version"]) != (m["id"], m["version"]):
                raise Invalid(f"{iid}: preset {preset['id']} is for {preset['component']}@{preset['version']}")
            values.update(preset["controls"])
        for name, value in inst.get("controls", {}).items():
            if name not in controls:
                raise Invalid(f"{iid}: {m['id']} has no control {name}")
            if isinstance(value, dict) and "choice" in value:
                value = _choose(value, choices, f"{iid}.{name}")
            if isinstance(value, dict) and "contact" in value:
                if world is None or m["kind"] != "sound" or controls[name]["unit"] != "s" or set(value) - {"contact", "offset_s"}:
                    raise Invalid(f"{iid}.{name}: a contact binding needs a Director world and a seconds control of a sound")
                contact = world["contacts"].get(value["contact"])
                if contact is None:
                    absent = f"contact {value['contact']} is not in this take"
                    continue
                events[name] = value["contact"]
                value = contact["time_s"] + value.get("offset_s", 0)
            elif isinstance(value, dict) and "wind" in value:
                if set(value) != {"wind"} or controls[name]["type"] != "float3":
                    raise Invalid(f"{iid}.{name}: a wind binding needs a float3 control and only a wind instance")
                winds[name] = value["wind"]
                value = [0.0, 0.0, 0.0]
            elif isinstance(value, dict):
                if controls[name]["unit"] != "s" or set(value) - {"cue", "offset_s"} or value.get("cue") not in cues:
                    raise Invalid(f"{iid}.{name}: a cue reference needs a seconds control and a cue from the project")
                at, offset = cues[value["cue"]], value.get("offset_s", 0)
                if any(type(x) not in (int, float) for x in (at, offset)):
                    raise Invalid(f"{iid}.{name}: cue and offset must be numeric seconds")
                value = at + offset
            values[name] = value
        if absent:
            omitted.append({"instance": iid, "component": m["id"], "reason": absent})
            continue
        for name, value in values.items():
            check_value(controls[name], value, iid)
        for start, end in (("ramp_start_s", "ramp_end_s"), ("fade_start_s", "fade_end_s"),
                           ("climb_start_s", "climb_end_s"), ("sag_start_s", "sag_end_s"),
                           ("climb_start_s", "sag_end_s")):
            if start in values and end in values and values[start] >= values[end]:
                raise Invalid(f"{iid}: {end} must follow {start}")
        if "fade_start_s" in values and values["start_s"] > values["fade_start_s"]:
            raise Invalid(f"{iid}: rain cannot fade before it starts")
        if m["id"] == "meadow.motion" and values["slot"] >= 0:
            if values["gather_s"] < values["release_s"]:
                raise Invalid(f"{iid}: gather precedes release")
            if values["spread_m"] < values["spacing_m"]:
                raise Invalid(f"{iid}: formation must contract or hold")
            if values["spacing_m"] <= 4 * values["radius_m"] + 2 * values["sway_m"]:
                raise Invalid(f"{iid}: formation envelopes overlap")
        check_emitter(m["id"], values, iid)
        out[iid] = {"id": iid, "component": m, "controls": values, "attach": dict(inst.get("attach", {}))}
        if events:
            out[iid]["events"] = events
        if winds:
            out[iid]["winds"] = winds
    formations = {}
    for iid, inst in out.items():
        m = inst["component"]
        v = inst["controls"]
        if m["id"] == "meadow.motion" and v["slot"] >= 0:
            key = (tuple(v["origin_m"]), v["seed"], v["release_s"])
            subjects, slots = formations.setdefault(key, (set(), set()))
            if v["subject"] in subjects or v["slot"] in slots:
                raise Invalid(f"{iid}: duplicate subject or slot in formation")
            subjects.add(v["subject"])
            slots.add(v["slot"])
        for slot in set(inst["attach"]) - set(m["attach"]):
            raise Invalid(f"{iid}: {m['id']} has no attach slot {slot}")
        for slot, spec in m["attach"].items():
            target = inst["attach"].get(slot)
            if target is None:
                if not spec.get("optional"):
                    raise Invalid(f"{iid}: {m['id']} must attach {slot} to a {spec['kind']}")
                continue
            other = out.get(target)
            if other is None:
                raise Invalid(f"{iid}: attach {slot} names unknown instance {target}")
            om = other["component"]
            if om["kind"] != spec["kind"] and spec["kind"] not in pkg.kinds[om["kind"]].get("satisfies", []):
                raise Invalid(f"{iid}: {slot} needs a {spec['kind']}, but {target} is a {om['kind']}")
            if spec.get("capability") and spec["capability"] not in om["provides"]:
                raise Invalid(f"{iid}: {slot} needs {spec['capability']}, which {om['id']} does not provide")
            missing = [a for a in om.get("requires_hit", []) if a not in m.get("hit_attributes", [])]
            if missing:
                raise Invalid(f"{iid}: {om['id']} reads hit attributes {missing}, which {m['id']} does not fill")
        for name, target in inst.get("winds", {}).items():
            if out.get(target, {}).get("component", {}).get("kind") != "wind":
                raise Invalid(f"{iid}.{name}: wind binding names {target!r}, which is not a wind instance")
    return out, omitted


def metal_literal(ctrl, v):
    num = lambda x: repr(float(x)) if ctrl["type"] != "int" else str(int(x))
    return f"float3({', '.join(num(x) for x in v)})" if ctrl["type"] == "float3" else num(v)


def struct_name(m):
    return "".join(w.capitalize() for w in m["symbol"].split("_")) + "Controls"


def control_struct(m):
    """The <Symbol>Controls struct, fields in manifest control order."""
    fields = "".join(f"    {'float' if c['type'] != 'int' and c['type'] != 'float3' else c['type']} {c['name']};\n"
                     for c in m["controls"])
    return f"struct {struct_name(m)} {{\n{fields}}};\n"


def ordered_components(pkg, used):
    order, seen, visiting = [], set(), set()

    def visit(cid):
        if cid in visiting:
            raise Invalid(f"dependency cycle at {cid}")
        if cid not in seen:
            visiting.add(cid)
            for dep in pkg.components[cid]["dependencies"]:
                visit(dep["id"])
            visiting.remove(cid)
            seen.add(cid)
            order.append(cid)
    for cid in sorted(used):
        visit(cid)
    return order


def compose_metal(pkg, insts, world=None, cpu=None, part_hooks=False):
    """Reference Metal scene for Aether's loader: component sources, control constants, hooks and shade().

    world and cpu (a _Cpu over the same instances) are given only for connected projects."""
    visual = {i: x for i, x in insts.items() if x["component"]["kind"] != "sound"}
    if not visual:
        return None
    by_kind = {}
    for iid, x in visual.items():
        by_kind.setdefault(x["component"]["kind"], []).append(iid)
    for kind, spec in pkg.kinds.items():
        n = len(by_kind.get(kind, []))
        if n < spec.get("min", 0) or n > spec.get("max", n):
            raise Invalid(f"a scene needs {spec.get('min', 0)} to {spec.get('max', 'any')} {kind} instances, not {n}")
    used = {x["component"]["id"] for x in visual.values()}
    tracks = (world or {}).get("tracks", {})
    if tracks:
        used.add("track.interface")
    wind_hooks = {}  # component symbol -> (macro, bound control name)
    parts = []
    for cid in ordered_components(pkg, used):
        m = pkg.components[cid]
        parts.append(f"// {cid}@{m['version']} {m['digest']}\n")
        if m["controls"]:
            parts.append(control_struct(m))
        bound = [i for i, x in visual.items() if x["component"]["id"] == cid and x.get("winds")]
        if bound:
            hook = re.search(r"#\s*ifdef\s+(\w+_LOCAL_WIND)\b", pkg.source(cid))
            names = {n for i in bound for n in visual[i]["winds"]}
            if not hook or len(names) != 1:
                raise Invalid(f"{bound[0]}: {cid} offers no local wind hook for one control, so it cannot follow a wind")
            wind_hooks[m["symbol"]] = (hook[1], names.pop(), cid)
            parts.append(f"float3 scene_wind_{m['symbol']}(constant {struct_name(m)}& c, float t);\n"
                         f"#define {hook[1]}(c, t) scene_wind_{m['symbol']}(c, t)\n")
            parts.append(pkg.source(cid))
            parts.append(f"#undef {hook[1]}\n")
            continue
        parts.append(pkg.source(cid))
    parts.append("\n// Instances\n")
    for iid, x in visual.items():
        m = x["component"]
        if m["controls"]:
            vals = ", ".join(metal_literal(c, x["controls"][c["name"]]) for c in m["controls"])
            parts.append(f"constant {struct_name(m)} i_{iid} = {{{vals}}};\n")

    def sym(iid):
        return visual[iid]["component"]["symbol"]

    surface = by_kind.get("surface", [None])[0]
    fill = next((i for i in by_kind.get("illumination", []) if visual[i]["component"]["id"] == "skyfill.illumination"), None)
    if fill and (not surface or visual[surface]["component"]["id"] != "lake.surface"):
        raise Invalid("skyfill illumination requires lake.surface")
    effects = [i for i in by_kind.get("effect", []) if visual[i]["attach"].get("surface") == surface]
    if any(visual[i]["component"]["id"] == "contact-rings.effect" for i in effects):
        rings = [f"float4({c['position_m'][0]!r}, {c['position_m'][2]!r}, {float(c['time_s'])!r}, 1.)"
                 for c in (cpu.contacts() if cpu else []) if c["target"]["instance"] == surface]
        parts.append(f"constant float4 scene_contacts[{max(1, len(rings))}] = {{{', '.join(rings) or 'float4(0, 0, -1.e6, 0)'}}};\n"
                     f"int scene_contact_count() {{ return {len(rings)}; }}\n"
                     "float4 scene_contact(int i) { return scene_contacts[i]; }\n")
    disturb = " + ".join(f"{sym(i)}_disturbance(i_{i}, p, t)" for i in effects) or "0."
    height = f"{sym(surface)}_height(i_{surface}, p, t) + surface_disturbance(p, t)" if surface else "0."
    parts.append(f"float surface_disturbance(float2 p, float t) {{ return {disturb}; }}\n")
    parts.append(f"float surface_height(float2 p, float t) {{ return {height}; }}\n")
    emitters = by_kind.get("emitter", [])  # from an extension; absent in starter-only scenes
    if emitters or fill:
        parts.append(compose_emitters(visual, emitters, fill, part_hooks))

    def pose_call(motion, time, tracked=True):
        if tracked and motion in tracks:
            return f"track_{motion}({time})"
        wind = visual[motion]["attach"].get("wind")
        if wind:
            return f"{sym(motion)}_in_wind(i_{motion}, {time}, i_{wind})"
        return f"{sym(motion)}_motion(i_{motion}, {time})"

    if tracks:
        parts.append(compose_tracks(cpu, tracks, pose_call))
    for symbol, (macro, name, cid) in wind_hooks.items():
        m = pkg.components[cid]
        cases = []
        for i, x in visual.items():
            if x["component"]["id"] == cid and x.get("winds"):
                cases.append(f"    if (&c == &i_{i}) {{\n        Pose p = {pose_call(x['attach']['motion'], 't')};\n"
                             f"        return scene_local(wind_velocity(wind_field_view(i_{x['winds'][name]}), p.pos, t), p);\n    }}\n")
        parts.append(f"// {macro}: plants bound to a wind sample it at their root, in their own frame, at shutter t\n"
                     f"float3 scene_wind_{symbol}(constant {struct_name(m)}& c, float t) {{\n" + "".join(cases) +
                     f"    return c.{name};\n}}\n")

    shapes = by_kind.get("shape", [])
    geometry = by_kind.get("geometry", [])  # from an extension; absent in starter-only scenes
    (light,), (camera,) = by_kind["light"], by_kind["camera"]
    body = [f"    SceneLight L = {sym(light)}_light(i_{light}, t);"]
    if fill:
        body.append(f"    L = skyfill_light(i_{fill}, L, t);")
    for s in shapes + geometry:
        mot = visual[s]["attach"]["motion"]
        body.append(f"    Pose pose_{s} = {pose_call(mot, 't')};")
    casters = [f"float4(pose_{s}.pos, i_{s}.scale_m)" for s in shapes]
    casters += [f"float4(pose_{g}.pos, {sym(g)}_bound(i_{g}))" for g in geometry]
    if fill:
        # An offset, pulsating ellipsoid casts from its own world centre.
        for j, g in enumerate(geometry, len(shapes)):
            if visual[g]["component"]["id"] == "ellipsoid.geometry":
                casters[j] = (f"float4(pose_{g}.pos + hit_world_dir(i_{g}.offset_m, pose_{g}), "
                              f"skyfill_radius(ellipsoid_radii(i_{g}, t)))")
    if surface:  # only the surface reads casters; a scene without one would leave them unused
        body.append(f"    float4 casters[{max(1, len(casters))}] = {{{', '.join(casters) or 'float4(0, -1.e6, 0, 0)'}}};")
    target = visual[camera]["attach"].get("target")
    if target:
        mot = visual[target]["attach"]["motion"]
        body.append(f"    Pose anchor = {pose_call(mot, f'i_{camera}.anchor_time_s')};")
        body.append(f"    CameraRay ray = {sym(camera)}_ray(i_{camera}, uv, t, pose_{target}, anchor);")
    else:
        body.append("    Pose origin = scene_pose(float3(0, 0, 0), float3(0, 0, 1), 0.);")
        body.append(f"    CameraRay ray = {sym(camera)}_ray(i_{camera}, uv, t, origin, origin);")
    if surface or shapes or geometry or by_kind.get("atmosphere") or by_kind.get("emitter"):
        body.append("    float depth = 1.e5;")
    if emitters or fill:
        focal = f"i_{camera}.focal" if any(c["name"] == "focal" for c in visual[camera]["component"]["controls"]) else "1."
        width = repr(float(world["width"])) if world else "960."
    if fill:
        subjects = shapes + geometry
        poses = ", ".join(f"pose_{s}" for s in subjects) or "Pose{}"
        body.append(f"    Pose poses[{max(1, len(subjects))}] = {{{poses}}};")
        parts.append(lighting_subjects(visual, subjects, fill, emitters))
        body.append(f"    float3 col = skyfill_lake(i_{surface}, i_{fill}, ray.o, ray.d, t, L, casters, "
                    f"{len(casters)}, poses, 1. / ({focal} * {width}), depth);")
        body.append("    col = skyfill_subjects(ray.o, ray.d, t, L, poses, depth, col);")
    elif surface:
        body.append(f"    float3 col = {sym(surface)}_shade(i_{surface}, ray.o, ray.d, t, L, casters, {len(casters)}, depth);")
    else:
        body.append("    float3 col = scene_sky(L, ray.d);")
    for s in shapes if not fill else ():
        mat = visual[s]["attach"]["material"]
        body.append(f"""    {{
        Pose p = pose_{s};
        float sc = i_{s}.scale_m;
        float3 ld = scene_local(ray.d, p);
        PaperSample s = {sym(s)}_shape(i_{s}, scene_local(ray.o - p.pos, p) / sc, ld, t);
        if (s.t * sc < depth) {{
            depth = s.t * sc;
            col = {sym(mat)}_shade(i_{mat}, s, ld, scene_local(L.sun, p), L.day, t);
        }}
    }}""")
    for g in geometry if not fill else ():
        mat = visual[g]["attach"]["material"]
        body.append(f"""    {{
        Pose p = pose_{g};
        SurfaceHit h = {sym(g)}_hit(i_{g}, scene_local(ray.o - p.pos, p), scene_local(ray.d, p), t);
        if (h.t < depth) {{
            depth = h.t;
            col = {sym(mat)}_shade(i_{mat}, hit_to_world(h, p), ray.d, L, t);{emitter_light(visual, mat) if emitters else ""}
        }}
    }}""")
    for a in by_kind.get("atmosphere", []):
        body.append(f"    col = {sym(a)}_apply(i_{a}, col, ray.o, ray.d, depth, t, L);")
    if emitters:
        # A connected project gets the render width from the Director world. Legacy projects keep the 960 px
        # preview assumption, so at other widths an unresolved fly spans a few pixels rather than shimmering.
        body.append(f"    col += scene_emitter_glow(ray.o, ray.d, t, 1. / ({focal} * {width}), depth);")
    body.append("    return col;")
    parts.append("\nstruct SceneData {\n    uint unused;\n};\n")
    parts.append("float3 shade(float2 uv, float t, constant SceneData& data) {\n" + "\n".join(body) + "\n}\n")
    return "".join(parts)


# Connected projects: Director world v1, track actions and their CPU reference -----------------------

DIRECTOR_CURVES = 1
ACTIONS = {"settle", "ride", "turn", "skip", "release", "sink"}
STEP_S = 1.e-3  # central-difference step for velocities at action boundaries, CPU and Metal alike
# Metal's float constants from engine/base.metal, so the CPU reference uses the same numbers.
M_PI, M_TAU = 3.14159265, 6.28318531


def _v(*a):
    return [float(x) for x in a]


def _add(a, b):
    return [x + y for x, y in zip(a, b)]


def _sub(a, b):
    return [x - y for x, y in zip(a, b)]


def _mul(a, k):
    return [x * k for x in a]


def _dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def _cross(a, b):
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def _norm(a):
    n = math.sqrt(_dot(a, a))
    if n < 1.e-12:
        raise Invalid("degenerate direction in a track frame")
    return _mul(a, 1. / n)


def _mix(a, b, w):
    return [x + (y - x) * w for x, y in zip(a, b)]


def _ss(a, b, x):
    t = min(1., max(0., (x - a) / (b - a)))
    return t * t * (3. - 2. * t)


def _pose(pos, right, up, fwd):
    return {"pos": list(pos), "right": list(right), "up": list(up), "fwd": list(fwd)}


def _frame(pos, fwd, up):
    f = _norm(fwd)
    r = _norm(_cross(up, f))
    return _pose(pos, r, _cross(f, r), f)


def _at(p, local):
    pos = p["pos"]
    for axis, k in zip(("right", "up", "fwd"), local):
        pos = _add(pos, _mul(p[axis], k))
    return dict(p, pos=pos)


def _blend(a, b, w, pos):
    return _frame(pos, _mix(a["fwd"], b["fwd"], w), _mix(a["up"], b["up"], w))


def _hermite(p0, v0, p1, v1, u, D, velocity=False):
    u2, u3 = u * u, u * u * u
    if velocity:
        k = (6 * u2 - 6 * u, (3 * u2 - 4 * u + 1) * D, 6 * u - 6 * u2, (3 * u2 - 2 * u) * D)
    else:
        k = (2 * u3 - 3 * u2 + 1, (u3 - 2 * u2 + u) * D, 3 * u2 - 2 * u3, (u3 - u2) * D)
    out = [k[0] * a + k[1] * b + k[2] * c + k[3] * d for a, b, c, d in zip(p0, v0, p1, v1)]
    return _mul(out, 1. / D) if velocity else out


def _u(s, e, t):
    return min(1., max(0., (t - s) / (e - s)))


def _smooth(u):
    return u * u * (3. - 2. * u)


def _scene_pose(pos, fwd, roll):
    f = _norm(fwd)
    r = _norm(_cross([0., 1., 0.], f))
    up = _cross(f, r)
    r = _add(_mul(r, math.cos(roll)), _mul(up, math.sin(roll)))
    return _pose(pos, r, _cross(f, r), f)


def _check_curve(a, where):
    """Check data consumed by both the CPU reference and Metal float literals."""
    c = a["curve"]
    vectors = ("p0", "p1", "v0", "v1")
    if not isinstance(c, dict) or set(c) != {*vectors, "lift_m"}:
        raise Invalid(f"{where}: curve needs exactly p0, p1, v0, v1 and lift_m")
    if a["kind"] == "ride" or a.get("end_s") is None:
        raise Invalid(f"{where}: curve needs a bounded non-ride action")

    def scalar(x):
        if type(x) not in (int, float) or not abs(x) <= 3.4028234663852886e38:
            raise Invalid(f"{where}: curve values and times must be finite Metal floats")
        return struct.unpack("f", struct.pack("f", x))[0]

    for key in vectors:
        v = c[key]
        if not isinstance(v, list) or len(v) != 3:
            raise Invalid(f"{where}: curve.{key} needs three numbers")
        for x in v:
            scalar(x)
    scalar(c["lift_m"])
    # A positive double interval can collapse to zero (or overflow) in the shader.
    duration = scalar(a["end_s"]) - scalar(a.get("start_s"))
    if scalar(duration) < 2.0 ** -126:
        raise Invalid(f"{where}: curve needs a positive normal float duration")


def _curve_blend(entry, target, u, pos):
    # Opposed frames can cancel at the midpoint. Never normalize a zero axis.
    w = _smooth(u)
    fwd = _mix(entry["fwd"], target["fwd"], w)
    up = _mix(entry["up"], target["up"], w)
    right = _cross(up, fwd)
    if _dot(right, right) < 1.e-12:
        return dict(entry, pos=pos)
    return _frame(pos, fwd, up)


def _curve_pose(c, kind, entry, target, s, end, t):
    u, D = _u(s, end, t), end - s
    args = c["p0"], c["v0"], c["p1"], c["v1"], u, D
    pos = _hermite(*args)
    pos[1] += 16 * c["lift_m"] * u * u * (1 - u) ** 2
    if kind == "settle":
        return target if t >= end else _curve_blend(entry, target, u, pos)
    if kind != "turn":
        return dict(entry, pos=pos)
    if t >= end:
        v = c["v1"]
        pos = _add(c["p1"], _mul(v, t - end))
    else:
        v = _hermite(*args, velocity=True)
        v[1] += 32 * c["lift_m"] * u * (1 - u) * (1 - 2 * u) / D
    if _dot(v, v) < 1.e-12 or v[0] ** 2 + v[2] ** 2 < 1.e-12 * _dot(v, v):
        return dict(entry, pos=pos)
    heading = _frame(pos, v, [0., 1., 0.])
    return heading if t >= end else _curve_blend(entry, heading, u, pos)


def check_world(project, world):
    """Shape checks for a Director world v1. Timing and dependency order are the engine's; this rejects data
    the composer could not use."""
    if not isinstance(world, dict) or world.get("version") != 1:
        raise Invalid("world must be a Director world with version 1")
    width = world.get("width")
    if isinstance(width, bool) or not isinstance(width, int) or width <= 0:
        raise Invalid("world.width must be a positive integer of pixels")
    for key in ("cues", "tracks", "contacts"):
        if not isinstance(world.get(key), dict):
            raise Invalid(f"world.{key} must be an object")
    ids = [i["id"] for i in project["instances"]]
    if sorted(world.get("order", [])) != sorted(ids):
        raise Invalid("world.order must list every instance of the project once")
    for name, at in world["cues"].items():
        if isinstance(at, bool) or not isinstance(at, (int, float)) or not math.isfinite(at):
            raise Invalid(f"world cue {name} must be finite seconds")
    for eid, c in world["contacts"].items():
        if not isinstance(c, dict) or set(c) != {"time_s", "subject", "target"} or isinstance(c["time_s"], bool) \
                or not isinstance(c["time_s"], (int, float)) or not math.isfinite(c["time_s"]):
            raise Invalid(f"world contact {eid} needs finite time_s, subject and target")


class _Cpu:
    """CPU reference for the primitives connected films use: lake.surface height with contact rings,
    bob.motion, rest.motion, anchors and every track action. Mirrors track.metal and the composed tracks
    in double precision; the Metal agrees to float precision (tests/run.zsh)."""

    def __init__(self, pkg, insts, world):
        self.insts, self.world = insts, world
        self.tracks = world.get("tracks", {})
        self.anchors = {}
        for e in pkg.extensions.values():
            self.anchors.update(e["manifest"].get("anchors", {}))
        surfaces = [i for i, x in insts.items() if x["component"]["kind"] == "surface"]
        self.surface = surfaces[0] if surfaces else None
        self.effects = [i for i, x in insts.items() if x["component"]["kind"] == "effect"
                        and x["attach"].get("surface") == self.surface]
        self._entries, self._contacts, self._busy = {}, {}, set()
        self._checked = set()

    def _c(self, iid):
        return self.insts[iid]["controls"]

    def _kind(self, iid):
        if iid not in self.insts:
            raise Invalid(f"world names unknown or inactive instance {iid!r}")
        return self.insts[iid]["component"]["kind"]

    # Surface ---------------------------------------------------------------------------------------
    def height(self, x, z, t):
        """surface_height(p, t): the lake's traced waves plus attached contact rings, as composed."""
        if self.surface is None:
            return 0.
        if self.insts[self.surface]["component"]["id"] != "lake.surface":
            raise Invalid(f"no CPU reference for {self.insts[self.surface]['component']['id']}")
        c = self._c(self.surface)
        px, pz = x, z
        dx, dz = math.cos(c["direction_rad"]), math.sin(c["direction_rad"])
        k, a, y = M_TAU / c["wavelength_m"], c["wave_height_m"], 0.
        for i in range(int(c["trace_octaves"])):
            arg = k * (dx * px + dz * pz) + t * (c["phase_rate"] + c["phase_rate_step"] * i)
            sn = math.sin(arg)
            y += a * (sn + c["crest"] * sn * sn)
            px, pz = px + dx * a * math.cos(arg) * c["drift"], pz + dz * a * math.cos(arg) * c["drift"]
            dx, dz = .32 * dx - .947 * dz, .947 * dx + .32 * dz
            a *= .51
            k *= 1.86
        return c["level_m"] + y + sum(self._rings(e, x, z, t) for e in self.effects)

    def _rings(self, effect, x, z, t):
        if self.insts[effect]["component"]["id"] != "contact-rings.effect":
            raise Invalid(f"no CPU reference for {self.insts[effect]['component']['id']}")
        c, h = self._c(effect), 0.
        for k in self.contacts(before=t):
            if k["target"]["instance"] != self.surface:
                continue
            age = t - k["time_s"]
            if age <= 0 or age > c["life_s"]:
                continue
            r = math.hypot(x - k["position_m"][0], z - k["position_m"][2]) - c["speed_mps"] * age
            env = math.exp(-age / (.35 * c["life_s"])) * _ss(c["life_s"], .6 * c["life_s"], age)
            h += c["strength_m"] * env * math.exp(-(r / (1.5 * c["wavelength_m"])) ** 2) * math.sin(M_TAU * r / c["wavelength_m"])
        return h

    def surface_pose(self, x, y, z, t):
        e = .05
        n = _norm([-(self.height(x + e, z, t) - self.height(x - e, z, t)) / (2 * e), 1.,
                   -(self.height(x, z + e, t) - self.height(x, z - e, t)) / (2 * e)])
        return _frame([x, self.height(x, z, t) + y, z], [0., 0., 1.], n)

    # Motions and anchors ---------------------------------------------------------------------------
    def motion_of(self, iid):
        kind = self._kind(iid)
        if kind == "motion":
            return iid
        if kind in ("shape", "geometry"):
            return self.insts[iid]["attach"]["motion"]
        raise Invalid(f"{iid} is a {kind}; a track target or subject needs a subject or a motion")

    def base(self, motion, t):
        cid, c = self.insts[motion]["component"]["id"], self._c(motion)
        if cid == "rest.motion":
            h = c["heading_rad"]
            return _scene_pose(_v(*c["position_m"]), [math.sin(h), 0., math.cos(h)], c["roll_rad"])
        if cid == "bob.motion":
            a = _add(c["anchor"], _mul(c["drift_mps"], t))
            e = c["probe_m"]
            h = self.height(a[0], a[2], t)
            hx = self.height(a[0] + e, a[2], t) - self.height(a[0] - e, a[2], t)
            hz = self.height(a[0], a[2] + e, t) - self.height(a[0], a[2] - e, t)
            up = _norm([-hx * c["tilt"] / (2 * e), 1., -hz * c["tilt"] / (2 * e)])
            yaw = c["heading_rad"] + c["yaw_wander_rad"] * math.sin(M_TAU * c["yaw_hz"] * t)
            right = _norm(_cross(up, [math.sin(yaw), 0., math.cos(yaw)]))
            return _pose([a[0], a[1] + c["heave"] * h, a[2]], right, up, _cross(right, up))
        raise Invalid(f"no CPU reference for {cid}")

    def pose(self, motion, t):
        return self.track(motion, t) if motion in self.tracks else self.base(motion, t)

    def local(self, target):
        """Anchor point plus offset in the target subject's frame, in metres."""
        iid, anchor = target["instance"], target.get("anchor", "origin")
        offset = _v(*target.get("offset", [0, 0, 0]))
        if len(offset) != 3 or not all(map(math.isfinite, offset)):
            raise Invalid(f"anchor offset on {iid} must be three finite metres")
        if anchor == "origin":
            return offset
        m = self.insts[iid]["component"]
        spec = self.anchors.get(m["id"], {}).get(anchor)
        if spec is None or "local" not in spec:
            raise Invalid(f"{m['id']} has no anchor {anchor!r} that moves with it")
        scale = self._c(iid)[spec["scale"]] if "scale" in spec else 1.
        return _add(_mul(spec["local"], scale), offset)

    def anchor(self, target, t):
        if not isinstance(target, dict) or set(target) - {"instance", "anchor", "offset"} or "instance" not in target:
            raise Invalid(f"a target is {{instance, anchor, offset}}, not {target!r}")
        iid, anchor = target["instance"], target.get("anchor", "origin")
        kind = self._kind(iid)
        if kind == "surface":
            if anchor != "surface" or iid != self.surface:
                raise Invalid(f"surface target {iid} needs anchor 'surface'")
            x, y, z = _v(*target.get("offset", [0, 0, 0]))
            return self.surface_pose(x, y, z, t)
        spec = self.anchors.get(self.insts[iid]["component"]["id"], {}).get(anchor, {})
        if "via" in spec:
            return self.anchor(dict(target, instance=self.insts[iid]["attach"][spec["via"]]), t)
        if "control" in spec:
            pos = _add(self._c(iid)[spec["control"]], _v(*target.get("offset", [0, 0, 0])))
            return _pose(pos, [1., 0., 0.], [0., 1., 0.], [0., 0., 1.])
        return _at(self.pose(self.motion_of(iid), t), self.local(target))

    # Tracks ----------------------------------------------------------------------------------------
    def actions(self, motion):
        acts = self.tracks[motion]
        if motion in self._checked:
            return acts
        if self._kind(motion) != "motion" or not isinstance(acts, list) or not acts:
            raise Invalid(f"track {motion}: needs a motion instance and at least one action")
        last_end = -math.inf
        for k, a in enumerate(acts):
            where = f"track {motion} action {k}"
            if not isinstance(a, dict) or a.get("kind") not in ACTIONS:
                raise Invalid(f"{where}: kind must be one of {sorted(ACTIONS)}")
            s, e = a.get("start_s"), a.get("end_s")
            if "curve" in a:
                _check_curve(a, where)
            for x in (s, e):
                if x is not None and (isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x)):
                    raise Invalid(f"{where}: times must be finite seconds")
            if s is None or s < last_end:
                raise Invalid(f"{where}: starts before the previous action ends")
            if e is None and (a["kind"] not in ("ride", "release") or k != len(acts) - 1):
                raise Invalid(f"{where}: only a final ride or release may run open-ended")
            if e is not None and e <= s:
                raise Invalid(f"{where}: end_s must follow start_s")
            if a["kind"] in ("settle", "ride", "turn", "skip") and "target" not in a:
                raise Invalid(f"{where}: {a['kind']} needs a target")
            if a["kind"] in ("release", "sink"):
                v = a.get("velocity_mps")
                if not isinstance(v, list) or len(v) != 3 or not all(isinstance(x, (int, float)) and math.isfinite(x) for x in v):
                    raise Invalid(f"{where}: {a['kind']} needs velocity_mps, three finite numbers")
            h = a.get("height_m", 0)
            if isinstance(h, bool) or not isinstance(h, (int, float)) or not 0 <= h <= 100:
                raise Invalid(f"{where}: height_m must be 0 to 100 metres")
            last_end = e if e is not None else math.inf
        if acts[-1]["kind"] == "skip":
            raise Invalid(f"track {motion}: a skip must be followed by another skip, a sink or a release")
        self._checked.add(motion)
        return acts

    def entry(self, motion, k):
        """(pose, velocity) entering action k: the previous segment (or base) at start_s."""
        key = (motion, k)
        if key not in self._entries:
            if key in self._busy:
                raise Invalid(f"track {motion} depends on itself through its targets")
            self._busy.add(key)
            actions = self.actions(motion)
            s = actions[k]["start_s"]
            f = (lambda t: self.base(motion, t)) if k == 0 else (lambda t: self.segment(motion, k - 1, t))
            pose = f(s)
            prev = actions[k - 1] if k else None
            # A clamped predecessor is stationary beyond its end. Sampling
            # across that boundary would halve the incoming velocity.
            if "curve" in actions[k]:
                v = actions[k]["curve"]["v0"]
            elif prev and "curve" in prev and prev["end_s"] == s:
                v = prev["curve"]["v1"]
            elif prev and prev["end_s"] == s and prev["kind"] in ("release", "sink"):
                v = prev["velocity_mps"]
            elif prev and prev["end_s"] == s and prev["kind"] in ("ride", "skip"):
                h = min(STEP_S, s - prev["start_s"])
                v = _mul(_sub(pose["pos"], f(s - h)["pos"]), 1. / h)
            else:
                v = _mul(_sub(f(s + STEP_S)["pos"], f(s - STEP_S)["pos"]), 1. / (2 * STEP_S))
            self._entries[key] = (pose, v)
            self._busy.discard(key)
        return self._entries[key]

    def exit_target(self, motion, k):
        """Fixed end point of a turn or skip, and the turn's exit velocity."""
        a = self.actions(motion)[k]
        e, ve = self.entry(motion, k)
        key = ("target", motion, k)
        if key in self._busy:
            raise Invalid(f"track {motion} depends on itself through its targets")
        self._busy.add(key)
        try:
            x = self.anchor(a["target"], a["end_s"])["pos"]
        finally:
            self._busy.remove(key)
        if a["kind"] == "skip":
            return x, None
        speed = a.get("speed_mps", math.sqrt(_dot(ve, ve)))
        if isinstance(speed, bool) or not isinstance(speed, (int, float)) or not speed > 1.e-6:
            raise Invalid(f"track {motion} action {k}: a turn from rest needs speed_mps")
        return x, _mul(_norm(_sub(x, e["pos"])), speed)

    def segment(self, motion, k, t):
        a = self.actions(motion)[k]
        s, end, kind = a["start_s"], a.get("end_s"), a["kind"]
        if kind == "ride":
            return self.anchor(a["target"], t if end is None or t < end else end)
        e, ve = self.entry(motion, k)
        if "curve" in a:
            target = self.anchor(a["target"], t) if kind == "settle" else None
            return _curve_pose(a["curve"], kind, e, target, s, end, t)
        if kind == "settle":
            target = self.anchor(a["target"], t)
            if t >= end:
                return target
            u, D = _u(s, end, t), end - s
            u2, u3 = u * u, u * u * u
            pos = [(2 * u3 - 3 * u2 + 1) * p0 + (u3 - 2 * u2 + u) * D * v0 + (3 * u2 - 2 * u3) * p1
                   for p0, v0, p1 in zip(e["pos"], ve, target["pos"])]
            pos[1] += a.get("height_m", 0) * math.sin(M_PI * u) ** 2
            return _blend(e, target, _smooth(u), pos)
        if kind == "turn":
            x, vx = self.exit_target(motion, k)
            if t >= end:
                return _frame(_add(x, _mul(vx, t - end)), vx, [0., 1., 0.])
            u, D = _u(s, end, t), end - s
            pos = _hermite(e["pos"], ve, x, vx, u, D)
            v = _hermite(e["pos"], ve, x, vx, u, D, True)
            if _dot(v, v) < 1.e-12:  # leaving rest: head for the exit direction, as track.metal does
                v = vx
            return _blend(e, _frame(pos, v, [0., 1., 0.]), _smooth(u), pos)
        if kind == "skip":
            x, _ = self.exit_target(motion, k)
            u = _u(s, end, t)
            pos = _mix(e["pos"], x, u)
            pos[1] += 4 * a.get("height_m", 0) * u * (1 - u)
            return dict(e, pos=pos)
        stop = math.inf if end is None else end
        return dict(e, pos=_add(e["pos"], _mul(a["velocity_mps"], min(max(t, s), stop) - s)))

    def track(self, motion, t):
        acts = self.actions(motion)
        if t < acts[0]["start_s"]:
            return self.base(motion, t)
        k = max(i for i, a in enumerate(acts) if a["start_s"] <= t)
        return self.segment(motion, k, t)

    # Contacts --------------------------------------------------------------------------------------
    def contact(self, eid):
        if eid not in self._contacts:
            c = self.world["contacts"][eid]
            if ("contact", eid) in self._busy:
                raise Invalid(f"contact {eid} depends on its own ring")
            self._busy.add(("contact", eid))
            subject = c["subject"]
            if not isinstance(c["target"], dict):
                raise Invalid(f"contact {eid}: target must be {{instance, anchor, offset}}")
            self._kind(c["target"]["instance"])
            motion = self.motion_of(subject)
            # A contact is where a settle or skip reaches its target. Asking that action directly keeps the
            # contact's own ring out of its height.
            ending = [k for k, a in enumerate(self.actions(motion) if motion in self.tracks else [])
                      if a["kind"] in ("settle", "skip") and a.get("end_s") == c["time_s"] and a.get("target") == c["target"]]
            if not ending:
                raise Invalid(f"contact {eid}: no settle or skip of {motion} reaches {c['target']} at {c['time_s']} s")
            pos = self.segment(motion, ending[0], c["time_s"])["pos"]
            if c["target"]["instance"] == self.surface:
                gap = pos[1] - self.height(pos[0], pos[2], c["time_s"])
                if abs(gap) > 1.e-3:
                    raise Invalid(f"contact {eid}: {subject} is {gap:.4f} m from the water at {c['time_s']} s")
            self._busy.discard(("contact", eid))
            self._contacts[eid] = {"id": eid, "time_s": c["time_s"], "subject": subject, "target": c["target"], "position_m": pos}
        return self._contacts[eid]

    def contacts(self, before=math.inf):
        found = [self.contact(eid) for eid, c in self.world["contacts"].items() if c["time_s"] < before]
        return sorted(found, key=lambda c: (c["time_s"], c["id"]))


def _f3(v):
    return f"float3({', '.join(repr(float(x)) for x in v)})"


# Curved actions (opt-in): emitted only when some action carries a curve, so uncurved scenes keep their bytes.
# Explicit cubic Hermite p0 -> p1 over clamped u, D = end - start, plus a lift bump 16 * lift_m * u^2 (1 - u)^2 on y.
TRACK_CURVE_METAL = """
float3 track_curve_pos(float3 p0, float3 v0, float3 p1, float3 v1, float lift, float s, float end, float t) {
    float u = track_u(s, end, t);
    return track_hermite(p0, v0, p1, v1, u, end - s) + float3(0, 16. * lift * sq(u * (1. - u)), 0);
}
// skip, sink, release: entry axes, curve position, p1 after end.
Pose track_curve_hold(Pose e, float3 p0, float3 v0, float3 p1, float3 v1, float lift, float s, float end, float t) {
    e.pos = track_curve_pos(p0, v0, p1, v1, lift, s, end, t);
    return e;
}
Pose track_curve_blend(Pose e, Pose target, float u, float3 pos) {
    float w = track_smooth(u);
    float3 fwd = mix(e.fwd, target.fwd, w), up = mix(e.up, target.up, w);
    float3 right = cross(up, fwd);
    if (dot(right, right) < 1.e-12) {
        e.pos = pos;
        return e;
    }
    return track_frame(pos, fwd, up);
}
// settle: entry axes blend to the live target's, as track_settle; the caller rides the target after end.
Pose track_curve_settle(Pose e, Pose target, float3 p0, float3 v0, float3 p1, float3 v1, float lift, float s, float end, float t) {
    return track_curve_blend(e, target, track_u(s, end, t), track_curve_pos(p0, v0, p1, v1, lift, s, end, t));
}
// turn: heading along the exact derivative, lift included, blended from the entry as track_turn; coasts at v1 after end.
Pose track_curve_turn(Pose e, float3 p0, float3 v0, float3 p1, float3 v1, float lift, float s, float end, float t) {
    float u = track_u(s, end, t), D = end - s;
    float3 pos = t >= end ? p1 + v1 * (t - end) : track_curve_pos(p0, v0, p1, v1, lift, s, end, t);
    float3 v = t >= end ? v1 : track_hermite_velocity(p0, v0, p1, v1, u, D) +
                                   float3(0, 32. * lift * u * (1. - u) * (1. - 2. * u) / D, 0);
    if (dot(v, v) < 1.e-12 || dot(v.xz, v.xz) < 1.e-12 * dot(v, v)) {  // stationary or vertical
        e.pos = pos;
        return e;
    }
    return t >= end ? track_heading(pos, v) : track_curve_blend(e, track_heading(pos, v), u, pos);
}
"""


def compose_tracks(cpu, tracks, pose_call):
    """One Metal function per tracked motion. Entry states, turn and skip end points are literal values from
    the CPU reference, so both agree at every boundary; moving targets are evaluated at shutter time."""
    order, seen = [], set()

    def visit(motion, chain=()):
        if motion in chain:
            raise Invalid(f"track {motion} depends on itself through its targets")
        if motion in seen:
            return
        for a in cpu.actions(motion):
            if a["kind"] in ("settle", "ride"):
                dep = cpu.motion_of(a["target"]["instance"])
                if dep in tracks:
                    visit(dep, chain + (motion,))
        seen.add(motion)
        order.append(motion)
    for motion in tracks:
        visit(motion)

    out = ["\n// Director tracks (world v1)\n"]
    if any("curve" in a for m in order for a in cpu.actions(m)):
        out.append(TRACK_CURVE_METAL)
    for motion in order:
        acts = cpu.actions(motion)
        lines = [f"Pose track_{motion}(float t) {{",
                 f"    if (t < {float(acts[0]['start_s'])!r})\n        return {pose_call(motion, 't', tracked=False)};"]
        for k, a in enumerate(acts):
            s, end, kind = float(a["start_s"]), a.get("end_s"), a["kind"]
            if kind in ("settle", "ride"):
                if cpu._kind(a["target"]["instance"]) not in ("shape", "geometry", "motion"):
                    raise Invalid(f"track {motion}: {kind} needs a subject or motion as target")
                tm = cpu.motion_of(a["target"]["instance"])

                def target(time, a=a, tm=tm):
                    return f"track_at({pose_call(tm, time)}, {_f3(cpu.local(a['target']))})"
            if kind == "ride":
                expr = target("t") if end is None else f"t < {float(end)!r} ? {target('t')} : {target(repr(float(end)))}"
            else:
                e, ve = cpu.entry(motion, k)
                E = f"track_pose({_f3(e['pos'])}, {_f3(e['right'])}, {_f3(e['up'])}, {_f3(e['fwd'])})"
                c = a.get("curve")  # checked by _check_curve: a dict on a bounded non-ride action
                if c:
                    C = (f"{_f3(c['p0'])}, {_f3(c['v0'])}, {_f3(c['p1'])}, {_f3(c['v1'])}, {float(c['lift_m'])!r}, "
                         f"{s!r}, {float(end)!r}, t")
                if c and kind == "settle":
                    expr = f"t < {float(end)!r} ? track_curve_settle({E}, {target('t')}, {C}) : {target('t')}"
                elif c:
                    expr = f"track_curve_{'turn' if kind == 'turn' else 'hold'}({E}, {C})"
                elif kind == "settle":
                    expr = (f"t < {float(end)!r} ? track_settle({E}, {_f3(ve)}, {target('t')}, {s!r}, {float(end)!r}, "
                            f"{float(a.get('height_m', 0))!r}, t) : {target('t')}")
                elif kind == "turn":
                    x, vx = cpu.exit_target(motion, k)
                    expr = f"track_turn({E}, {_f3(ve)}, {_f3(x)}, {_f3(vx)}, {s!r}, {float(end)!r}, t)"
                elif kind == "skip":
                    x, _ = cpu.exit_target(motion, k)
                    expr = f"track_skip({E}, {_f3(x)}, {float(a.get('height_m', 0))!r}, {s!r}, {float(end)!r}, t)"
                else:
                    expr = f"track_glide({E}, {_f3(a['velocity_mps'])}, {s!r}, {float(end if end is not None else 1.e9)!r}, t)"
            nxt = acts[k + 1]["start_s"] if k + 1 < len(acts) else None
            lines.append(f"    if (t < {float(nxt)!r})\n        return {expr};" if nxt is not None else f"    return {expr};")
        out.append("\n".join(lines) + "\n}\n")
    return "".join(out)


def sample_pose(project, pkg, world, instance, anchor="origin", offset=(0, 0, 0), t=0.):
    """CPU reference pose {pos, right, up, fwd} of an instance's anchor at absolute time t, in world metres, +Y up.

    Covers lake.surface, bob.motion, rest.motion, track actions and the anchors aether.connected declares;
    anything else raises Invalid. Metal agrees to float precision."""
    pkg = pkg or check_package(extensions=[f"{e}@{v}" for e, v in project_extensions(project).items()])
    check_world(project, world)
    insts, _ = _resolve(project, pkg, world)
    return _Cpu(pkg, insts, world).anchor({"instance": instance, "anchor": anchor, "offset": list(offset)}, t)


def lighting_subjects(visual, subjects, fill, emitters):
    """One authored hit path for primary and mirror rays. Shadow rays only intersect."""
    def symbol(i):
        return visual[i]["component"]["symbol"]

    hits, blockers = [], []
    for index, item in enumerate(subjects):
        mat = visual[item]["attach"]["material"]
        material = visual[mat]["component"]["id"]
        head = f"""    {{
        Pose p = poses[{index}];
        float3 ld = scene_local(d, p);
        float3 lo = scene_local(o - p.pos, p);"""
        if visual[item]["component"]["kind"] == "shape":
            head += f"""
        float sc = i_{item}.scale_m;
        PaperSample s = {symbol(item)}_shape(i_{item}, lo / sc, ld, t);
        float u = s.t * sc;
        if (s.t < 1.e6 && u > 0. && u < depth) {{"""
            if material != "paper.material":
                raise Invalid("skyfill needs paper.material on folded shapes")
            shade = f"""float3 base = {symbol(mat)}_shade(i_{mat}, s, ld, scene_local(L.sun, p), L.day, t);
            col = skyfill_paper(i_{fill}, t, base);"""
            albedo = f"i_{mat}.tint * s.tone * mix(1., .13 + .55*s.open*s.open, s.cavity)"
            point, normal = "o + u*d", "p.right*s.n.x + p.up*s.n.y + p.fwd*s.n.z"
        else:
            head += f"""
        SurfaceHit h = {symbol(item)}_hit(i_{item}, lo, ld, t);
        float u = h.t;
        if (u > 0. && u < depth && u < 1.e6) {{"""
            shade = f"""SurfaceHit w = hit_to_world(h, p);
            col = {symbol(mat)}_shade(i_{mat}, w, d, L, t);"""
            point, normal = "w.p", "w.n"
            if material == "botany.shading":
                albedo = f"skyfill_botany(i_{mat}, w)"
            elif material == "glow.shading":
                albedo = f"i_{mat}.shell"
            elif material == "matte.shading":
                albedo = f"i_{mat}.albedo"
            else:
                raise Invalid(f"skyfill has no diffuse response for {material}")
        if emitters and visual[fill]["controls"]["quality"] and visual[fill]["controls"]["local_gain"] > 0:
            shade += f"""
            col += clamp({albedo}, 0., 1.) * skyfill_local({point}, {normal}, t, poses) / PI;"""
        hits.append(head + f"""
            depth = u;
            {shade}
        }}
    }}""")
        blockers.append(head + " return true; }\n    }")
    prelude = ""
    if any(v["component"]["id"] == "botany.shading" for v in visual.values()) and emitters:
        prelude = """float3 skyfill_botany(constant BotanyFinishControls& c, SurfaceHit w) {
    botany::Palette a = {c.sheet, c.rib, c.core, c.roughness, c.transmission};
    return botany::appearance(a, int(w.part), w.uv.x, w.uv.y, c.footprint).albedo;
}
"""
    return prelude + """bool skyfill_blocked(float3 o, float3 d, float t, thread const Pose* poses, float depth) {
""" + "\n".join(blockers) + """
    return false;
}
float3 skyfill_subjects(float3 o, float3 d, float t, SceneLight L, thread const Pose* poses,
                        thread float& depth, float3 col) {
""" + "\n".join(hits) + """
    return col;
}
"""


def compose_emitters(visual, emitters, fill=None, part_hooks=False):
    """Hooks for the emitter kind: glow along a camera ray and illuminance on a surface point, summed over
    every emitter instance. Each member reads its position from the attached group-motion at absolute time t;
    its answer distance is the fixed distance between its home and the hero's (member 0) home. An emitter
    that names parts also gets int scene_emitter_part_<instance>(o, d, t, pixel_rad, depth) when part_hooks is set;
    it is off by default so that projects compose to the same bytes as before."""
    glow, light, reflected, part = [], [], [], []
    for e in emitters:
        es, m = visual[e]["component"]["symbol"], visual[e]["attach"]["motion"]
        ms = visual[m]["component"]["symbol"]
        if part_hooks and "parts" in visual[e]["component"]:
            # The emitter's own part index under a camera ray. Part ids belong to one emitter, so there is one
            # function per instance. It reads the same positions and intensities as the glow loop.
            part.append(f"""int scene_emitter_part_{e}(float3 o, float3 d, float t, float pixel_rad, float depth) {{
    float3 pos[64];
    float intensity[64];
    for (int i = 0; i < 64; i++) {{
        pos[i] = float3(0.);
        intensity[i] = 0.;
        if (i < i_{e}.count) {{
            float3 home = {ms}_home(i_{m}, i);
            pos[i] = {ms}_position(i_{m}, i, t, float3(0.));
            intensity[i] = {es}_pulse_directed(i_{e}, i, t, length(home - {ms}_home(i_{m}, 0)), home).intensity;
        }}
    }}
    return {es}_part(i_{e}, o, d, pos, intensity, pixel_rad, depth);
}}
""")
        def loop(n, acc):
            return (f"        for (int i = 0; i < {n}; i++) {{\n"
                    f"            float3 home = {ms}_home(i_{m}, i), pos = {ms}_position(i_{m}, i, t, float3(0.));\n"
                    f"            auto s = {es}_pulse_directed(i_{e}, i, t, length(home - {ms}_home(i_{m}, 0)), home);\n"
                    f"            {acc};\n        }}\n")
        glow.append(loop(f"i_{e}.count", f"g += {es}_glow(i_{e}, o, d, pos, s.intensity, pixel_rad, depth)"))
        acc = f"e += {es}_illuminance(i_{e}, p, n, pos, s.intensity)"
        if fill:
            # Reflected footprint: o is the water point, so widen pixel_rad until the core spans the whole
            # camera->water->source path, eye_distance + out, rather than the water->source leg alone.
            reflected.append(loop(f"i_{e}.count", f"""float out = dot(pos - o, d);  // water->source along the reflected ray
            if (s.intensity > 0. && out > 0. && out < depth && pos.y > surface_height(pos.xz, t))
                g += {es}_glow(i_{e}, o, d, pos, s.intensity, pixel_rad * (eye_distance + out) / out, depth)"""))
            acc = f"""float3 incident = {es}_illuminance(i_{e}, p, n, pos, s.intensity);
            if (any(incident > 0.)) {{
                float3 to_light = pos - p;
                float dist = length(to_light);
                if (dist > .0002) {{
                    float3 d = to_light / dist;
                    if (pos.y > surface_height(pos.xz, t) &&
                        !skyfill_blocked(p + .0001*d, d, t, poses, dist - .0001))
                        e += incident;
                }}
            }}"""
        light.append(loop(f"min(i_{e}.light_count, i_{e}.count)", acc))
    if fill:
        local = "".join(light) if visual[fill]["controls"]["quality"] and visual[fill]["controls"]["local_gain"] else ""
        return f"""
float3 scene_emitter_glow(float3 o, float3 d, float t, float pixel_rad, float depth) {{
    float3 g = 0.;
{"".join(glow)}    return g;
}}
{"".join(part)}float3 skyfill_emitter_glow(float3 o, float3 d, float t, float pixel_rad, float depth, float eye_distance) {{
    float3 g = 0.;
{"".join(reflected)}    return g;
}}
float3 skyfill_local(float3 p, float3 n, float t, thread const Pose* poses) {{
    float3 e = 0.;
{local}    return min(e * i_{fill}.local_gain, i_{fill}.limit);
}}
"""
    return ("\n// Emitters: visible glow on camera rays, illuminance for surfaces\n"
            "float3 scene_emitter_glow(float3 o, float3 d, float t, float pixel_rad, float depth) {\n"
            "    float3 g = 0.;\n" + "".join(glow) + "    return g;\n}\n"
            "float3 scene_emitter_light(float3 p, float3 n, float t) {\n"
            "    float3 e = 0.;\n" + "".join(light) + "    return e;\n}\n" + "".join(part))


def emitter_light(visual, mat):
    """Diffuse reflection of emitter light from a geometry hit: albedo * E / PI."""
    # Shading reports no albedo, so use its albedo control when it has one, else mid grey.
    has = any(c["name"] == "albedo" and c["type"] == "float3" for c in visual[mat]["component"]["controls"])
    albedo = f"i_{mat}.albedo" if has else "float3(.5)"
    return f"\n            SurfaceHit w = hit_to_world(h, p);\n            col += {albedo} * scene_emitter_light(w.p, w.n, t) / PI;"


def compose_sound(insts, rate, duration=None):
    stop = round(duration * rate) if duration is not None else None
    plan = []
    for iid, x in insts.items():
        m, c = x["component"], x["controls"]
        if m["kind"] != "sound":
            continue
        at = lambda s: round(s * rate)
        if m["symbol"] == "foley":
            if c["end_s"] <= c["start_s"]:
                raise Invalid(f"{iid}: end_s must follow start_s")
            if stop is not None:
                c = dict(c, end_s=min(c["end_s"], duration))
            if at(c["start_s"]) >= at(c["end_s"]):
                raise Invalid(f"{iid}: Foley exceeds the project duration")
            args = {"intensity": c["intensity"], "seconds": c["end_s"] - c["start_s"]}
            if c["generator"] == "rain":
                args["surface"] = c["surface"]
            plan.append({"instance": iid, "call": f"resonance.foley.{c['generator']}", "args": args,
                         "start_sample": at(c["start_s"]), "end_sample": at(c["end_s"]),
                         "fade_in_samples": at(c["fade_in_s"]), "fade_out_samples": at(c["fade_out_s"]),
                         "gain_db": c["gain_db"], "seed": c["seed"]})
        else:
            notes = [{"pitch": p, "start_sample": at(c["start_s"] + k * c["spacing_s"]),
                      "length_samples": at(c["hold_s"]), "velocity": c["velocity"]} for k, p in enumerate(c["pitches"])]
            if stop is not None:
                for note in notes:
                    remaining = stop - note["start_sample"]
                    if remaining <= 0:
                        raise Invalid(f"{iid}: note starts outside the project")
                    note["length_samples"] = min(note["length_samples"], remaining)
            plan.append({"instance": iid, "call": "resonance.sampler", "instrument": c["instrument"],
                         "samples_sha256": m["binding"]["samples"]["sha256"], "notes": notes, "gain_db": c["gain_db"]})
    return plan


def lock(project, pkg, insts):
    # Every instance the project names, so a take that omits a contact-bound sound keeps the same lock.
    used = {pkg.find(i["component"])["id"] for i in project.get("instances", [])} | {x["component"]["id"] for x in insts.values()}
    if "connected" in project:
        used.add("track.interface")
    used = ordered_components(pkg, used)
    out = {"package": pkg.manifest["id"], "version": pkg.manifest["version"], "digest": package_digest(pkg.root),
           "components": {cid: f"{cid}@{pkg.components[cid]['version']} {pkg.components[cid]['digest']}" for cid in used}}
    named = project_extensions(project)
    pending = list(named)
    while pending:
        for dep in pkg.extensions[pending.pop()]["manifest"]["requires"].get("extensions", []):
            if dep["id"] not in named:
                named[dep["id"]] = dep["version"]
                pending.append(dep["id"])
    if named:  # only projects that opt in carry this key, so starter-only locks stay byte-identical
        out["extensions"] = {e: f"{e}@{v} {pkg.extensions[e]['digest']}" for e, v in sorted(named.items())}
    return out


def project_extensions(project):
    """{extension id: version} named by a project as "id@version" strings."""
    named = {}
    for ref in project.get("extensions", []):
        eid, _, version = str(ref).partition("@")
        if not eid or not SEMVER.match(version) or eid in named:
            raise Invalid(f"extension reference {ref!r} must be a unique id@version")
        named[eid] = version
    return named


def compose(project, pkg=None, pinned=True, world=None, part_hooks=False):
    """Compose a project. A connected project (top-level "connected") needs the Director's world v1 and is
    never composed as a legacy one; its result adds events, omitted and the consumed world. part_hooks=True also
    emits the hooks that report which named part a ray sees, for tools such as an object-ID pass; the result
    and the lock are otherwise the same, and without it the Metal is byte for byte what it was."""
    pkg = pkg or check_package(extensions=[f"{e}@{v}" for e, v in project_extensions(project).items()])
    engine = project.get("engine")
    if engine and not in_range(engine["aether"], pkg.manifest["engine"]["compatible"]):
        raise Invalid(f"Aether {engine['aether']} is outside {pkg.manifest['engine']['compatible']}")
    connected = "connected" in project
    if connected and world is None:
        raise Invalid(f"{project.get('title')}: connected project needs a Director world")
    if world is not None and not connected:
        raise Invalid(f"{project.get('title')}: a Director world applies only to a connected project")
    if connected:
        if project_extensions(project).get("aether.connected") is None:
            raise Invalid(f"{project.get('title')}: a connected project must opt into aether.connected")
        check_world(project, world)
    insts, omitted = _resolve(project, pkg, world)
    cpu = _Cpu(pkg, insts, world) if connected else None
    result = {"metal": compose_metal(pkg, insts, world, cpu, part_hooks), "sound": compose_sound(insts, project.get("sample_rate", 48000), project.get("duration_s")),
              "controls": {i: x["controls"] for i, x in insts.items()}, "lock": lock(project, pkg, insts)}
    if connected:
        for entry in result["sound"]:
            if insts[entry["instance"]].get("events"):
                entry["events"] = insts[entry["instance"]]["events"]
        result["events"] = cpu.contacts()
        result["omitted"] = omitted
        result["world"] = world
    if pinned and project.get("library") != result["lock"]:
        raise Invalid(f"{project.get('title')}: library pin differs from the package; review the change, then run lock")
    return result


def check_fixtures(pkg):
    for path in sorted((pkg.root / "fixtures").glob("*.json")):
        compose(load_json(path), pkg)


def example_world(path):
    """A connected example's stand-in Director world, examples/worlds/<name>.json; None for other projects."""
    path = Path(path)
    if "connected" not in load_json(path):
        return None
    world = path.parent / "worlds" / path.name
    if not world.is_file():
        raise Invalid(f"{path.name}: connected example needs {world.relative_to(path.parent)}")
    return load_json(world)


def check_extensions(root=ROOT):
    """Validate each extension on its own (with what it requires) and compose its examples."""
    done = []
    for eid, folder in extension_dirs(root).items():
        pkg = check_package(root, [eid])
        for path in sorted((folder / "examples").glob("*.json")):
            project = load_json(path)
            named = [f"{e}@{v}" for e, v in project_extensions(project).items()]
            # An example may also use sibling extensions; it composes against exactly what it names.
            compose(project, pkg if set(project_extensions(project)) <= set(pkg.extensions) else Package(root, named),
                    world=example_world(path))
        done.append(f"{eid}@{pkg.extensions[eid]['manifest']['version']} {pkg.extensions[eid]['digest']}")
    return done


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "check"
    if cmd == "check":
        pkg = check_package()
        check_fixtures(pkg)
        print(f"ok {pkg.manifest['id']}@{pkg.manifest['version']} {package_digest()}")
        for line in check_extensions():
            print(f"ok extension {line}")
    elif cmd == "digest":
        print(package_digest())
    elif cmd == "seal" and len(argv) == 3:
        pkg = Package(extensions=[argv[2]])
        eid = argv[2].partition("@")[0]
        for cid in pkg.extensions[eid]["manifest"]["components"]:
            m = pkg.components[cid]
            m["digest"] = component_digest(pkg.folders[cid], m)
            (pkg.folders[cid] / "component.json").write_text(json.dumps(m, indent=1, ensure_ascii=False) + "\n")
        print(extension_digest(pkg.extensions[eid]["folder"]))
    elif cmd == "seal":
        pkg = Package()
        for cid, m in pkg.components.items():
            m["digest"] = component_digest(pkg.root / "components" / cid, m)
            (pkg.root / "components" / cid / "component.json").write_text(json.dumps(m, indent=1, ensure_ascii=False) + "\n")
        print(package_digest())
    elif cmd in ("lock", "compose") and len(argv) in (3, 4):
        path = Path(argv[2])
        project = load_json(path)
        world = load_json(argv[3]) if len(argv) == 4 else example_world(path)
        if cmd == "lock":
            project["library"] = compose(project, pinned=False, world=world)["lock"]
            path.write_text(json.dumps(project, indent=1, ensure_ascii=False) + "\n")
            print(project["library"]["digest"])
        else:
            print(json.dumps(compose(project, world=world), indent=1))
    else:
        print(__doc__, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except Invalid as e:
        print(f"invalid: {e}", file=sys.stderr)
        sys.exit(1)
