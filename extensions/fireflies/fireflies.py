"""Offline checks for the aether.fireflies extension. Standard library only; reuses tools/aetherlib.py.

    python extensions/fireflies/fireflies.py check           manifests, digests, presets, examples
    python extensions/fireflies/fireflies.py seal            rewrite component digests after review
    python extensions/fireflies/fireflies.py lock EXAMPLE    pin an example project to this extension
    python extensions/fireflies/fireflies.py emit OUT_DIR    write generated controls for compile checks

Nothing here renders, compiles or runs a GPU. The extension is opt-in: the starter is only read to pin it.
"""

import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "tools"))
import aetherlib  # noqa: E402
from aetherlib import Invalid  # noqa: E402,F401


EXTENSION_FILE = "aether-extension.json"
REF = "aether.fireflies@0.1.0"


class Extension(aetherlib.Package):
    """This folder seen through aetherlib's Package interface, so its checks are reused unchanged.

    ponytail: local shim until the shared extension loader (L0.5A) merges; then load with
    aetherlib.Package(extensions=["aether.fireflies@0.1.0"]) and delete this class.
    """

    def __init__(self, folder=HERE):
        self.root = Path(folder)
        self.manifest = aetherlib.load_json(self.root / EXTENSION_FILE)
        if self.manifest.get("format") != "aether.extension/0.1":
            raise Invalid("extension format must be aether.extension/0.1")
        self.components = {}
        for cid in self.manifest["components"]:
            sub = self.root / "components" / cid
            if sub.is_symlink() or (sub / "component.json").is_symlink():
                raise Invalid(f"symlink in component {cid}")
            self.components[cid] = aetherlib.load_json(sub / "component.json")
        presets = aetherlib.load_json(self.root / aetherlib.PRESETS_FILE)["presets"]
        self.presets = {p["id"]: p for p in presets}
        if len(self.presets) != len(presets):
            raise Invalid("duplicate preset id")

    @property
    def kinds(self):
        return self.manifest["kinds"]


def package():
    return Extension()


def digest(folder=HERE):
    """Manifest, presets and listed component folders, as package_digest does for the starter."""
    folder = Path(folder)
    files = [folder / EXTENSION_FILE, folder / aetherlib.PRESETS_FILE]
    for cid in aetherlib.load_json(folder / EXTENSION_FILE)["components"]:
        files += sorted(p for p in (folder / "components" / cid).rglob("*") if p.is_file() and not p.name.startswith("."))
    lines = sorted(f"{p.relative_to(folder).as_posix()} {aetherlib.digest_bytes(p.read_bytes())}\n" for p in files)
    return aetherlib.digest_bytes("".join(lines).encode())


def rules(component_id, v, where):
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
    insts = aetherlib.resolve(project, pkg)
    for iid, x in insts.items():
        rules(x["component"]["id"], x["controls"], iid)
    return insts


def lock(project, pkg):
    """The lock shape of the shared loader draft: the starter pin plus this extension's pin."""
    if project.get("extensions") != [REF]:
        raise Invalid(f"{project.get('title')}: name the extension as \"extensions\": [\"{REF}\"]")
    used = aetherlib.ordered_components(pkg, {x["component"]["id"] for x in resolve(project, pkg).values()})
    starter = aetherlib.Package().manifest
    return {"package": starter["id"], "version": starter["version"], "digest": aetherlib.package_digest(),
            "components": {cid: f"{cid}@{pkg.components[cid]['version']} {pkg.components[cid]['digest']}" for cid in used},
            "extensions": {"aether.fireflies": f"{REF} {digest()}"}}


def check(pkg=None):
    pkg = pkg or package()
    base = pkg.manifest["requires"]["package"]
    if base["digest"] != aetherlib.package_digest() or f"{pkg.manifest['id']}@{pkg.manifest['version']}" != REF:
        raise Invalid("the extension must name aether.starter at its current digest and itself as " + REF)
    for cid in pkg.components:
        aetherlib.check_component(pkg, cid)
    aetherlib.ordered_components(pkg, pkg.components)
    for preset in pkg.presets.values():
        aetherlib.check_preset(pkg, preset)
        m = pkg.components[preset["component"]]
        values = {c["name"]: c["default"] for c in m["controls"]} | preset["controls"]
        rules(m["id"], values, f"preset {preset['id']}")
    for cid, m in pkg.components.items():
        resolve(m["test_scene"], pkg)
    if set(pkg.kinds) & set(aetherlib.Package().kinds):
        raise Invalid("extensions add kinds, never replace them")
    for path in sorted((HERE / "examples").glob("*.json")):
        project = aetherlib.load_json(path)
        if project.get("library") != lock(project, pkg):
            raise Invalid(f"{path.name}: library pin differs from the extension; review the change, then run lock")
    return pkg


