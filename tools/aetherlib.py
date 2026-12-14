"""Offline validation, digests and reference composition for Aether Library packages.

Standard library only. Nothing here renders, compiles shaders or synthesizes audio.

    python tools/aetherlib.py check                  validate the package and fixtures
    python tools/aetherlib.py digest                 print the package digest
    python tools/aetherlib.py seal                   rewrite component digests after an edit
    python tools/aetherlib.py lock PROJECT.json      pin a project to the current package
    python tools/aetherlib.py compose PROJECT.json   print the resolved scene, sound plan and lock as JSON
    python tools/aetherlib.py seal EXTENSION_ID      rewrite one extension's component digests

Extensions are opt-in, data-only overlays under extensions/<dir>/ (see extensions/interface/README.md).
A project names them in "extensions"; the starter package and its digest never change.
"""

from hashlib import sha256
import json
from pathlib import Path
import re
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


def resolve(project, pkg):
    """Return instances with merged controls: defaults, then preset, then project values with cues resolved."""
    cues = project.get("cues", {})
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
            if isinstance(value, dict):
                if controls[name]["unit"] != "s" or set(value) - {"cue", "offset_s"} or value.get("cue") not in cues:
                    raise Invalid(f"{iid}.{name}: a cue reference needs a seconds control and a cue from the project")
                at, offset = cues[value["cue"]], value.get("offset_s", 0)
                if any(type(x) not in (int, float) for x in (at, offset)):
                    raise Invalid(f"{iid}.{name}: cue and offset must be numeric seconds")
                value = at + offset
            values[name] = value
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
    return out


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


def compose_metal(pkg, insts):
    """Reference Metal scene for Aether's loader: component sources, control constants, hooks and shade()."""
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
    parts = []
    for cid in ordered_components(pkg, used):
        m = pkg.components[cid]
        parts.append(f"// {cid}@{m['version']} {m['digest']}\n")
        if m["controls"]:
            parts.append(control_struct(m))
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
    effects = [i for i in by_kind.get("effect", []) if visual[i]["attach"].get("surface") == surface]
    disturb = " + ".join(f"{sym(i)}_disturbance(i_{i}, p, t)" for i in effects) or "0."
    height = f"{sym(surface)}_height(i_{surface}, p, t) + surface_disturbance(p, t)" if surface else "0."
    parts.append(f"float surface_disturbance(float2 p, float t) {{ return {disturb}; }}\n")
    parts.append(f"float surface_height(float2 p, float t) {{ return {height}; }}\n")
    emitters = by_kind.get("emitter", [])  # from an extension; absent in starter-only scenes
    if emitters:
        parts.append(compose_emitters(visual, emitters))

    def pose_call(motion, time):
        wind = visual[motion]["attach"].get("wind")
        if wind:
            return f"{sym(motion)}_in_wind(i_{motion}, {time}, i_{wind})"
        return f"{sym(motion)}_motion(i_{motion}, {time})"

    shapes = by_kind.get("shape", [])
    geometry = by_kind.get("geometry", [])  # from an extension; absent in starter-only scenes
    (light,), (camera,) = by_kind["light"], by_kind["camera"]
    body = [f"    SceneLight L = {sym(light)}_light(i_{light}, t);"]
    for s in shapes + geometry:
        mot = visual[s]["attach"]["motion"]
        body.append(f"    Pose pose_{s} = {pose_call(mot, 't')};")
    casters = [f"float4(pose_{s}.pos, i_{s}.scale_m)" for s in shapes]
    casters += [f"float4(pose_{g}.pos, {sym(g)}_bound(i_{g}))" for g in geometry]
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
    if surface:
        body.append(f"    float3 col = {sym(surface)}_shade(i_{surface}, ray.o, ray.d, t, L, casters, {len(casters)}, depth);")
    else:
        body.append("    float3 col = scene_sky(L, ray.d);")
    for s in shapes:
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
    for g in geometry:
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
        # ponytail: the engine does not pass the frame width to shade(); assume the 960 px preview, so at
        # larger widths an unresolved fly spans a few pixels rather than shimmering. Pass the width to upgrade.
        focal = f"i_{camera}.focal" if any(c["name"] == "focal" for c in visual[camera]["component"]["controls"]) else "1."
        body.append(f"    col += scene_emitter_glow(ray.o, ray.d, t, 1. / ({focal} * 960.), depth);")
    body.append("    return col;")
    parts.append("\nstruct SceneData {\n    uint unused;\n};\n")
    parts.append("float3 shade(float2 uv, float t, constant SceneData& data) {\n" + "\n".join(body) + "\n}\n")
    return "".join(parts)


