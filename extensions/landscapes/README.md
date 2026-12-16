# Landscapes 0.1.1

Use the shared extension loader from #9. The [manifest](aether-extension.json)
pins the starter package. No other extension is required. Both
[Meadow Valley](examples/meadow-valley.json) and [Cloud Ridge](examples/cloud-ridge.json)
are locked, silent projects with a fixed camera, changing sunlight and moving clouds.

## Composition

Add `"extensions": ["aether.landscapes@0.1.1"]` to a project with a light and
camera. Copy either example’s valley and sky instances, or use each independently.

* [landscape.surface](components/landscape.surface/component.json) occupies the
  single surface slot. Height is the higher of soil and channel water. The
  surface traces from above, shades grass, rock and sky-reflecting water and
  visits up to 96 cells for opaque ellipsoid crowns. The closest hit sets
  scene depth. A miss keeps the sky. Set `occupancy` to zero to remove trees.
  Soil and crowns share a 4 km limit clipped by incoming depth. The march
  covers that interval in at most 288 samples plus 16 refinement steps.
  Finite spacing can still skip narrow peaks or nearly tangent contacts.
  In a 960 × 540 CPU comparison, Cloud Ridge lost up to four pixels of
  crest height against a dense reference. Distant ground pixels showing
  sky fell from 11,023 to 347, including 21 newly missed pixels.
  See the [camera comparisons and limits](visibility.md).
  Trees can disappear beyond the traversal budget. No trunks, cast shadows,
  subject reflections or water disturbance attachments.
* [weather.atmosphere](components/weather.atmosphere/component.json) integrates
  twelve samples of the visible cloud interval up to opaque depth or 30 km.
  Set `coverage` to zero to bypass it. Horizontal `wind_mps` uses absolute
  film time. This layer can also run with a starter surface or sky alone.

### Named parts

`landscape.surface` names what a ray can hit, so a tool can point at the river
or a tree rather than "the landscape". The `surface` kind returns only colour and
depth, so `int landscape_part(constant LandscapeControls& c, float3 o, float3 d, float t)`
takes the ray `landscape_shade` receives and returns the ID of the nearest opaque
thing within the 4 km limit, or -1 for sky. It reuses the shade function's ground
march and cell traversal, so it agrees with the picture. It ignores incoming scene
depth, so a subject in front does not hide the landscape from it.

| ID | Name | Tags |
| --- | --- | --- |
| 0 | `ground.floor` | `ground`, `floor`, `valley`, `meadow`, `bank`, `hill`, `terrain` |
| 1 | `water.river` | `river`, `water`, `channel`, `stream` |
| 2 | `tree.crowns` | `tree`, `trees`, `crown`, `crowns`, `forest`, `canopy` |

Every crown shares one part. A crown is identified by its signed cell, and cells
are unbounded while IDs run 0 to 63, so any per-crown range would reuse IDs across
distant trees. Later versions only add IDs.

The [presets](presets.json) pair `landscape.meadow-valley` with
`weather.meadow-valley` and `landscape.cloud-ridge` with `weather.cloud-ridge`.
They have independent seeds. Examples adjust the terrain and cloud controls
for the camera. In particular, Cloud Ridge lowers the water datum from 120 m
to zero. Keep the camera above ground when changing it.

## Standalone Metal API

The original [terrain](terrain.metal), [forest](forest.metal) and
[clouds](clouds.metal) files retain their paths and signatures. For standalone
hosts, use the [pinned engine prelude and source order](public-api.json).
The original `LandscapeControls` aggregate consists of the surface controls
in order followed by `base_m`, `thickness_m`, `scale_m` and `coverage`.
[check.py](check.py) builds this aggregate with the shared resolver and
checks the component-local copies against the public queries. The composer
provides only base.metal, so its surface supplies its own bounded trace and
its weather functions use a separate controls struct and prefix. Do not
concatenate the standalone API into an already composed scene.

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

## Standalone examples

[examples.metal](examples.metal) is compiled after both presets by the harness.

1. **The Last Firefly** uses `meadow_valley`. Test an XZ site with
   `meadow_anchor` before placing a light above the open shelf. For instance
   (10,0) is accepted, (0,0) is wet and (90,0) is outside the meadow. The
   caller can enumerate forest cells beyond the clearing independently.
2. **One Wish** uses `cloud_ridge`. Pass the smaller of seed distance and
   opaque depth to `ridge_midpoint`. A ray from below can reach the seed
   without touching the cloud base at Y 300 m. A longer ray can cross the
   185 m layer. The midpoint illustrates a query, not a volume integral.

## Provenance

Native Aether extractions from naiduasn/Aether at
`51162642fb0d347fa88fe9c2f3f57a9d2db9fc66`. File hashes and helper names are
in the component manifests and public-api.json. World (`examples/world/river.metal`, lines 1–33 and 68–104)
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

The CPU suite uses synthetic noise and a stub sky for general queries.
The offline check verifies five engine source hashes, compiles the public API
and both composed scenes to temporary AIR, and runs [visibility.cpp](visibility.cpp)
with the pinned engine noise and fb functions adapted to Clang float vectors.
It checks first crossings against a 5 mm reference grid, neighboring origins
and directions, foreground clipping, open water, a true distant crown and
the traversal budgets. Metal floating-point differences and GPU time remain
unmeasured. See [the matched proof recipe](visibility.md).

The loader selects one version per extension ID. For original 0.1.0 locks
use private library commit `08e5d17a44c53c4f5614ba48241ef9afde30bcf1`
with the original project. To opt in on a copy, update both
`aether.landscapes` and `landscape.surface` to 0.1.1 and regenerate the lock.
Weather, standalone queries and the starter package are unchanged.