def struct(m):
    fields = "".join(f"    {c['type'] if c['type'] in ('int', 'float3') else 'float'} {c['name']};\n" for c in m["controls"])
    return f"struct {aetherlib.struct_name(m)} {{\n{fields}}};\n"


def literal(c, v):
    if c["type"] == "int":
        return str(int(v))
    if c["type"] == "float3":
        return "float3(" + ", ".join(f"{float(x)!r}f" for x in v) + ")"
    return f"{float(v)!r}f"


def emit(out):
    """Write controls.h (structs plus one constructor per preset and default) and fireflies_check.metal."""
    pkg = check()
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    head = ["// Generated by fireflies.py emit from the manifests. Do not edit.\n"]
    for cid in pkg.components:
        head.append(struct(pkg.components[cid]))
    cpp = ["#ifndef __METAL_VERSION__\n"]
    choices = [(cid, "default", {}) for cid in pkg.components]
    choices += [(p["component"], p["id"].split(".", 1)[1].replace("-", "_"), p["controls"]) for p in pkg.presets.values()]
    for cid, name, over in choices:
        m = pkg.components[cid]
        vals = ", ".join(literal(c, over.get(c["name"], c["default"])) for c in m["controls"])
        cpp.append(f"inline {aetherlib.struct_name(m)} {m['symbol']}_{name}() {{ return {{{vals}}}; }}\n")
    cpp.append("#endif\n")
    (out / "controls.h").write_text("".join(head + cpp))
    # Offline Metal compile unit: real sources plus a kernel that calls every entry through constant&.
    defaults = {cid: ", ".join(literal(c, c["default"]) for c in pkg.components[cid]["controls"]) for cid in pkg.components}
    metal = ["#include <metal_stdlib>\nusing namespace metal;\n", *head[1:]]
    metal += [pkg.source(cid) for cid in aetherlib.ordered_components(pkg, pkg.components)]
    metal.append(f"""
constant FireflyControls i_flies = {{{defaults['firefly.emitter']}}};
constant HoverControls i_meadow = {{{defaults['hover.motion']}}};
kernel void fireflies_compile_check(device float4* out [[buffer(0)]], uint id [[thread_position_in_grid]]) {{
    int i = int(id % 64);
    float t = float(id) * .01f;
    float3 pos = hover_position(i_meadow, i, t, float3(0.f, 0.f, 0.f));
    FireflyState s = firefly_pulse(i_flies, i, t, length(hover_home(i_meadow, i) - hover_home(i_meadow, 0)));
    float3 g = firefly_glow(i_flies, float3(0.f, 1.f, -3.f), float3(0.f, 0.f, 1.f), pos, s.intensity, .001f, 1.e5f);
    float3 e = firefly_illuminance(i_flies, float3(0.f, 0.f, 0.f), float3(0.f, 1.f, 0.f), pos, s.intensity);
    out[id] = float4(g + e, s.cycles + s.lock + s.level);
}}
""")
    (out / "fireflies_check.metal").write_text("".join(metal))


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "check"
    if cmd == "check":
        pkg = check()
        print(f"ok {REF} {digest()}")
    elif cmd == "seal":
        pkg = package()
        for cid, m in pkg.components.items():
            m["digest"] = aetherlib.component_digest(HERE / "components" / cid, m)
            (HERE / "components" / cid / "component.json").write_text(json.dumps(m, indent=1, ensure_ascii=False) + "\n")
        print(digest())
    elif cmd == "lock" and len(argv) == 3:
        path = Path(argv[2])
        project = aetherlib.load_json(path)
        project["library"] = lock(project, package())
        path.write_text(json.dumps(project, indent=1, ensure_ascii=False) + "\n")
        print(project["library"]["digest"])
    elif cmd == "emit" and len(argv) == 3:
        emit(argv[2])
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
