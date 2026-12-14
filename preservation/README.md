# Preservation and preset exchange (L0.4)

Offline primitives for [L0.4 · Preserve and exchange](https://github.com/naiduasn/Aether/blob/main/docs/roadmaps/library/README.md#l04--preserve-and-exchange). This uses the Python standard library only. It has no catalog dependency, does not render and never runs archived content.

```sh
python3 -m venv .venv
.venv/bin/python -m unittest discover -s preservation/tests -v
```

The tests in `test_starter_package.py` use the L0.1 starter in the same checkout (`aether-package.json`, `components/`, `fixtures/`, `tools/aetherlib.py`). They are skipped when the starter is absent. To test against another checkout of the starter, set `AETHER_LIBRARY_ROOT` to its root.

## What it does

| Function | Purpose |
| --- | --- |
| `install_package(source, cache)` | Validates an L0.1 package and copies its package files into `cache/<id>/<version>/`. `studies/`, `fixtures/`, `tests/` and `tools/` are never copied. A cached version with different content is not replaced. |
| `pin(project, cache, refs, external)` | Writes `project/lock.json`. Each pin records the exact `id@version`, a content hash, L0.1's package digest (`source_digest`) and `components`. `components` lists every component that `project.json` uses, plus its transitive dependencies, in L0.1's `id@version sha256:…` form. If `project.json` is an `aether.project/0.1` project, it must compose against the pins. External inputs, such as the VSCO-2-CE samples, are listed instead of bundled. |
| `upgrade(project, cache, id, version)` | Moves one project to another installed package version. For an L0.1 project, this is a project edit: instance versions and the `library` pin in `project.json` are rewritten through L0.1's `lock`. Other projects keep their pins. |
| `verify(project, cache)` | Reports `resolved`, `missing`, `altered`, `invalid` and `external` before rendering. `altered` covers changes to content, package digest or component digest. `invalid` lists L0.1 composition errors in `project.json`. It never falls back to another installed version. |
| `pack(project, cache, out)` | Writes a deterministic zip containing `project/`, `deps/<id>/<version>/` and `archive.json` with per-file SHA-256 hashes. It refuses to pack anything that does not verify. |
| `restore(archive, dest, cache, expected_sha256)` | Validates every entry of the untrusted archive and checks files against `archive.json` and dependencies against `lock.json`. It then runs L0.1's package check on each archived package and compares its package and component digests with the pin. Only missing versions are installed into the cache; versions already cached are reused. Internal hashes check consistency only. Installing a missing L0.1 package requires an independently trusted archive SHA-256. A digest obtained from the archive itself cannot authenticate its source. A conflicting cached version is reported as altered and is not overwritten. |
| `export_preset` / `preview_import` / `import_preset` | Exchange of a data-only preset as one JSON bundle. The bundle requires the package pin and the one component the preset sets. The preview shows provenance, permissions, required components and capabilities, values and blocking issues, and writes nothing. Values for an L0.1 control are checked by L0.1's own `check_value` (types, `float3`, enums, ranges). Import requires `accept=True` and no blocking issues. |

The archive checks reject absolute paths, `..`, backslashes, drive letters, NUL bytes, symlinks and special files. They also reject duplicate and case-only duplicate names, encrypted entries, and archives over the entry or size limits. Before L0.1's checker opens a package, every component folder and source path must stay inside it.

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

### Pending evidence

Coordinator checks only, after all L0.1–L0.4 PRs are complete. Reopen both real films from their archives with an empty cache. Then render to show that the restored versions match the original outputs. No rendering was run here.
