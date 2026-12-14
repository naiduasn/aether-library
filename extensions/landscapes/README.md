# Landscapes 0.1.0

Opt-in local field queries for a Y-up world in metres. No scene entry point,
camera, light selection, clock, grade, material or geometry registration.
The host owns linear radiance. Nothing here changes the starter package.

## Composition

[extension.json](extension.json) is a local description for this workstream.
Read its pinned Aether prelude once in order, emit `LandscapeControls` in
listed field order using the starter composer's scalar convention, concatenate
the three sources in order, then emit named constant instances. Resolve defaults,
then [preset](presets.json), then validated overrides. Reject unknown names,
nonfinite values and values outside the inclusive ranges. The test harness uses
the existing starter validators and literal writer. It does not install a loader.
The prelude files remain in Aether. No example scene is a runtime dependency.

All query inputs must be finite. Use a local origin, unit rays, nonnegative
footprints and limits in metres, a nonnegative ray cone and a positive trace
budget. The host bounds positions and travel to preserve float precision.

* `LandscapeField f{controls}` takes XZ in that order. `f.bank(xz)` is the
  signed horizontal X offset from the nearest bank at this Z. `f(xz, width)`
  returns ground Y in [water − depth, water + 1 m + relief]. Use 0.02 m for
  stable anchors. Water exists where ground is strictly below water Y. Clip
  water separately, including when looking up from below. `landscape_trace`
  traces soil only and returns the limit on a miss. Use a limit ≥ 0.001 m.
  `landscape_normal` uses the engine finite difference with a 1 mm minimum.
  As in World, sampled stepping can skip thin features, especially at steep
  settings. Use direct elevation for collisions and placement.
* Enumerate signed `int2(floor(xz / spacing_m))` cells once each within a
  caller-selected region. `landscape_tree(controls, cell)` returns a local
  candidate. Skip absent entries. Use (world seed, cell X, cell Z) as identity.
  Foot Y matches soil, radius fits the cell, species is a [0,1) selector.
  Occupancy is applied after the open strip and altitude exclusions. One stand,
  no traversal, silhouettes or canopy shading. Cell jitter is integer-keyed.
  Float terrain near cutoffs may differ across hardware.
* `landscape_interval` returns ray distances clipped to [0, limit], or
  (0,0) when empty. Horizontal rays on a boundary see zero density.
  `landscape_cloud` returns a unitless [0,1] mask at absolute shutter seconds
  with constant XZ velocity in m/s. For variable wind such as B’s
  `wind_velocity` (world m/s at absolute seconds), pass cumulative XZ
  displacement in metres from a common epoch to `landscape_weather`. A single
  gust velocity times elapsed seconds would misplace the field. Wind integration
  and extinction per metre belong to the caller. The layer is planar and uses
  height-shifted 2D noise, unsuitable for orbital views. `landscape_air`
  bridges local coordinates to Aether's spherical clear-air integration with
  an external unit sun direction. Y zero is the planetary datum. Use this only
  on above-datum segments and avoid applying clear air twice.

## Reuse and integration gates

[examples.metal](examples.metal) is compiled after both presets by the harness.

1. **The Last Firefly** uses `meadow_valley`. Test an XZ site with
   `meadow_anchor` before placing a light above the open shelf. For instance
   (10,0) is accepted, (0,0) is wet and (90,0) is outside the meadow. The
   caller can enumerate forest cells beyond the clearing independently.
2. **One Wish** uses `cloud_ridge`. Pass the smaller of seed distance and
   opaque depth to `ridge_midpoint`. A ray from below can reach the seed
   without touching the cloud base at Y 300 m. A longer ray can cross the
   185 m layer. The midpoint illustrates a query, not a volume integral.

Shared extension discovery, mapping candidates to A's geometry/material
contract and connecting B's wind are deferred to integration. The local return
types carry only field data. No sibling checkout, wind implementation or
global hit type is required. Check unit conventions, source deduplication and
preset resolution when binding the shared loader.

## Provenance

Native Aether extractions from naiduasn/Aether at
`51162642fb0d347fa88fe9c2f3f57a9d2db9fc66`. File hashes and helper names are
in the manifest. World (`examples/world/river.metal`, lines 1–33 and 68–104)
supplies the channel, filtered slopes and cell placement approach. Replaced
the expanding river and stones with a bounded bed and shelf, and the rotated
camera traversals with direct seeded candidates. Atmosphere
(`examples/atmosphere/flight.metal`, lines 5–56) supplies the height envelope
and first visible interval idea. Replaced sphere intersections and sampled
3D weather with a slab, procedural bands and external travel. No external
study code or assets used. License unselected, as in the starter.

## Verification from repository root

```sh
python3 extensions/landscapes/check.py
python3 extensions/landscapes/check.py --offline "$AETHER_ROOT"
python3 tools/aetherlib.py check
```

The serial CPU test compiles the actual queries with Clang vectors and bounded
synthetic noise. Engine trace, normals and air are compile-only. The optional
offline check verifies all five source hashes and compiles Metal to temporary
AIR with Xcode. No GPU execution. Engine numerical parity, visual acceptance,
motion, aliasing and cost remain unmeasured.
