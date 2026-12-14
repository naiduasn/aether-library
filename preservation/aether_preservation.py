"""Offline preservation and data-only preset exchange for Aether projects (L0.4).

Stdlib only. No catalog dependency, no rendering, no execution of archived content.

Layout used here:
  cache/<id>/<version>/...          shared local cache. A real L0.1 package (aether-package.json,
                                    presets.json, components/) or a synthetic test component.
  project/project.json              optional L0.1 project (aether.project/0.1), checked by composition
  project/lock.json                 exact pins: {"dependencies": [{id, version, content_sha256,
                                                 source_digest, components}], "external": [{name, reason}]}
  project/presets/<name>.json       data-only presets
  <archive>.zip                     project files + deps/<id>/<version>/... + archive.json

L0.1's package format is read only through `read_descriptor`, which validates packages with
L0.1's `tools/aetherlib.py` loaded from this library checkout (see `trusted_lib`), never from a
cache or an archive.
"""
from __future__ import annotations

import functools
import hashlib
import importlib.machinery
import importlib.util
import json
import math
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

ARCHIVE_SCHEMA = 1
EXCHANGE_FORMAT = "aether-preset-exchange"
EXCHANGE_SCHEMA = 1

# Limits for untrusted input. ponytail: fixed caps, make them arguments if real archives outgrow them.
MAX_ENTRIES = 10_000
MAX_FILE_BYTES = 256 * 1024 * 1024
MAX_TOTAL_BYTES = 2 * 1024 * 1024 * 1024
MAX_BUNDLE_BYTES = 1024 * 1024

_ID_RE = re.compile(r"[a-z0-9][a-z0-9._-]{0,127}")
_VERSION_RE = re.compile(r"[0-9A-Za-z][0-9A-Za-z.+-]{0,63}")
_SHA_RE = re.compile(r"[0-9a-f]{64}")
_ZIP_DATE = (1980, 1, 1, 0, 0, 0)


class PreservationError(Exception):
    """Unsafe or invalid input. Nothing has been written when this is raised."""


# ---------------------------------------------------------------- L0.1 package contract

def trusted_lib():
    """L0.1's `tools/aetherlib.py` from the library checkout that ships this module.

    AETHER_LIBRARY_ROOT may name another checkout (used to test against an unmerged starter).
    The path never comes from a cache, project or archive: archived packages are data only.
    """
    root = Path(os.environ.get("AETHER_LIBRARY_ROOT") or Path(__file__).resolve().parents[1])
    return _load_lib(str((root / "tools" / "aetherlib.py").resolve()))


