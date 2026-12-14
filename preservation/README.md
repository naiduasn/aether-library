# Preservation and preset exchange (L0.4)

Offline primitives for [L0.4 · Preserve and exchange](https://github.com/naiduasn/Aether/blob/main/docs/roadmaps/library/README.md#l04--preserve-and-exchange). This uses the Python standard library only. It has no catalog dependency, does not render and never runs archived content.

```sh
python3 -m venv .venv
.venv/bin/python -m unittest discover -s preservation/tests -v
```

## What it does

| Function | Purpose |
| --- | --- |
| `pin(project, cache, refs, external)` | Writes `project/lock.json` with exact `id@version` and a content hash for each dependency. External inputs, such as licensed samples, are listed instead of bundled. |
| `upgrade(project, cache, id, version)` | Changes the pin of one component in one project. Other projects keep their own pins. |
| `verify(project, cache)` | Reports `resolved`, `missing`, `altered` and `external` before rendering. It never falls back to another installed version. |
| `pack(project, cache, out)` | Writes a deterministic zip containing `project/`, `deps/<id>/<version>/` and `archive.json` with per-file SHA-256 hashes. It refuses to pack unverified pins. |
| `restore(archive, dest, cache, expected_sha256)` | Validates every entry of the untrusted archive and checks files against `archive.json` and dependencies against `lock.json`. It then installs only missing versions into the cache. A tampered archive, including one with entries not listed in `archive.json`, restores nothing. A conflicting cached version is reported as altered and is not overwritten. |
| `export_preset` / `preview_import` / `import_preset` | Exchange of a data-only preset as one JSON bundle. The preview shows provenance, permissions, required components and capabilities, values and blocking issues, and writes nothing. Import requires `accept=True` and no blocking issues. Only installed known components with matching content are accepted. Values must be finite numbers or strings within declared control ranges. |

The archive checks reject absolute paths, `..`, backslashes, drive letters, NUL bytes, symlinks and special files. They also reject duplicate and case-only duplicate names, encrypted entries, and archives over the entry or size limits.

## Demonstrated on synthetic fixtures

`tests/test_preservation.py` pins two projects to `fixture.rain@1.0.0` and saves a custom preset in one of them. It then reuses the preset in the second project and upgrades only that project to `1.1.0`. Both projects are packed, the shared cache is deleted, and both are restored into an empty cache. Each project resolves its own rain version with verified content and lists its separately installed input. The tests also cover missing and altered dependencies, tampered archives, cache conflicts, opt-in import and blocked imports. `tests/test_untrusted_archive.py` adds tests with hostile archives and bundles.

The fixtures use a synthetic `component.json`, which is **not** a package format. L0.1 owns the component format, the starter package and its digest.

## Handoff

### Real L0.1 packages (integration gate, open)

L0.1 had not published its package contract when this was written. Before accepting L0.4:

1. Replace the body of `read_descriptor()` with L0.1's descriptor loader. It is the only function that reads a package description. Callers need `id`, `version` and optional `controls` given as `{name: {min, max}}`.
2. Record L0.1's `source digest` in `lock.json` alongside `content_sha256`. `content_sha256` is only an integrity hash for the archive and is not L0.1's digest.
3. Rerun the two-project scenario with two real L0.1 starter versions, for example a rain-ring change. Confirm that the version layout of the starter matches `cache/<id>/<version>/` or adapt `_component_dir()`.
4. Test the library and engine hashes with `pack` and `verify`. Pinning the engine version belongs to Aether's project format and has not been added here.

### Studio (S0.4)

- Run `verify()` when a project opens. Show `missing`, `altered` and `external` before any preview, and block rendering while `ok` is false.
- Use `restore()` for "Open archive…". Ask for the expected archive SHA-256 if the user has recorded one.
- Display the dict returned by `preview_import()` as the import sheet. Show `notes`, because provenance is self-declared and unsigned. Call `import_preset(accept=True)` only after the creator confirms.
- Treat an upgrade as a project edit and call it explicitly. Importing a preset never changes an existing pin.

### Not included

Signing and identity verification, publishing, a public marketplace, third-party code and searches against the catalog. Presets for controls of kinds other than numbers or strings are deferred until L0.1 defines those types.

### Pending evidence

Coordinator checks only, after all L0.1–L0.4 PRs are complete. Reopen both real films from their archives with an empty cache. Then render to show that the restored versions match the original outputs. No rendering was run here.
