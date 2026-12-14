# `wind.field` 0.1.0 · wind and environmental forces (L0.5B)

An opt-in extension that gives a whole scene one wind. Anything can sample it: grass, seeds, lights, cloth, particles, or a Foley planner choosing when a rustle starts. The field returns velocity in m/s at a world position and an absolute film time. It knows nothing of geometry, cameras, materials or audio.

It is outside the starter package. The `aether.starter` 0.1.0 digest `sha256:7d07513e…77fd` and the film locks do not change.

| File | Purpose |
| --- | --- |
| [wind.metal](wind.metal) | Standalone Metal source and the only implementation. |
| [extension.json](extension.json) | Versioned description: API, controls, gust fields, presets, examples, provenance and digest. |
| [examples/](examples) | *The Last Firefly* and *One Wish* reuse examples. |
| [tools/wind.py](tools/wind.py) | Validation, preset and cue resolution, packing, sealing, and the example report. |
| [tools/probe.cpp](tools/probe.cpp) | CPU build of `wind.metal`, compiled through Apple `simd` types. It serves as the reference for the tests. |
| [tests/test_wind.py](tests/test_wind.py) | Deterministic, serial, non-render tests. |

## API

```metal
#define WIND_CONSTANT constant   // optional; the default. A host may use `thread` or `device`.
#include "wind.metal"

float3 wind_velocity(WIND_CONSTANT WindControls& c, float3 p, float t);             // m/s
float3 wind_lagged(WIND_CONSTANT WindControls& c, float3 p, float t, float lag_s);  // first-order response, m/s
float  wind_gust_arrival(WIND_CONSTANT WindControls& c, int i, float3 p);           // s, front of gust i reaches p
float  wind_gust_envelope(WIND_CONSTANT WindControls& c, int i, float3 p, float t); // 0..1
float  wind_speed_bound(WIND_CONSTANT WindControls& c);                              // m/s, >= |wind_velocity|
```

- **Coordinates:** `p` is a world position in metres, with Y up. `t` is absolute film time in seconds; pass each shutter sample's own time. Every function depends only on its arguments, with no state and no clock wrap. Seeking, repeating a frame and sampling in any order all give bit-identical results.
- **Struct:** `WindControls` lists the controls in the order of `extension.json` and then `WindGust gusts[4]`. `wind.py pack` flattens the struct in the same order. The host fills it once per instance.
- **Names:** every symbol starts with `wind_`, `Wind` or `WIND_`. No `base.metal` helpers are needed.

### Model

`v = shear(y) · [ d · (speed + Σ peakᵢ · envelopeᵢ) + eddies ]`, where `d = (cos h, 0, sin h)`.

- **Gust fronts:** each gust is a plane front perpendicular to `d`. It reaches `p` at `arrival_s + dot(p − origin, d) / front_speed_mps`. At every point the gust rises with a smoothstep over `rise_s` and then decays exponentially over `decay_s`. An optional Gaussian band (`lateral_offset_m`, `lateral_width_m`) limits it across the wind. The arrival is the same at every point across the wind. Foliage, subjects and Foley all read one shared timing from `wind_gust_arrival`.
- **Eddies:** two octaves of seeded value noise on three channels (along, across and vertical), scaled by `turbulence` × the local mean speed. The eddy field is frozen and travels downwind at `speed_mps`, so the pattern visibly moves with the wind. `seed` changes only the eddies and never the gust timing.
- **Height profile:** `(h / ref_height_m)^shear_exponent`, where `h = y − origin.y` is clamped to [0.05, 1000] m and the factor is clamped to at most 2. The ground is the flat plane at `origin.y`. To follow terrain, pass the height above the local ground in `p.y`.
- **Consumers:** `wind_lagged` convolves the wind with `exp(−s/lag)/lag` over the past `5·lag`, using 16 taps. The weights are normalised, so steady wind passes through unchanged. A short lag suits a stiff stem and a long lag suits a light seed or a hovering insect. It is stateless, which makes it safe to seek. Consumers that need springs, collisions or integrated positions keep those in their own adapters.