@functools.lru_cache(maxsize=None)
def _load_lib(path: str):
    if not Path(path).is_file():
        raise PreservationError(f"L0.1 tools not found at {path}; real packages cannot be checked")
    spec = importlib.util.spec_from_file_location("aether_trusted_aetherlib", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _ref(cid: str, comp: dict) -> str:
    """Component pin in L0.1's lock form: "id@version sha256:..." (synthetic fixtures have no digest)."""
    return f"{cid}@{comp['version']}" + (f" {comp['digest']}" if comp["digest"] else "")


EXTENSION_FILE = "aether-extension.json"


def _is_extension(d: Path) -> bool:
    return (Path(d) / EXTENSION_FILE).is_file()


def _guard_package_paths(root: Path, manifest_name: str = "aether-package.json") -> None:
    """Keep every file L0.1's loader will open inside the package (or extension) folder."""
    manifest = _load_json(root / manifest_name)
    cids = manifest.get("components") if isinstance(manifest, dict) else None
    if not isinstance(cids, list):
        raise PreservationError(f"{manifest_name} must list components")
    for cid in cids:
        if not isinstance(cid, str) or "/" in cid:
            raise PreservationError(f"invalid component folder: {cid!r}")
        safe_member_path(cid)
        comp = _load_json(root / "components" / cid / "component.json")
        sources = comp.get("sources") if isinstance(comp, dict) else None
        for name in sources if isinstance(sources, list) else []:
            p = root / "components" / cid / safe_member_path(str(name))
            if p.is_symlink() or not p.is_file():
                raise PreservationError(f"{cid}: source {name!r} is not a file in the package")


def read_descriptor(package_dir: Path) -> dict:
    """Describe an installed package or synthetic component. Raises PreservationError if it is invalid.

    Returns {"id", "version", "source_digest", "components": {cid: {"version", "digest",
    "dependencies", "controls": {name: control}}}}. A real L0.1 package is checked in full by
    L0.1's own `check_package` (manifests, presets, digests, test scenes) and `source_digest` is
    its package digest. A folder without aether-package.json is a synthetic test component
    (`component.json` with id, version, controls {name: {min, max}}), with no digests.
    """
    d = Path(package_dir)
    if _is_extension(d):
        return _read_extension(d)
    if not (d / "aether-package.json").is_file():
        data = _load_json(d / "component.json")
        try:
            comp = {"version": data["version"], "digest": None, "dependencies": [], "controls": dict(data.get("controls", {}))}
            return {"id": data["id"], "version": data["version"], "source_digest": None, "components": {data["id"]: comp}}
        except (KeyError, TypeError, ValueError, AttributeError) as e:
            raise PreservationError(f"invalid component.json in {d}: {e}") from None
    _guard_package_paths(d)
    lib = trusted_lib()
    try:
        pkg = lib.check_package(d)
        comps = {cid: {"version": m["version"], "digest": m["digest"],
                       "dependencies": [x["id"] for x in m["dependencies"]],
                       "controls": {c["name"]: c for c in m["controls"]}} for cid, m in pkg.components.items()}
        return {"id": pkg.manifest["id"], "version": pkg.manifest["version"],
                "source_digest": lib.package_digest(d), "components": comps}
    except Exception as e:  # untrusted data: any failure of the checker is a refusal
        raise PreservationError(f"invalid package in {d}: {e}") from None


def _read_extension(d: Path) -> dict:
    """Describe an L0.5 extension folder on its own: manifest, extension digest and component digests.

    L0.1's checks that need the base package (kinds, presets, test scenes, the required package
    digest) run in `_load_pinned`, with every pinned package and extension loaded together.
    """
    _guard_package_paths(d, EXTENSION_FILE)
    lib = trusted_lib()
    try:
        lib.reject_extension_links(d)
        x = lib.load_json(d / EXTENSION_FILE)
        if x.get("format") != "aether.extension/0.1":
            raise ValueError("format must be aether.extension/0.1")
        lib.load_json(d / lib.PRESETS_FILE)
        comps = {}
        for cid in x["components"]:
            m = lib.load_json(d / "components" / cid / "component.json")
            if m.get("id") != cid or m.get("digest") != lib.component_digest(d / "components" / cid, m):
                raise ValueError(f"component {cid} does not match its digest")
            comps[cid] = {"version": m["version"], "digest": m["digest"],
                          "dependencies": [x["id"] for x in m["dependencies"]],
                          "controls": {c["name"]: c for c in m["controls"]}}
        return {"id": x["id"], "version": x["version"], "source_digest": lib.extension_digest(d),
                "components": comps, "requires": x["requires"]}
    except Exception as e:  # untrusted data: any failure is a refusal
        raise PreservationError(f"invalid extension in {d}: {e}") from None


def _extension_files(folder: Path) -> list[Path]:
    """The files `extension_digest` covers: manifest, presets and listed component folders.

    ponytail: mirrors L0.1's extension_digest listing; L0.1 has no extension_files() to reuse.
    """
    x = _load_json(folder / EXTENSION_FILE)
    files = [folder / EXTENSION_FILE, folder / "presets.json"]
    for cid in x["components"]:
        files += sorted(p for p in (folder / "components" / cid).rglob("*") if p.is_file() and not p.name.startswith("."))
    return files


def _descriptor_problems(desc: dict, dep: dict) -> list[str]:
    """Differences between a package as found and the pin recorded for it."""
    ref = f"{dep.get('id')}@{dep.get('version')}"
    if (desc["id"], desc["version"]) != (dep.get("id"), dep.get("version")):
        return [f"{ref}: package describes itself as {desc['id']}@{desc['version']}"]
    problems = []
    if dep.get("source_digest") != desc["source_digest"]:
        problems.append(f"{ref}: package digest {desc['source_digest']} is not the pinned {dep.get('source_digest')}")
    pinned = dep.get("components", {})
    if not isinstance(pinned, dict):
        return problems + [f"{ref}: components must be an object"]
    for cid, want in pinned.items():
        comp = desc["components"].get(cid)
        if comp is None or _ref(cid, comp) != want:
            problems.append(f"{ref}: component {want} is not in the package")
    return problems


def _pins_component(dep: dict, cid, version) -> bool:
    comps = dep.get("components")
    return isinstance(comps, dict) and any(isinstance(r, str) and r.split(" ")[0] == f"{cid}@{version}"
                                           for r in comps.values())


def _aether_project(project: Path):
    p = Path(project) / "project.json"
    if not p.is_file():
        return None
    data = _load_json(p)
    return data if isinstance(data, dict) and data.get("format") == "aether.project/0.1" else None


def _closure(desc: dict, project: Path, pinned: dict | None = None) -> dict:
    """Pins for the project's components in this package plus their transitive dependencies.

    Without an L0.1 project naming this package or extension, every component is pinned.
    `pinned` holds the components of every pinned package and extension ({cid: component}):
    a dependency can cross from an extension into its package, so the walk follows all of them
    and keeps only this descriptor's components.
    """
    comps, proj = desc["components"], _aether_project(project)
    library = (proj or {}).get("library") or {}
    exts = library.get("extensions") if isinstance(library.get("extensions"), dict) else {}
    if proj is None or (library.get("package") != desc["id"] and desc["id"] not in exts):
        return {cid: _ref(cid, comps[cid]) for cid in sorted(comps)}
    every = {**(pinned or {}), **comps}
    want = {str(i.get("component", "")).partition("@")[0] for i in proj.get("instances", [])} & set(every)
    stack = list(want)
    while stack:
        for dep in every[stack.pop()]["dependencies"]:
            if dep not in want and dep in every:
                want.add(dep)
                stack.append(dep)
    return {cid: _ref(cid, comps[cid]) for cid in sorted(want & set(comps))}


def _load_pinned(package_dirs: dict, base_id: str):
    """L0.1's Package for the pinned package plus every pinned extension, dependencies first.

    Each extension is a cached folder passed to L0.1's loader by path, so a required extension
    must itself be pinned: nothing is looked up in the library checkout or another version.
    """
    exts = {i: Path(d) for i, d in package_dirs.items() if _is_extension(d)}
    if base_id not in package_dirs or _is_extension(package_dirs[base_id]):
        raise PreservationError(f"package {base_id!r} is not pinned in lock.json")
    order = []

    def visit(eid, chain):
        if eid in order:
            return
        if eid in chain:
            raise PreservationError(f"extension cycle at {eid}")
        req = _load_json(exts[eid] / EXTENSION_FILE).get("requires") or {}
        for dep in req.get("extensions") or []:
            if not isinstance(dep, dict) or dep.get("id") not in exts:
                raise PreservationError(f"{eid} requires extension {dep}, which lock.json does not pin")
            visit(dep["id"], chain + (eid,))
        order.append(eid)

    for eid in sorted(exts):
        visit(eid, ())
    lib = trusted_lib()
    if not exts:
        return lib.Package(package_dirs[base_id])
    return lib.check_package(package_dirs[base_id], [exts[e] for e in order])


# ---------------------------------------------------------------- connected projects (Director)

def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_director(root: str):
    """`director.connected` from an explicitly supplied, already installed Aether checkout.

    Returns (module, identity). The checkout must be a clean git work tree for `director/` and
    `engine/base.metal`; identity binds its commit, the bytes of every Director module that was
    imported and the base.metal hash. No bytecode is written into the checkout.
    """
    base = Path(root)
    folder = base / "director"
    if not (folder / "connected.py").is_file() or not (base / "engine" / "base.metal").is_file():
        raise PreservationError(f"{root} is not an installed Aether checkout with director/connected.py")

    # The caller may itself be running from a git hook for a different repository.
    env = os.environ.copy()
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"):
        env.pop(key, None)

    def git(*args):
        try:
            r = subprocess.run(["git", "--no-optional-locks", "-C", root, *args],
                               capture_output=True, text=True, env=env)
        except OSError as e:
            raise PreservationError(f"cannot run git for Director at {root}: {e}") from None
        if r.returncode:
            raise PreservationError(f"Director at {root} is not a readable git checkout")
        return r.stdout.strip()

    if Path(git("rev-parse", "--show-toplevel")).resolve() != base:
        raise PreservationError(f"Director at {root} must be the root of its git checkout")
    commit = git("rev-parse", "HEAD")
    if git("status", "--porcelain", "--untracked-files=all", "--", "director", "engine/base.metal"):
        raise PreservationError(f"Director at {root} has local changes; use a clean checkout of the pinned engine")
    # Check the worktree on every operation. A checkout can switch commits while
    # a long-lived caller still has the previous Director modules in sys.modules.
    name = "aether_trusted_director_" + _sha_bytes(root.encode())[:16] + "_" + commit
    spec = importlib.machinery.ModuleSpec(name, None, is_package=True)
    spec.submodule_search_locations = [str(folder)]
    sys.modules[name] = importlib.util.module_from_spec(spec)
    # -B alone still reads timestamp-valid bytecode. Use an empty cache for
    # this import so the code we run comes from the source files we hash.
    with tempfile.TemporaryDirectory() as empty_cache:
        prefix, no_write = sys.pycache_prefix, sys.dont_write_bytecode
        try:
            sys.pycache_prefix, sys.dont_write_bytecode = empty_cache, True
            module = importlib.import_module(name + ".connected")
        except Exception as e:
            raise PreservationError(f"cannot load Director from {root}: {e}") from None
        finally:
            sys.pycache_prefix, sys.dont_write_bytecode = prefix, no_write
    files = sorted(Path(m.__file__) for k, m in list(sys.modules.items())
                   if k.startswith(name + ".") and getattr(m, "__file__", None))
    if any(folder.resolve() not in f.resolve().parents for f in files):
        raise PreservationError("Director imported a module from outside its checkout")
    identity = {"commit": commit,
                "director_sha256": _sha_bytes("".join(f"{f.name}\0{sha256_file(f)}\n" for f in files).encode()),
                "base_metal_sha256": sha256_file(base / "engine" / "base.metal")}
    return module, identity


def _director(director, *untrusted) -> tuple:
    """Load the trusted Director, refusing one that lives inside a cache, project or archive staging."""
    root = Path(director).resolve()
    for p in untrusted:
        p = Path(p).resolve()
        if root == p or p in root.parents:
            raise PreservationError(f"Director {root} must not be inside {p}")
    return _load_director(str(root))


def _valid_width(width) -> bool:
    return type(width) is int and 0 < width <= 16384


def _world(proj: dict, pkg, director, width, seeks=False):
    """Recompute the Director world from project.json and the pinned packages. Returns (result, binding).

    Nothing archived is trusted: the world is never read from a file, it is rebuilt by the
    installed Director against the pinned cache. The binding records the engine identity, the
    world's only external input (render width) and the recomputed world's digest.
    """
    if not _valid_width(width):
        raise PreservationError(f"invalid Director width: {width!r}")
    connected, identity = director
    engine = proj.get("engine") if isinstance(proj.get("engine"), dict) else {}
    if engine.get("commit") != identity["commit"]:
        raise PreservationError(f"project engine commit {engine.get('commit')} is not the Director's {identity['commit']}")
    if (pkg.manifest.get("engine") or {}).get("base_metal_sha256") != identity["base_metal_sha256"]:
        raise PreservationError("Director engine/base.metal differs from the package's base_metal_sha256")
    try:
        result = connected.prepare(proj, trusted_lib(), pkg, width, verify_seeks=seeks)
    except Exception as e:
        raise PreservationError(f"project.json: Director refused: {e}") from None
    binding = {"engine": identity, "width": width,
               "project_sha256": _sha_bytes(_canonical(proj)),
               "world_sha256": _sha_bytes(_canonical(result["schedule"]["world"]))}
    return result, binding


def _all_components(descs) -> dict:
    return {cid: c for desc in descs for cid, c in desc["components"].items()}


def _project_errors(project: Path, package_dirs: dict, director=None, bound=None) -> list[str]:
    """Compose an L0.1 project against its pinned package and extensions with L0.1's reference composition.

    This checks the project's own library pin, extension pins, versions, presets, ranges and
    attachments. Pinned extensions are checked together with their package even without a project.
    A connected project is composed only through the trusted Director (`director`, from `_director`)
    and must match the lock's Director binding (`bound`). Nothing renders.
    """
    proj = _aether_project(project)
    exts = [d for d in package_dirs.values() if _is_extension(d)]
    if bound is not None and proj is None:
        return ["lock.json: Director binding requires an aether.project/0.1 project"]
    if proj is not None:
        # Older composers ignore the connected timeline and would verify a different film.
        if "connected" in proj and director is None:
            return ["project.json: connected projects require a Director world (pass a trusted director)"]
        if "connected" in proj and not isinstance(bound, dict):
            return ["lock.json: connected project has no Director binding; pin it with a trusted director"]
        if "connected" not in proj and bound is not None:
            return ["lock.json: Director binding on a project without connected"]
        base = (proj.get("library") or {}).get("package")
    elif exts:
        base = ((_load_json(Path(exts[0]) / EXTENSION_FILE).get("requires") or {}).get("package") or {}).get("id")
    else:
        return []
    try:
        pkg = _load_pinned(package_dirs, base)
        if proj is not None and "connected" in proj:
            found = _world(proj, pkg, director, bound.get("width"))[1]
            return [f"lock.json: Director {k} {bound.get(k)} is not the recomputed {found[k]}"
                    for k in sorted(found) if bound.get(k) != found[k]] + (
                ["lock.json: unexpected Director binding keys"] if set(bound) != set(found) else [])
        if proj is not None:
            trusted_lib().compose(proj, pkg)
    except PreservationError as e:
        return [str(e)]
    except Exception as e:
        return [f"project.json: {e}"]
    return []


def compose_project(project: Path, cache: Path, director: Path | None = None) -> dict:
    """Recompose a verified L0.1 project from its pinned cache entries only. Nothing renders.

    Returns L0.1's compose() result: "metal", "sound" (the sound plan), "controls" and "lock".
    A connected project needs `director` and returns Director's prepare() result, which adds
    "schedule" (with seek probes), "events", "omitted" and "world".
    Refuses unless verify() is ok, so it never falls back to another installed version.
    """
    report = verify(project, cache, director)
    if not report["ok"]:
        raise PreservationError(f"project does not verify: missing={report['missing']} "
                                f"altered={report['altered']} invalid={report['invalid']}")
    proj = _aether_project(project)
    if proj is None:
        raise PreservationError("project.json is not an aether.project/0.1 project")
    pkg = _load_pinned({r["id"]: Path(r["path"]) for r in report["resolved"]}, proj["library"]["package"])
    if "connected" in proj:
        width = _load_json(Path(project) / "lock.json")["director"]["width"]
        return _world(proj, pkg, _director(director, project, cache), width, seeks=True)[0]
    return trusted_lib().compose(proj, pkg)


def install_package(source: Path, cache: Path) -> str:
    """Install a checked L0.1 package or L0.5 extension folder into cache/<id>/<version>/. Returns "id@version".

    Copies the package files only (never studies/, fixtures/, tests/ or tools/; for an extension
    only its manifest, presets and listed components) and refuses to replace a cached version
    that holds different content. An extension is checked against its package when it is pinned.
    """
    source = Path(source)
    desc = read_descriptor(source)
    if desc["source_digest"] is None:
        raise PreservationError(f"{source} is not an L0.1 package")
    dst = _component_dir(cache, desc["id"], desc["version"])
    files = _extension_files(source) if _is_extension(source) else trusted_lib().package_files(source)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "pkg"
        for f in files:
            target = stage / f.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, target)
        if read_descriptor(stage)["source_digest"] != desc["source_digest"]:
            raise PreservationError(f"package files of {source} do not reproduce its digest")
        if dst.exists():
            if tree_sha256(dst) != tree_sha256(stage):
                raise PreservationError(f"cache already holds a different {desc['id']}@{desc['version']}")
        else:
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(stage, dst)
    return f"{desc['id']}@{desc['version']}"


