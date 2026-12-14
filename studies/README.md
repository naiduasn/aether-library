# L0.2 studies · outside techniques

Isolated candidates adapted from [GLSL Studies](https://github.com/gokayfem/glsl-studies). They are not part of the L0.1 starter package. Exclude `studies/` from the starter digest. A study joins the starter only after the visual and cost comparison below passes. Sources, licenses and exclusions are recorded in [PROVENANCE.md](PROVENANCE.md). The notices are in [LICENSES/](LICENSES/).

| Study | File | Capability under test |
| --- | --- | --- |
| Rain rings | [rain-rings/rings.metal](rain-rings/rings.metal) | Impact splash and outward rings with a broadening envelope, on any water surface. Rain can stop on a cue while existing rings die away. |
| Paper crease | [paper-crease/crease.metal](paper-crease/crease.metal) | A rounded crease that keeps its paper length, visible sheet thickness at cut ends, and coating that crazes on the stretched outer face. |

## Adapter boundary

Each file is standalone Metal and needs no other file. The names use an `rr` or `pc` prefix so that a host shader can include them. Neither study owns a clock, camera, light, shadow, colour palette, tone curve or gamma. The host passes these values in and decides what to do with the results.

**Rain rings**

- Inputs: position on the water plane in metres, film time in seconds for the current shutter sample, and pixel footprint in metres. A single drop also takes a centre, a birth time and a strength. Director resolves a cue to the birth time. Scattered rain takes `RrRain`, which holds a rate ramp in drops/m²/s, a strength and a seed.
- Output: surface slope `(dh/dx, dh/dz)`. The host adds it to its own water normal (`normalize(float3(-s.x, 1, -s.y))`) and keeps its own reflection, refraction and lighting.
- Time: the function is pure, with no loop or state. A seek backward returns the same frame, and each shutter sample sees its own time.
- Cost: `rrRain` makes at most 72 hash tests and `rrImpact` calls per sample. It returns immediately when the footprint exceeds about 2.5 cm, where the rings could no longer be resolved.

**Paper crease**

- Geometry: `pcSector` intersects a ray with one bent strip of the sheet in the host's fold frame (x, y cross-section, z along the crease). Inputs are the origin, axis, neutral radius, angle, half thickness and half width, all in metres. It returns the nearer of the new hit and the caller's previous best hit. `pcHingeRadius` holds the arc length constant while the fold angle changes. The host keeps its own flat panels.
- Material: `pcCrease` takes the arc coordinate, the depth through the sheet, a cut flag, the stressed band and the pixel footprint. It returns `coat` (intact coating), `albedo` (a multiplier), `bump` (normal tilt along s and z) and `ply` (the dark core line on a cut). Paper colours and lighting stay with the host material.
- Units: 10 upstream units per metre. The upstream sheet becomes 18.4 cm long and 1.7 mm thick, and fibre detail scales with it. The host may pass scaled coordinates for another sheet.

## Checks

```sh
studies/check/run.zsh
```

This compiles each study with the Metal front end when the Metal Toolchain is installed. It then compiles the same `.metal` sources as C++ with Apple's `simd` types and runs CPU assertions. No GPU work or rendering takes place. The assertions cover:

- Rings: no ring before a drop's birth or after its lifetime. The ring front sits at 0.2275 m/s and the slope stays radial. Rings fade completely at 2 cm pixels. Repeated calls at the same time match exactly after a backward seek. The result shows no jump at time-slot boundaries. The rings stop one lifetime after the rain ramps to zero, and the pattern does not repeat every 3 seconds as upstream did.
- Crease: arc length stays constant across fold angles. Hits on the outer, inner and cut faces have the correct distance, arc position, depth and normal. Rays outside the angle, outside the width or pointing away miss. A nearer earlier hit wins. Crazing occurs only on the outer face near the crease, a cut shows the ply line, and distant footprints average the noise away.

The checks were tested against deliberate faults. Dropping the previous time slot and flipping the face depth both make the checks fail.

## Comparison plan against L0.1

Run this only after the L0.1 and L0.2 PRs are complete, as part of the coordinator's sequential verification. Use whatever native interfaces L0.1 freezes. The studies depend on none of them.

1. **Controls:** the native L0.1 lake with its rain rings, and the native paper with flat facets and a shaded fold line, as extracted from `examples/windward/world.metal` and `paper.metal`. Keep the original Windward examples unchanged.
2. **Matched shots:** use the same project, seeds, cues, camera paths, lighting and grade, and swap one component at a time. Use *After the Rain* for the rings: a low camera, rain stopping on a cue, and existing rings dying away. Use *Wait for Me* and the boat for the crease.
3. **Distances and motion:** hold close (≈0.5 m), medium (≈3 m) and far (≈20 m) shots, plus one moving-camera pass. Look for flicker, shimmer and scale errors.
4. **Seeking:** render frame N in sequence and again after seeking from N+48. Compare the decoded frames exactly.
5. **Cost:** record the sustained frame time and the first-preview time for each control and candidate on the same machine. Report the machine, OS, resolution and samples.
6. **Decision:** adopt a study only if it adds a visible capability or improves quality or cost. Save the matched clips, timings, hardware and known limitations. Promotion to the starter is a later, separate change.

## Deferred and not verified

- **Metal compile:** not run here. The Metal Toolchain is not installed on this machine, and installing it was out of scope. The C++ compile covers the logic but not Metal-specific rules such as address spaces and fast-math.
- **GPU parity:** CPU results may differ slightly from GPU results under Metal fast-math (`fract` of large hash inputs). This is unchecked.
- **Comparison steps 1–6:** all deferred until after the PRs, under the hard hold on rendering, GPU work and performance tests.
- **Matching the upstream look:** not checked. The crease noise intentionally differs because the hash was replaced.

## Known limitations

- Rain saturates at about 15 drops/m²/s. Raise `RR_MAX_PER_CELL` to allow more, at a proportional cost. Distant rain contributes nothing, so a far lake needs its own roughness term.
- Rings are linear sums and do not interact with one another or with host waves.
- `pcSector` models a bent strip as a circular arc. Crumpled or non-developable folds are out of scope. It has no shadowing or ambient occlusion, which stay with the host.