def compose_emitters(visual, emitters):
    """Hooks for the emitter kind: glow along a camera ray and illuminance on a surface point, summed over
    every emitter instance. Each member reads its position from the attached group-motion at absolute time t;
    its answer distance is the fixed distance between its home and the hero's (member 0) home."""
    glow, light = [], []
    for e in emitters:
        es, m = visual[e]["component"]["symbol"], visual[e]["attach"]["motion"]
        ms = visual[m]["component"]["symbol"]
        def loop(n, acc):
            return (f"        for (int i = 0; i < {n}; i++) {{\n"
                    f"            float3 home = {ms}_home(i_{m}, i), pos = {ms}_position(i_{m}, i, t, float3(0.));\n"
                    f"            auto s = {es}_pulse_directed(i_{e}, i, t, length(home - {ms}_home(i_{m}, 0)), home);\n"
                    f"            {acc};\n        }}\n")
        glow.append(loop(f"i_{e}.count", f"g += {es}_glow(i_{e}, o, d, pos, s.intensity, pixel_rad, depth)"))
        light.append(loop(f"min(i_{e}.light_count, i_{e}.count)", f"e += {es}_illuminance(i_{e}, p, n, pos, s.intensity)"))
    return ("\n// Emitters: visible glow on camera rays, illuminance for surfaces\n"
            "float3 scene_emitter_glow(float3 o, float3 d, float t, float pixel_rad, float depth) {\n"
            "    float3 g = 0.;\n" + "".join(glow) + "    return g;\n}\n"
            "float3 scene_emitter_light(float3 p, float3 n, float t) {\n"
            "    float3 e = 0.;\n" + "".join(light) + "    return e;\n}\n")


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
    used = ordered_components(pkg, {x["component"]["id"] for x in insts.values()})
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


def compose(project, pkg=None, pinned=True):
    pkg = pkg or check_package(extensions=[f"{e}@{v}" for e, v in project_extensions(project).items()])
    engine = project.get("engine")
    if engine and not in_range(engine["aether"], pkg.manifest["engine"]["compatible"]):
        raise Invalid(f"Aether {engine['aether']} is outside {pkg.manifest['engine']['compatible']}")
    insts = resolve(project, pkg)
    result = {"metal": compose_metal(pkg, insts), "sound": compose_sound(insts, project.get("sample_rate", 48000), project.get("duration_s")),
              "controls": {i: x["controls"] for i, x in insts.items()}, "lock": lock(project, pkg, insts)}
    if pinned and project.get("library") != result["lock"]:
        raise Invalid(f"{project.get('title')}: library pin differs from the package; review the change, then run lock")
    return result


def check_fixtures(pkg):
    for path in sorted((pkg.root / "fixtures").glob("*.json")):
        compose(load_json(path), pkg)


def check_extensions(root=ROOT):
    """Validate each extension on its own (with what it requires) and compose its examples."""
    done = []
    for eid, folder in extension_dirs(root).items():
        pkg = check_package(root, [eid])
        for path in sorted((folder / "examples").glob("*.json")):
            compose(load_json(path), pkg)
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
    elif cmd in ("lock", "compose") and len(argv) == 3:
        path = Path(argv[2])
        project = load_json(path)
        if cmd == "lock":
            project["library"] = compose(project, pinned=False)["lock"]
            path.write_text(json.dumps(project, indent=1, ensure_ascii=False) + "\n")
            print(project["library"]["digest"])
        else:
            print(json.dumps(compose(project), indent=1))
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