# ---------------------------------------------------------------- hashing

def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def tree_sha256(root: Path) -> str:
    """Content hash of a directory: sorted relative paths and file hashes. Symlinks are refused.

    This is an archive integrity hash, not L0.1's source digest.
    """
    root = Path(root)
    h = hashlib.sha256()
    for rel, full in _walk_files(root):
        h.update(rel.encode("utf-8") + b"\0" + sha256_file(full).encode() + b"\n")
    return h.hexdigest()


def _walk_files(root: Path):
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            p = Path(dirpath) / name
            if p.is_symlink():
                raise PreservationError(f"symlink not allowed: {p}")
        for name in filenames:
            p = Path(dirpath) / name
            out.append((p.relative_to(root).as_posix(), p))
    return sorted(out)


# ---------------------------------------------------------------- validation helpers

def _check_ref(component_id: str, version: str) -> None:
    if not isinstance(component_id, str) or not _ID_RE.fullmatch(component_id):
        raise PreservationError(f"invalid component id: {component_id!r}")
    if not isinstance(version, str) or not _VERSION_RE.fullmatch(version) or version in (".", ".."):
        raise PreservationError(f"invalid version: {version!r}")


def safe_member_path(name: str) -> PurePosixPath:
    """Validate an archive member name. Returns a relative path or raises."""
    if not name or "\0" in name or "\\" in name or name.startswith("/"):
        raise PreservationError(f"unsafe path: {name!r}")
    if re.match(r"^[A-Za-z]:", name):
        raise PreservationError(f"unsafe path: {name!r}")
    # Check raw segments: PurePosixPath silently drops "" and "." segments.
    if any(part in ("", ".", "..") for part in name.split("/")):
        raise PreservationError(f"unsafe path: {name!r}")
    return PurePosixPath(name)


