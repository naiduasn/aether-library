# `aether.interface` 0.1.0 · geometry and shading contract `hit/0.1`

This is an opt-in extension. It adds subjects that are not folded paper (`geometry`) and appearances that can be swapped without changing those subjects (`shading`). The starter package `aether.starter` 0.1.0 does not change, and its digest stays `sha256:53cae806…e90219`. *Wait for Me* and *After the Rain* compose to the same bytes whether or not this extension is loaded. A test checks this against hashes taken at `origin/main` `e914593` and retaken when subjects gained named parts.

Status: release candidate, unreleased. No render, preview or GPU timing has been done. See [Pending](#pending).

## Extension directories (all L0.5 siblings)

```
extensions/<dir>/
  aether-extension.json   manifest, format aether.extension/0.1
  presets.json            aether.presets/0.1, only for this extension's own components
  components/<id>/        component.json (aether.component/0.1) and .metal sources
  examples/*.json         projects; tools/aetherlib.py check composes them against their pins
  tests/                  unittest files and optional run.zsh; never loaded by the loader
  README.md
```

The extension digest (`aetherlib.extension_digest`) covers the manifest, `presets.json` and the listed component folders. `examples/`, `tests/` and `README.md` are excluded, just as the starter digest excludes `fixtures/` and `tests/`.

### Manifest

```json
{
 "format": "aether.extension/0.1",
 "id": "aether.<name>",
 "version": "0.1.0",
 "requires": {
  "package": {"id": "aether.starter", "version": "0.1.0", "digest": "sha256:53ca…"},
  "extensions": [{"id": "aether.interface", "version": "0.1.0"}]
 },
 "components": ["…"],
 "presets": "presets.json",
 "kinds": {}
}
```

Loader rules (`tools/aetherlib.py`, standard library only):

- **Data only.** The loader reads JSON and Metal. It never imports or executes Python from an extension, and it rejects symlinks.
- **Additive only.** An extension can add components, presets and kinds. If it reuses a starter or sibling component id, preset id or kind name, it is rejected. Presets must target the extension's own components. A starter component can never depend on an extension component.
- **Pinned base.** `requires.package` must match the starter id, version and digest. Each entry in `requires.extensions` is loaded first. Cycles are rejected.
- **Opt-in per project.** A project lists `"extensions": ["aether.interface@0.1.0"]`. Instances of extension components are rejected unless their extension is listed. Only a project that opts in gets `library.extensions` in its lock: `{id: "id@version sha256:…"}`. Locks of starter-only projects stay byte-identical.
- **Outside code.** Starter components still adopt no outside code. An extension component may record an outside source only with `license` on that source and non-empty `license.notices`. Also record the exact commit, file, lines, symbols and modifications, and ship the notice text (see `studies/PROVENANCE.md`).
- **Check and seal.** `tools/aetherlib.py check` validates the starter and fixtures, then checks every `extensions/*/` separately and composes its `examples/`. After review, run `tools/aetherlib.py seal <extension id>` and then `lock` on the examples.
- **API.** `lib.Package(root, extensions=[...])` and `lib.check_package(root, extensions)` accept ids, or `Path`s for test-only folders. `lib.compose(project)` loads the extensions the project names. `catalog/aether_catalog.py --extension <id>` adds them to the catalog index.

## The `hit/0.1` contract

`hit.interface` defines `SurfaceHit`. Units are metres and seconds, with +y up and linear colour. `t` is absolute film time in seconds, for the current shutter sample.

| Field | Meaning |
| --- | --- |
| `t` | metres along the unit ray; `1e6` on a miss |
| `p` | hit position (subject frame from geometry, world frame in shading) |
| `n` | unit shading normal, facing the ray |
| `tangent` | unit tangent along increasing `uv.x`, perpendicular to `n` |
| `uv` | surface coordinate, metres of arc unless the geometry says otherwise |
| `part` | stable integer part id |
| `facing` | 1 outside, 0 inside or reverse |
| `thickness` | metres the ray travels inside after the hit; 0 for an open sheet |
| `edge` | metres to the nearest part boundary or crease; `1e3` when none |

**Kinds** (declared in this extension's manifest):

- `geometry`: entries `SurfaceHit <sym>_hit(constant C&, float3 o, float3 d, float t)` and `float <sym>_bound(constant C&)`. The geometry works in its subject frame, in metres, with a unit `d`. It needs `material` (shading) and `motion` slots. `hit_attributes` lists the fields it fills, and the rest keep `hit_miss()` values. `bound` is a radius in metres around the subject origin, used for lake shadow casters. A geometry `satisfies: ["shape"]`, so it can fill a slot that asks for a shape *without a capability*, such as a camera target. It can never fill a paper or water slot.
- `shading`: entry `float3 <sym>_shade(constant C&, SurfaceHit h, float3 d, SceneLight L, float t)`. Everything is in world space. `requires_hit` lists the fields it reads.
- **Capability check.** Attaching shading to a geometry fails, with a reason, unless `requires_hit ⊆ hit_attributes`. Both lists are checked against the contract's field names.
- **Depth.** The composer passes `scene_local(ray)` to the geometry. Pose frames are orthonormal and unscaled, so the local `t` equals world metres. A hit replaces the colour only when `h.t < depth`, and then sets `depth = h.t`. Paper shapes, geometry, the surface and atmospheres therefore share one depth. Atmospheres run last.
- **Shading frame.** `hit_to_world(h, pose)` moves `p`, `n` and `tangent` into the world frame before shading, so materials see the world sun and sky. Paper (`PaperSample`, `material` kind) is unchanged.

## Components

| Component | Kind | Notes |
| --- | --- | --- |
| `hit.interface` | interface | `SurfaceHit`, `hit_miss()`, `hit_to_world()` |
| `ellipsoid.geometry` | geometry | Analytic ellipsoid. The long axis is +z along the heading. `ribs` gives stable parts with edge distance, and `swell` is a function of film time. |
| `matte.shading` | shading | Wrapped sun, sky ambient, rim and darkened part edges. Reads `n`, `facing`, `edge`. |
| `glow.shading` | shading | Lit shell plus emission by path length. Per-part variation and flicker come from a stable `seed` and absolute time. Reads `n`, `part`, `thickness`. |

All four are native code. Controls have units, ranges and defaults in each `component.json`. Presets: `ellipsoid.seed-pod`, `ellipsoid.lantern`, `ellipsoid.glow-mote`, `matte.dry-husk`, `matte.river-stone`, `glow.warm-lamp`, `glow.answering-light`.

### Examples

- [examples/escort-light.json](examples/escort-light.json) shows a warm lantern joining a paper glider over the lake at a cue. Paper and geometry share depth and lake shadows.
- [examples/seed-adrift.json](examples/seed-adrift.json) shows a 3 cm ribbed seed floating on the lake. The camera holds on the geometry.
- Material swap: in *Seed Adrift*, replace the `husk` instance's component with `glow.shading@0.1.0`. Only that instance's constant and its shade call change. Geometry source and hit call stay identical (`test_material_swaps_without_touching_geometry`).

## Test adapters for siblings

Do not wait for this PR. Until it merges, keep your own components in `extensions/<dir>/` and test with:

- a **test-only extension** folder created in a temp dir and passed to `lib.Package(ROOT, [Path(...)])`. It stands in for an unmerged dependency, such as a constant wind for fireflies, and must never be discovered by `check`. See `TestAdapter` in [tests/test_interface.py](tests/test_interface.py).
- **CPU checks** of your exact `.metal` sources through `<simd/simd.h>`, as in [tests/check.cpp](tests/check.cpp). `run.zsh` generates `interface.h` from the manifests, so control structs never drift.
- an **offline compile**: `AETHER_ROOT=… tests/run.zsh` composes scenes, prepends Aether's `engine/base.metal` (checked against the package's sha256) and runs `xcrun metal -c`. It needs no GPU.

Integration gates: a sibling that uses `geometry` or `shading` adds `{"id": "aether.interface", "version": "0.1.0"}` to `requires.extensions` after this PR merges, then reseals and relocks its examples. Wind sampling belongs to B. This extension defines no wind type.

## Checks

```sh
.venv/bin/python tools/aetherlib.py check
.venv/bin/python -m unittest discover -s extensions/interface/tests
AETHER_ROOT=/path/to/Aether extensions/interface/tests/run.zsh
```

## Pending

These checks wait for the coordinator's sequential pass after all L0.5 PRs merge:

- Render both examples and the glow swap. Check rib-edge aliasing at distance; `aa` is not part of `hit/0.1`.
- Check how the glow reads without bloom. Emission lights only its own pixels and adds no halo.
- Record `preview_cost`.
- Known limits: geometry does not cast shadows onto paper or other geometry, and lake shadows use the bounding sphere. Subjects are not reflected in the water. No geometry has motion blur beyond the shutter samples.