### Controls

| Control | Unit | Range | Default | Meaning |
| --- | --- | --- | --- | --- |
| `heading_deg` | deg | −360..360 | 0 | The wind blows toward `(cos h, 0, sin h)`. |
| `speed_mps` | m/s | 0..30 | 2 | Steady speed at `ref_height_m`. |
| `origin` | m | ±10000 | (0,0,0) | Gust reference point. `origin.y` is the ground. |
| `ref_height_m` | m | 0.1..200 | 2 | Height at which `speed_mps` applies. |
| `shear_exponent` | 1 | 0..0.6 | 0.14 | Height profile exponent. 0 makes the wind uniform with height. |
| `turbulence` | 1 | 0..1 | 0.25 | Eddy amplitude as a fraction of the local mean speed. |
| `turbulence_scale_m` | m | 0.1..500 | 6 | Size of the largest eddies. |
| `vertical_ratio` | 1 | 0..1 | 0.3 | Vertical eddies relative to horizontal ones. |
| `seed` | int | 0..65535 | 0 | Changes the eddy pattern. |

There are up to 4 gusts. Missing fields take the defaults below.

| Gust field | Unit | Range | Default |
| --- | --- | --- | --- |
| `arrival_s` (accepts a cue) | s | −600..3600 | 0 |
| `peak_mps` | m/s | 0..30 | 0 (slot off) |
| `front_speed_mps` | m/s | 0.1..50 | 4 |
| `rise_s` | s | 0.001..30 | 0.5 |
| `decay_s` | s | 0.001..120 | 1.5 |
| `lateral_offset_m` | m | ±10000 | 0 |
| `lateral_width_m` | m | 0..10000 | 0 (unbounded) |

Resolution order is defaults, then the preset, then project controls. Gust overrides merge onto the preset's gusts by index. Director resolves `{"cue": name}` to seconds. `wind.py` rejects unknown names, out-of-range values, non-finite numbers, booleans, a non-integer seed, more than 4 gusts and unknown cues. `wind.metal` also guards its divisors, so unvalidated values stay finite.

### Presets

| Preset | Use |
| --- | --- |
| `still-night` | Near-still air with slow eddies. |
| `answering-ripple` | A calm meadow, then one soft gust band rolls across it. |
| `meadow-breeze` | A steady breeze over grass with no scripted gusts. |
| `dandelion-gust` | A light breeze and one strong front that strips a seed head. |
| `valley-crossing` | Valley shear, large updraft eddies and two broad gusts for a long seed flight. |

### Reuse examples

```sh
.venv/bin/python extensions/wind/tools/wind.py example extensions/wind/examples/the-last-firefly.json
.venv/bin/python extensions/wind/tools/wind.py example extensions/wind/examples/one-wish.json
```

Each example reports the gust arrival and the response peak for every consumer of one wind instance:

- **The Last Firefly** (`answering-ripple`, with the gust on cue `firefly_glows` = 4 s): the near grass arrives at 4.33 s and peaks at 5.61 s. The firefly (lag 1.4 s) arrives at 4.83 s and peaks at 7.47 s. The far grass arrives at 7.00 s and peaks at 8.30 s.
- **One Wish** (`valley-crossing`, heading +Z): the seed head peaks at 4.80 s. The airborne seed, 30 m downwind with lag 2 s, peaks at 9.94 s. The valley grass, 80 m downwind, peaks at 15.03 s. The second gust arrives at those consumers at 11.0 s, 14.75 s and 21.0 s.

## Checks

```sh
.venv/bin/python extensions/wind/tools/wind.py check
.venv/bin/python -m unittest discover -s extensions/wind/tests
```

The tests run on the CPU in about 1 s and include an offline `metal -std=metal3.0 -Werror` compile, which is skipped when the toolchain is missing. They cover:

- The starter digest is unchanged.
- The manifest, presets, examples and digest are valid, and a tampered source is caught.
- Invalid inputs are rejected, and the Metal guards hold for raw zero divisors.
- Steady wind is exact and the heading convention is correct.
- The front arrives at `d / front_speed` along the wind and at the same time across it, and the envelope is continuous.
- The lateral band works.
- Seeking, shuffled order and repeats are bit-exact.
- The seed changes the eddies but never the gusts.
- Eddies are advected with the steady flow.
- The speed bound holds for every preset.
- The height profile is clamped and capped.
- The lag passes steady wind through unchanged, and zero lag samples directly.
- Two consumers respond differently to one gust.
- Both examples peak in their expected order.

Deliberate faults were injected to confirm the tests catch them. These were a lag normalisation error, a front that ignores distance and eddies that do not advect. Each one makes a targeted test fail.

After reviewing a change, run `wind.py seal`.

## Integration gates

- **Loader and format (A):** `extension.json` uses a local `aether.wind/0.1` format, and its digest uses the starter rule from `aetherlib.component_digest`. Once A's shared extension format lands, re-key the fields A defines and keep the controls, gusts, presets and API unchanged. This extension does not define any global geometry or material types.
- **Consumers (other L0.5 threads):** consumers include `wind.metal` and call `wind_velocity`, `wind_lagged` or `wind_gust_arrival` with their own positions and lags. Adapters such as stem springs, seed integration or Foley cue tables stay in their own folders. Until A's loader exists, tests can use `wind.py resolve` and `pack` together with the probe.
- **Sound:** `wind_gust_arrival` and `wind_gust_envelope` give timing and strength only. No audio is generated here.

## Deferred evidence

These are on hold until the coordinator's sequential pass:

- **GPU parity.** The hash is integer-only, so lattice values are identical on the CPU and GPU. However, `exp`, `pow`, `sin` and `cos` under Metal fast-math may differ from the CPU in the last bits, so the GPU results need a tolerance check.
- **Matched renders** of grass, seed and firefly responses.
- **`preview_cost` timing.**
- **Visual tuning** of the presets.

## Limitations

- The ground is flat at `origin.y` for the height profile. The field has no terrain, obstacles or sheltering, and it is not divergence-free.
- Gust fronts are planes moving along the mean heading. A gust cannot veer or curve.
- Eddies advect only at the steady speed and do not speed up during a gust. With `speed_mps = 0` they stay in place even while a gust passes.
- With turbulence, `wind_velocity` costs 6 value-noise lookups (48 hashes each), and `wind_lagged` costs 16 times that. For dense grass, prefer `lag_s = 0` with the consumer's own cheap spring, or sample per clump.
- Eddy advection over very long shots loses float precision once `speed · t / scale` passes about 10⁵.

## Provenance

The source is original. The `lowbias32` integer hash comes from Chris Wellons, [skeeto/hash-prospector](https://github.com/skeeto/hash-prospector) `ddb158c3ca12e00baf0fb25b719bf29f236a3c1d`, `README.md`, which is in the public domain under its UNLICENSE.

Two works were consulted as concepts only, and no code was copied from either:

- glsl-studies `1dd7db63d48a661fd8d94471dfb5574ec6803c52` `coupled/lib/07_a_gust_through_a_dandelion_field.glsl`, MIT, © 2026 Gökay Aydoğan. Idea taken: gust arrival grows linearly downwind and is shared by every subject.
- shader-skills `c6b9cbd0deab5a3ccc1bdc62285e6c07d9669e60` `skills/shader-art-coding/showcases/examples/example-meadow-wind/after.glsl`, MIT, © 2026 gokayfem. Idea taken: one wind drives every consumer, each with its own response time.

Because nothing was copied from them, no MIT notice applies. The Aether source at `5116264` was read for context, and nothing was extracted from it. No licence has been selected for the original code.