def _component_dir(cache: Path, component_id: str, version: str) -> Path:
    _check_ref(component_id, version)
    path = Path(cache) / component_id / version
    if path.parent.is_symlink() or path.is_symlink():
        raise PreservationError(f"unexpected cache symlink for {component_id}@{version}")
    return path


def _reject_constant(c):
    raise ValueError(f"non-finite number {c}")


def _load_json(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text("utf-8"), parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError) as e:
        raise PreservationError(f"invalid JSON in {Path(path).name}: {e}") from None


def _write_json(path: Path, data) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", "utf-8")


# ---------------------------------------------------------------- pinning

def pin(project: Path, cache: Path, refs: list[tuple[str, str]], external: list[dict] | None = None,
        director: Path | None = None, width: int = 960) -> dict:
    """Pin exact package versions from the cache into project/lock.json.

    Each pin records the content hash, L0.1's package digest and every component the project
    uses with its transitive dependencies. An L0.1 project.json must compose against the pins.
    A connected project needs `director`, an installed Aether checkout at the project's engine
    commit; the lock then also binds its engine identity, `width` and the recomputed world digest.
    """
    descs, dirs = {}, {}
    for cid, ver in refs:
        if cid in dirs:
            raise PreservationError(f"duplicate dependency: {cid}")
        d = _component_dir(cache, cid, ver)
        if not d.is_dir():
            raise PreservationError(f"not installed: {cid}@{ver}")
        desc = read_descriptor(d)
        if (desc["id"], desc["version"]) != (cid, ver):
            raise PreservationError(f"descriptor mismatch in {d}: {desc['id']}@{desc['version']}")
        descs[cid], dirs[cid] = desc, d
    every = _all_components(descs.values())
    proj, bound, trusted = _aether_project(project), None, None
    if proj is not None and "connected" in proj and director is not None:
        trusted = _director(director, project, cache)
        try:
            pkg = _load_pinned(dirs, (proj.get("library") or {}).get("package"))
        except PreservationError as e:
            raise PreservationError(f"project does not compose against its pins: {e}") from None
        bound = _world(proj, pkg, trusted, width)[1]
    deps = []
    for cid, desc in descs.items():
        d = dirs[cid]
        entry = {"id": cid, "version": desc["version"], "content_sha256": tree_sha256(d),
                 "components": _closure(desc, project, every)}
        if desc["source_digest"]:
            entry["source_digest"] = desc["source_digest"]
        deps.append(entry)
    errors = _project_errors(project, dirs, trusted, bound)
    if errors:
        raise PreservationError(f"project does not compose against its pins: {errors}")
    lock = {"dependencies": sorted(deps, key=lambda x: x["id"]), "external": list(external or [])}
    if bound is not None:
        lock["director"] = bound
    _write_json(Path(project) / "lock.json", lock)
    return lock


