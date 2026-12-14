# Preservation and preset exchange (L0.4, extensions L0.6)

Offline primitives for [L0.4 · Preserve and exchange](https://github.com/naiduasn/Aether/blob/main/docs/roadmaps/library/README.md#l04--preserve-and-exchange). This uses the Python standard library only. It has no catalog dependency, does not render and never runs archived content.

```sh
python3 -m venv .venv
.venv/bin/python -m unittest discover -s preservation/tests -v
AETHER_ROOT=/path/to/Aether .venv/bin/python -m unittest discover -s preservation/tests -v  # also connected
```

The tests in `test_extensions.py` use this checkout's `extensions/` and their `examples/`. The tests in `test_starter_package.py` use the L0.1 starter in the same checkout (`aether-package.json`, `components/`, `fixtures/`, `tools/aetherlib.py`). They are skipped when the starter is absent. To test against another checkout of the starter, set `AETHER_LIBRARY_ROOT` to its root.

## What it does

| Function | Purpose |
| --- | --- |
| `install_package(source, cache)` | Validates an L0.1 package, or an L0.5 extension folder such as `extensions/wind`, and copies its package files into `cache/<id>/<version>/`. `studies/`, `fixtures/`, `tests/` and `tools/` are never copied. For an extension only the manifest, `presets.json` and the listed component folders are copied, the files its extension digest covers. A cached version with different content is not replaced. |
| `pin(project, cache, refs, external)` | Writes `project/lock.json`. Each pin records the exact `id@version`, a content hash, L0.1's package digest (`source_digest`) and `components`. `components` lists every component that `project.json` uses, plus its transitive dependencies, in L0.1's `id@version sha256:…` form. If `project.json` is an `aether.project/0.1` project, it must compose against the pins. External inputs, such as the VSCO-2-CE samples, are listed instead of bundled. |
| `compose_project(project, cache)` | Runs `verify()` and refuses unless it is `ok`. Then L0.1's `compose()` rebuilds the Metal scene, sound plan, controls and lock from the pinned cache entries alone. Nothing renders. |
| `upgrade(project, cache, id, version)` | Moves one project to another installed package version. For an L0.1 project, this is a project edit: instance versions and the `library` pin in `project.json` are rewritten through L0.1's `lock`. Other projects keep their pins. |
| `verify(project, cache)` | Reports `resolved`, `missing`, `altered`, `invalid` and `external` before rendering. `altered` covers changes to content, package digest or component digest. `invalid` lists L0.1 composition errors in `project.json`. It never falls back to another installed version. |
| `pack(project, cache, out)` | Writes a deterministic zip containing `project/`, `deps/<id>/<version>/` and `archive.json` with per-file SHA-256 hashes. It refuses to pack anything that does not verify. |
| `restore(archive, dest, cache, expected_sha256)` | Validates every entry of the untrusted archive and checks files against `archive.json` and dependencies against `lock.json`. It then runs L0.1's package check on each archived package and compares its package and component digests with the pin. Only missing versions are installed into the cache; versions already cached are reused. Internal hashes check consistency only. Installing a missing L0.1 package requires an independently trusted archive SHA-256. A digest obtained from the archive itself cannot authenticate its source. A conflicting cached version is reported as altered and is not overwritten. |
| `export_preset` / `preview_import` / `import_preset` | Exchange of a data-only preset as one JSON bundle. The bundle requires the package pin and the one component the preset sets. The preview shows provenance, permissions, required components and capabilities, values and blocking issues, and writes nothing. Values for an L0.1 control are checked by L0.1's own `check_value` (types, `float3`, enums, ranges). Import requires `accept=True` and no blocking issues. |

The archive checks reject absolute paths, `..`, backslashes, drive letters, NUL bytes, symlinks and special files. They also reject duplicate and case-only duplicate names, encrypted entries, and archives over the entry or size limits. Before L0.1's checker opens a package, every component folder and source path must stay inside it.

### Extensions (L0.6)

For a film pinned to Landscapes 0.1.0, restore its trusted archive or install the extension from checkout `08e5d17`. Installing 0.1.1 alongside it keeps both versions available. If a dependency is missing or unreadable, `verify()` still checks each remaining pin and defers the cross-package dependency walk until the cache is complete.

A project that names extensions (`"extensions": ["aether.wind@0.1.0", …]`, with `library.extensions` in its L0.1 lock) pins each one in `lock.json` next to the starter. Each extension is an ordinary dependency entry: `id`, `version`, `content_sha256`, `source_digest` (L0.1's `extension_digest`) and `components`. Old starter-only locks are unchanged. Component closures follow dependencies from an extension into the starter, so `scene.interface` is pinned under `aether.starter` when an extension component needs it.

L0.1's loader receives every pinned extension by its cached folder, required extensions first. It never looks up an extension in the library checkout or at another version. An extension that requires one the lock does not pin is refused (`requires extension …, which lock.json does not pin`). So is a project that names an extension the lock does not pin. Pinned extensions are checked together with their package by L0.1's `check_package`. This covers component digests, kinds, presets and the required package digest. Restoring archived extensions also requires a trusted `expected_sha256`, as for packages. Several versions of an extension can share a cache. A restored project always uses the version it pinned.

**Limits.** Use `upgrade()` only for the starter in a project without extensions. For a project with extensions, re-lock the project with L0.1's tools and pin it again. Projects with a top-level `connected` key require a Director world from Aether. Without a trusted Director (below), preservation rejects these before composition because older composers silently ignore the timeline. `verify()` reports them as `invalid` and they cannot be pinned, packed or restored. External inputs, such as the sample bank, remain listed in `external` and are never bundled.

### Connected projects (opt-in Director)

`pin`, `verify`, `pack`, `restore` and `compose_project` take `director=PATH`: an Aether checkout that is already installed and trusted, such as the one used for previews. Nothing else enables it. Without it, connected projects are refused as before.

```python
ap.pin(project, cache, refs, director=AETHER_ROOT, width=960)
sha = ap.pack(project, cache, "film.zip", director=AETHER_ROOT)
ap.restore("film.zip", dest, empty_cache, expected_sha256=sha, director=AETHER_ROOT)
ap.compose_project(dest, empty_cache, director=AETHER_ROOT)  # metal, sound, controls, lock, schedule, omitted, events, world
```

- **Requirements.** `director/` and `engine/base.metal` must be a clean git work tree whose `HEAD` is the project's `engine.commit`. Its `base.metal` must match the starter's `base_metal_sha256`. Director loads from the checkout root with an empty Python bytecode cache. Existing cached bytecode is ignored and left untouched. The checkout may not lie inside the cache, the project or a restore's staging.
- **Lock.** For a connected project, `lock.json` gains `director`: `engine` (`commit`, `director_sha256` over the imported Director modules, `base_metal_sha256`), `width` (the only world input outside the project, default 960), `project_sha256` over the canonical project JSON, and `world_sha256`. Locks of other projects are unchanged. A `director` entry on a project without `connected` is invalid.
- **Recompute, never trust.** No world or schedule is archived or read. `verify()` rebuilds the world with `director.connected.prepare` from `project.json`, the exact pinned cache entries and the bound width. It is `invalid` when the engine identity, width or world digest differs, or when Director refuses the project. Changing a project value, even a sound setting that leaves the world unchanged, requires a new `pin`. Whitespace and key order do not matter. An edited project with stale bindings fails in staging. Always check the archive digest against a trusted source.
- **Compose.** `compose_project` runs `prepare(..., verify_seeks=True)`, the same call as `director.preview --check --seeks`. It returns the scene, sound plan, controls, lock and schedule (including omissions and seek probes) without rendering.

Limits: the trusted Director is executable Python from that checkout and is trusted like `tools/aetherlib.py`. Legacy projects without a Director binding ignore the optional checkout. Each connected operation checks the installed revision and refuses local changes to Director or the base shader. Preview width and the sound bank are not otherwise recorded by preservation. Rendering, decoded frames and audio are not checked here.

### Trusted tool path

Packages are validated by L0.1's `tools/aetherlib.py`. `trusted_lib()` loads it from the library checkout that contains this module, or from `AETHER_LIBRARY_ROOT`. It is never loaded from a cache, project or archive, and packages never carry `tools/`. Archived packages are read as data only. Nothing is compiled, rendered or executed.

## Demonstrated

**Real starter** (`tests/test_starter_package.py`). Installs `aether.starter@0.1.0` and pins *Wait for Me* and *After the Rain* from `fixtures/`. The recorded package digest is L0.1's `package_digest()`, the same digest the fixtures pin. *Wait for Me* saves a paper preset with a `float3` tint. *After the Rain* previews it, opts in and uses it on its paper instance. *After the Rain* then moves alone to 0.1.1. Both projects are packed, the cache is deleted, and both are restored into an empty cache. A second restore reuses the cached version. L0.1's reference composition then resolves both restored projects from the restored cache, with the preset values and the 0.1.1 rain change. Further tests cover forged archives whose hashes agree, re-sealed packages, source paths that escape the package, altered caches, projects that do not compose and preset values that break L0.1's control rules. The test also runs L0.1's own `tests/` from the same checkout.

**Simulated upgrade.** Only one real release candidate exists. **0.1.1 is simulated.** The test builds it in a temporary folder by slowing the rain rings, bumping `rain-rings.effect` and the package to 0.1.1 and resealing with L0.1's `component_digest`. It is not a release and is never written to the repository.

**Synthetic fixtures** (`tests/test_preservation.py`, `tests/test_untrusted_archive.py`). These use a minimal `component.json` folder, which is **not** a package format, to cover pin, upgrade, missing and altered dependencies, cache conflicts, opt-in import, blocked imports, and hostile archives and bundles.

## Handoff

### Remaining from the L0.1 integration gate

- Replace the simulated upgrade with a second real starter release when one exists. Rerun `test_two_films_preset_upgrade_restore_offline` against it.
- The engine pin stays in `project.json` (`engine.aether`, `engine.commit`). It is checked against the package's `engine.compatible` range during composition. Aether owns its loader and the `engine/base.metal` hash.
- Project presets in `project/presets/` are applied here as instance `controls`. Aether's project format decides whether to reference them by name.

### Studio (S0.4)

- Run `verify()` when a project opens. Show `missing`, `altered`, `invalid` and `external` before any preview, and block rendering while `ok` is false.
- Use `restore()` for "Open archive…". Keep the expected SHA-256 separately at export and supply it before installing archived packages.
- Display the dict returned by `preview_import()` as the import sheet. Show `notes`, because provenance is self-declared and unsigned. Call `import_preset(accept=True)` only after the creator confirms.
- Treat an upgrade as a project edit and call it explicitly. Importing a preset never changes an existing pin. When its package is already pinned, the preset component must also be in the project closure.

### Not included

Signing and identity verification, publishing, a public marketplace, third-party code and searches against the catalog. Without signing, anyone who controls an archive can build a different, validly sealed package and a matching lock. Record the archive SHA-256 and pass it to `restore()`.

**Extensions** (`tests/test_extensions.py`). These tests use `extensions/motion/examples/released-in-the-gust.json` (motion requires wind) and `extensions/fireflies/examples/the-last-firefly.json` (fireflies requires interface). Each project is pinned, packed and restored into an empty cache. The restore installs exactly its pins, and a second restore reuses them. The restored Metal scene, sound plan, controls and lock match those composed from the checkout. Further tests cover unpinned extensions and unpinned required extensions. A SIMULATED newer wind version in the cache is not substituted. Other tests cover altered cached extensions, resealed archives whose hashes agree but whose component digests do not, and the trusted-hash requirement.

**Connected** (`tests/test_connected.py`, needs `AETHER_ROOT` at the examples' engine commit, otherwise skipped). Each connected example and its README revision is pinned with the Director, packed and restored into an empty cache. Restoring without the Director writes nothing. The restored scene, sound plan, controls, lock, schedule, omissions, contacts and world equal Director's `prepare` against this checkout. Further tests cover mismatched engine commit and Director digest, changed and invalid widths, forged world digests, unpinned project edits, missing dependencies, a resealed archive with an edited project, a Director inside the cache or project, stale bytecode, missing Git, a nested copy without its own Git checkout, and legacy locks.

### Pending evidence

Coordinator checks only, after all L0.1–L0.4 PRs are complete. Reopen both real films from their archives with an empty cache. Then render to show that the restored versions match the original outputs. No rendering was run here.