def upgrade(project: Path, cache: Path, component_id: str, new_version: str) -> dict:
    """Move one project's pin of one package to another installed version. Other projects are untouched.

    For an L0.1 project this is a project edit: instance versions and the project's library pin
    in project.json move to the new package, through L0.1's own lock.
    """
    lock = _load_json(Path(project) / "lock.json")
    refs = [(d["id"], new_version if d["id"] == component_id else d["version"]) for d in lock["dependencies"]]
    if component_id not in {d["id"] for d in lock["dependencies"]}:
        raise PreservationError(f"{component_id} is not a dependency of {project}")
    proj, d = _aether_project(project), _component_dir(cache, component_id, new_version)
    if proj is not None and (proj.get("library") or {}).get("package") == component_id and d.is_dir():
        comps = read_descriptor(d)["components"]
        for inst in proj.get("instances", []):
            cid = str(inst.get("component", "")).partition("@")[0]
            if cid in comps:
                inst["component"] = f"{cid}@{comps[cid]['version']}"
        lib = trusted_lib()
        try:
            proj["library"] = lib.compose(proj, lib.Package(d), pinned=False)["lock"]
        except Exception as e:
            raise PreservationError(f"project cannot move to {component_id}@{new_version}: {e}") from None
        # Validate the complete new pair before touching either existing file.
        with tempfile.TemporaryDirectory(dir=Path(project).parent) as tmp:
            pending = Path(tmp)
            _write_json(pending / "project.json", proj)
            result = pin(pending, cache, refs, lock.get("external"))
            dest = Path(project) / "project.json"
            before = dest.read_bytes()
            (pending / "project.json").replace(dest)
            try:
                (pending / "lock.json").replace(Path(project) / "lock.json")
            except OSError:
                dest.write_bytes(before)
                raise
            return result
    return pin(project, cache, refs, lock.get("external"))


# ---------------------------------------------------------------- verification

def verify(project: Path, cache: Path, director: Path | None = None) -> dict:
    """Check every pinned dependency against the cache without substituting anything.

    Returns {"ok", "resolved", "missing", "altered", "invalid", "external"}. "altered" covers
    content and digest mismatches; "invalid" lists project.json composition errors. Run this before rendering.
    A connected project is checked only with `director` (see `pin`); its world is recomputed, never read.
    """
    lock = _load_json(Path(project) / "lock.json")
    report = {"resolved": [], "missing": [], "altered": [], "invalid": [], "external": list(lock.get("external", []))}
    found = {}  # ref -> (dep, dir, descriptor or None)
    for dep in lock["dependencies"]:
        d = _component_dir(cache, dep["id"], dep["version"])
        ref = f"{dep['id']}@{dep['version']}"
        if not d.is_dir():
            report["missing"].append(ref)
            continue
        try:
            found[ref] = (dep, d, read_descriptor(d))
        except PreservationError:
            found[ref] = (dep, d, None)
    # A missing or unreadable extension can be the only path to another package's
    # components. Check individual pins regardless, but only walk a complete graph.
    complete = not report["missing"] and all(desc is not None for _, _, desc in found.values())
    every = _all_components(desc for _, _, desc in found.values()) if complete else {}
    for ref, (dep, d, desc) in found.items():
        try:
            same = (desc is not None and tree_sha256(d) == dep["content_sha256"] and not _descriptor_problems(desc, dep)
                    and (not complete or dep.get("components") == _closure(desc, project, every)))
        except PreservationError:
            same = False
        if not same:
            report["altered"].append(ref)
        else:
            report["resolved"].append({**dep, "path": str(d)})
    if not report["missing"] and not report["altered"]:
        try:
            trusted = (_director(director, project, cache)
                       if director is not None and lock.get("director") is not None else None)
        except PreservationError as e:
            report["invalid"] = [str(e)]
        else:
            report["invalid"] = _project_errors(project, {r["id"]: Path(r["path"]) for r in report["resolved"]},
                                                trusted, lock.get("director"))
    report["ok"] = not report["missing"] and not report["altered"] and not report["invalid"]
    return report


# ---------------------------------------------------------------- archive

def pack(project: Path, cache: Path, out: Path, director: Path | None = None) -> str:
    """Write a portable, deterministic zip of the project and its pinned dependencies.

    Refuses to pack if any pin does not verify. Returns the archive's sha256. No Director world
    is archived; a connected project's lock carries only its Director binding.
    """
    project, out = Path(project), Path(out)
    report = verify(project, cache, director)
    if not report["ok"]:
        raise PreservationError(f"cannot pack, missing={report['missing']} altered={report['altered']} invalid={report['invalid']}")
    files = {}  # archive name -> source path
    for rel, full in _walk_files(project):
        files[f"project/{rel}"] = full
    for dep in report["resolved"]:
        base = Path(dep["path"])
        for rel, full in _walk_files(base):
            files[f"deps/{dep['id']}/{dep['version']}/{rel}"] = full
    manifest = {
        "schema": ARCHIVE_SCHEMA,
        "files": {name: sha256_file(p) for name, p in sorted(files.items())},
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in [("archive.json", json.dumps(manifest, indent=2, sort_keys=True).encode())] + [
            (n, Path(p).read_bytes()) for n, p in sorted(files.items())
        ]:
            info = zipfile.ZipInfo(name, _ZIP_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            z.writestr(info, data)
    return sha256_file(out)


def _read_untrusted_zip(archive: Path, dest: Path) -> dict:
    """Validate every entry, then extract regular files under dest. Returns archive.json."""
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        infos_dir = {i.filename.rstrip("/").casefold(): i.is_dir() for i in infos}
        if len(infos) > MAX_ENTRIES:
            raise PreservationError("too many entries")
        seen, names, total = set(), set(), 0
        for i in infos:
            p = safe_member_path(i.filename.rstrip("/") if i.is_dir() else i.filename)
            key = p.as_posix().casefold()
            if key in seen:
                raise PreservationError(f"duplicate entry: {i.filename!r}")
            seen.add(key)
            names.add(key)
            mode = i.external_attr >> 16
            if stat.S_IFMT(mode) and not (stat.S_ISREG(mode) or stat.S_ISDIR(mode)):
                raise PreservationError(f"not a regular file: {i.filename!r}")
            if i.flag_bits & 0x1:
                raise PreservationError(f"encrypted entry: {i.filename!r}")
            if i.file_size > MAX_FILE_BYTES:
                raise PreservationError(f"entry too large: {i.filename!r}")
            total += i.file_size
            if total > MAX_TOTAL_BYTES:
                raise PreservationError("archive too large")
        for key in names:  # a file may not also be a directory prefix of another entry
            parts = key.split("/")
            if any("/".join(parts[:n]) in names and not infos_dir.get("/".join(parts[:n]))
                   for n in range(1, len(parts))):
                raise PreservationError(f"file/directory collision at {key!r}")
        if "archive.json" not in {i.filename for i in infos}:
            raise PreservationError("archive.json missing")
        for i in infos:
            if i.is_dir():
                continue
            target = dest / safe_member_path(i.filename)
            target.parent.mkdir(parents=True, exist_ok=True)
            with z.open(i) as src, open(target, "xb") as dst:
                # Bounded copy: never trust the declared size.
                remaining = i.file_size
                while chunk := src.read(min(1 << 20, remaining + 1)):
                    remaining -= len(chunk)
                    if remaining < 0:
                        raise PreservationError(f"entry exceeds declared size: {i.filename!r}")
                    dst.write(chunk)
    manifest = _load_json(dest / "archive.json")
    if not isinstance(manifest, dict) or manifest.get("schema") != ARCHIVE_SCHEMA or not isinstance(manifest.get("files"), dict):
        raise PreservationError("unsupported archive.json")
    return manifest


def _staged_problems(src: Path, dep: dict) -> list[str]:
    try:
        return [f"deps/{p}" for p in _descriptor_problems(read_descriptor(src), dep)]
    except PreservationError as e:
        return [f"deps/{dep['id']}@{dep['version']}: {e}"]


def restore(archive: Path, project_dest: Path, cache: Path, expected_sha256: str | None = None,
            director: Path | None = None) -> dict:
    """Restore a project and install its pinned dependencies into the cache.

    Never overwrites a cached version: if the cache already holds the same id@version with
    different content, it is reported as altered and left alone. Returns a verify()-style
    report plus "archive_sha256", "tampered" (archive entries not matching archive.json or
    the lock) and "unlisted" (archive entries the manifest does not name).
    """
    archive, project_dest, cache = Path(archive), Path(project_dest), Path(cache)
    digest = sha256_file(archive)
    if expected_sha256 is not None and digest != expected_sha256:
        raise PreservationError(f"archive sha256 {digest} != expected {expected_sha256}")
    if project_dest.exists() and any(project_dest.iterdir()):
        raise PreservationError(f"destination not empty: {project_dest}")

    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp) / "x"
        stage.mkdir()
        manifest = _read_untrusted_zip(archive, stage)
        tampered, unlisted = [], []
        on_disk = {rel for rel, _ in _walk_files(stage)} - {"archive.json"}
        for name, sha in manifest["files"].items():
            safe_member_path(name)
            p = stage / name
            if name not in on_disk:
                tampered.append(f"{name}: listed but absent")
            elif not isinstance(sha, str) or sha256_file(p) != sha:
                tampered.append(f"{name}: content does not match archive.json")
        unlisted = sorted(on_disk - set(manifest["files"]))
        # An unlisted entry could inject project files: treat it as tampering, restore nothing.
        tampered += [f"{n}: not listed in archive.json" for n in unlisted]

        lock_path = stage / "project" / "lock.json"
        if not lock_path.is_file():
            raise PreservationError("project/lock.json missing from archive")
        lock = _load_json(lock_path)
        if not isinstance(lock, dict) or not isinstance(lock.get("dependencies"), list):
            raise PreservationError("invalid archive dependency lock")
        if director is not None and lock.get("director") is not None:
            _director(director, cache, project_dest, stage)  # before writing either destination
        seen_ids = set()
        for dep in lock.get("dependencies", []):
            if not isinstance(dep, dict):
                raise PreservationError("invalid dependency entry")
            _check_ref(dep.get("id"), dep.get("version"))
            if dep["id"] in seen_ids:
                raise PreservationError(f"duplicate dependency: {dep['id']}")
            seen_ids.add(dep["id"])
            if not _SHA_RE.fullmatch(str(dep.get("content_sha256", ""))):
                raise PreservationError(f"invalid content_sha256 for {dep.get('id')}")

        installed, cache_conflicts, archive_missing, to_install = [], [], [], []
        for dep in lock["dependencies"]:
            ref = f"{dep['id']}@{dep['version']}"
            src = stage / "deps" / dep["id"] / dep["version"]
            if not src.is_dir():
                archive_missing.append(ref)
            elif tree_sha256(src) != dep["content_sha256"]:
                tampered.append(f"deps/{ref}: content does not match lock.json")
            elif problems := _staged_problems(src, dep):
                tampered += problems  # hashes agree but the package fails L0.1's own checks
            else:
                dst = _component_dir(cache, dep["id"], dep["version"])
                if not dst.exists():
                    to_install.append((src, dst, ref))
                elif tree_sha256(dst) != dep["content_sha256"]:
                    cache_conflicts.append(ref)

        # Check the whole project in staging before writing either destination.
        if not (tampered or archive_missing or cache_conflicts):
            staged = verify(stage / "project", stage / "deps", director)
            if not staged["ok"]:
                tampered.extend(staged["invalid"] or ["component closure mismatch"])
        if not (tampered or archive_missing or cache_conflicts):
            if expected_sha256 is None and any((src / "aether-package.json").exists() or _is_extension(src)
                                               for src, _, _ in to_install):
                raise PreservationError("installing archived packages requires a trusted expected_sha256")
            for src, dst, ref in to_install:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copytree(src, dst)
                installed.append(ref)
            project_dest.mkdir(parents=True, exist_ok=True)
            shutil.copytree(stage / "project", project_dest, dirs_exist_ok=True)

    if tampered or archive_missing or cache_conflicts:
        # Restore nothing from a tampered archive; still say what is wrong.
        return {"ok": False, "archive_sha256": digest, "tampered": tampered, "unlisted": unlisted,
                "installed": installed, "resolved": [], "missing": archive_missing, "altered": cache_conflicts,
                "invalid": [],
                "external": list(lock.get("external", []))}
    report = verify(project_dest, cache, director)
    report.update(archive_sha256=digest, tampered=tampered, unlisted=unlisted, installed=installed)
    report["ok"] = report["ok"] and not unlisted
    return report


# ---------------------------------------------------------------- preset exchange (data only)

def _canonical(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def export_preset(project: Path, preset_name: str, author: str, permissions: dict,
                  capabilities: list[str], out: Path) -> dict:
    """Write a single-JSON exchange bundle for one preset of a project."""
    _check_ref(preset_name, "1")
    preset = _load_json(Path(project) / "presets" / f"{preset_name}.json")
    lock = _load_json(Path(project) / "lock.json")
    if not isinstance(preset, dict) or not {"component", "component_version", "values"} <= preset.keys():
        raise PreservationError("invalid preset")
    cid, ver = preset["component"], preset["component_version"]
    dep = next((d for d in lock["dependencies"] if _pins_component(d, cid, ver)), None)
    if dep is None:
        raise PreservationError("preset component is not pinned at that version in this project")
    # Require the package pin and only the one component the preset sets.
    dep = {**dep, "components": {k: v for k, v in dep["components"].items() if k == cid}}
    payload = {
        "provenance": {"author": author, "preset": preset_name},
        "permissions": permissions,
        "requires": {"components": [dep], "capabilities": sorted(capabilities)},
        "preset": preset,
    }
    bundle = {"format": EXCHANGE_FORMAT, "schema": EXCHANGE_SCHEMA, "payload": payload,
              "payload_sha256": hashlib.sha256(_canonical(payload)).hexdigest()}
    _write_json(out, bundle)
    return bundle


def preview_import(bundle_path: Path, cache: Path, capabilities: set[str]) -> dict:
    """Read an untrusted bundle and report what importing it would mean. Writes nothing.

    Returns {"provenance", "permissions", "requires", "values", "blocking": [...], "notes": [...]}.
    Import is allowed only when "blocking" is empty.
    """
    return _inspect_bundle(bundle_path, cache, capabilities)[0]


def _inspect_bundle(bundle_path, cache, capabilities):
    blocking, notes = [], ["provenance is self-declared and unsigned"]
    with Path(bundle_path).open("rb") as src:
        raw = src.read(MAX_BUNDLE_BYTES + 1)
    if len(raw) > MAX_BUNDLE_BYTES:
        raise PreservationError("bundle too large")
    try:
        bundle = json.loads(raw.decode("utf-8"), parse_constant=_reject_constant)
    except (UnicodeDecodeError, ValueError) as e:
        raise PreservationError(f"bundle is not JSON: {e}") from None
    if not isinstance(bundle, dict) or bundle.get("format") != EXCHANGE_FORMAT or bundle.get("schema") != EXCHANGE_SCHEMA:
        raise PreservationError("not a supported preset exchange bundle")
    if set(bundle) != {"format", "schema", "payload", "payload_sha256"}:
        raise PreservationError(f"unexpected top-level keys: {sorted(set(bundle) - {'format', 'schema', 'payload', 'payload_sha256'})}")
    payload = bundle["payload"]
    if not isinstance(payload, dict) or set(payload) != {"provenance", "permissions", "requires", "preset"}:
        raise PreservationError("payload must have exactly provenance, permissions, requires, preset")
    if hashlib.sha256(_canonical(payload)).hexdigest() != bundle["payload_sha256"]:
        blocking.append("payload does not match payload_sha256 (altered in transit)")

    perms = payload["permissions"] if isinstance(payload["permissions"], dict) else {}
    if perms.get("reuse") is not True:
        blocking.append("author has not granted reuse")

    req = payload["requires"] if isinstance(payload["requires"], dict) else {}
    comps = req.get("components") or []
    preset = payload["preset"] if isinstance(payload["preset"], dict) else {}
    if not isinstance(comps, list) or len(comps) != 1 or not isinstance(comps[0], dict):
        raise PreservationError("a data-only preset must require exactly one component")
    dep = comps[0]
    _check_ref(dep.get("id"), dep.get("version"))
    cid, ver = preset.get("component"), preset.get("component_version")
    if not _pins_component(dep, cid, ver):
        blocking.append("preset component does not match its requirement")

    controls = {}
    d = _component_dir(cache, dep["id"], dep["version"])
    if not d.is_dir():
        blocking.append(f"unknown or not installed: {dep['id']}@{dep['version']} (install it separately; no substitute is used)")
    elif tree_sha256(d) != dep.get("content_sha256"):
        blocking.append(f"installed {dep['id']}@{dep['version']} differs from the one the preset was made with")
    else:
        desc = read_descriptor(d)
        problems = _descriptor_problems(desc, dep)
        blocking += problems
        comp = desc["components"].get(cid) if isinstance(cid, str) else None
        if not problems and comp is not None and comp["version"] == ver:
            controls = comp["controls"]

    missing_caps = sorted(set(req.get("capabilities") or []) - set(capabilities))
    if missing_caps:
        blocking.append(f"missing capabilities: {missing_caps}")

    allowed_preset_keys = {"name", "component", "component_version", "values"}
    extra = set(preset) - allowed_preset_keys
    if extra:
        blocking.append(f"preset has non-data fields: {sorted(extra)}")
    values = preset.get("values")
    if not isinstance(values, dict):
        blocking.append("preset values must be an object")
        values = {}
    for k, v in values.items():
        if k not in controls:
            blocking.append(f"unknown control: {k}")
            continue
        c = controls.get(k, {})
        if "type" in c:  # an L0.1 control: its own type and range rules (float3 lists, enums, ints)
            lib = trusted_lib()
            try:
                lib.check_value(c, v, "preset")
            except lib.Invalid as e:
                blocking.append(str(e))
            continue
        if isinstance(v, bool) or not isinstance(v, (int, float, str)) or (isinstance(v, float) and not math.isfinite(v)):
            blocking.append(f"control {k} must be a number or string")
            continue
        if isinstance(v, (int, float)) and (v < c.get("min", v) or v > c.get("max", v)):
            blocking.append(f"control {k}={v} outside [{c.get('min')}, {c.get('max')}]")
    return {"provenance": payload["provenance"], "permissions": perms, "requires": req,
            "values": values, "blocking": blocking, "notes": notes}, bundle


def import_preset(bundle_path: Path, project: Path, cache: Path, capabilities: set[str], accept: bool) -> dict:
    """Import a previewed preset into project/presets only on explicit opt-in. Never executes anything."""
    preview, bundle = _inspect_bundle(bundle_path, cache, capabilities)
    if not accept:
        raise PreservationError("import requires explicit acceptance after preview")
    if preview["blocking"]:
        raise PreservationError(f"import blocked: {preview['blocking']}")
    preset = bundle["payload"]["preset"]
    name = preset.get("name") or bundle["payload"]["provenance"].get("preset")
    _check_ref(name, "1")
    dest = Path(project) / "presets" / f"{name}.json"
    if dest.exists():
        raise PreservationError(f"preset already exists: {dest.name}")
    lock = _load_json(Path(project) / "lock.json")
    dep = bundle["payload"]["requires"]["components"][0]
    pinned = {d["id"]: d for d in lock["dependencies"]}
    same = ("version", "content_sha256", "source_digest")
    if dep["id"] in pinned and any(pinned[dep["id"]].get(k) != dep.get(k) for k in same):
        raise PreservationError(f"project pins {dep['id']}@{pinned[dep['id']]['version']}; upgrade explicitly first")
    if dep["id"] in pinned and not _pins_component(pinned[dep["id"]], preset["component"], preset["component_version"]):
        raise PreservationError("preset component is not pinned by this project")
    _write_json(dest, preset)
    if dep["id"] not in pinned:
        desc = read_descriptor(_component_dir(cache, dep["id"], dep["version"]))
        dep = {**dep, "components": _closure(desc, project)}
        lock["dependencies"] = sorted(lock["dependencies"] + [dep], key=lambda x: x["id"])
        _write_json(Path(project) / "lock.json", lock)
    return {"imported": str(dest), "provenance": preview["provenance"]}
