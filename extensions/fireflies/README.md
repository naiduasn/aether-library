# `aether.fireflies` 0.1.0 · fireflies and synchronized light (L0.5D)

An opt-in extension. One light flashes and a group answers it: each fly falls into the hero's rhythm after a delay, holds the lock, then lets go, and its phase never jumps. Built for *The Last Firefly* (one light answered by a meadow) and *One Wish* (a valley drawn together as a seed passes), and usable for any group of small lights.

It lives outside the starter package and loads through the shared L0.5A loader (`tools/aetherlib.py`), after the `aether.interface` 0.1.0 extension it requires. The `aether.starter` 0.1.0 digest `sha256:53cae806…0219`, the starter films, the interface examples and their locks do not change. `check` fails if they do.

| File | Purpose |
| --- | --- |
| [aether-extension.json](aether-extension.json) | Manifest in `aether.extension/0.1`: requires the starter and `aether.interface`, adds the kinds `emitter` and `group-motion`. |
| [components/firefly.emitter](components/firefly.emitter) | Emission only: pulse, group phase lock, directed pulse, visible glow, surface illumination. |
| [components/hover.motion](components/hover.motion) | Movement only: bounded wander around stable homes. Can be replaced by any motion. |
| [presets.json](presets.json) | `firefly.last-firefly`, `firefly.one-wish`, `firefly.free-twinkle`, `hover.meadow`, `hover.valley`. |
| [examples/](examples) | *The Last Firefly* and *One Wish*: full scenes with light, camera and hit/0.1 geometry, cued and locked. |
| [fireflies.py](fireflies.py) | Preset checks using the shared resolver’s emitter rules, and generated controls for the CPU and compile checks. |
| [check/](check) | Offline Metal compile of the sources and of both composed examples, and a CPU build of the same `.metal` sources through Apple `simd` with assertions. |
| [test_fireflies.py](test_fireflies.py) | Serial tests that render nothing. |

## API

The host emits a `FireflyControls` and a `HoverControls` struct in manifest control order, as the starter does for each `<Symbol>Controls`. `fireflies.py emit DIR` writes them. The sources need only `metal_stdlib`. They call no `base.metal` helper and include nothing.

```metal
FireflyState firefly_pulse(constant FireflyControls& c, int i, float t, float distance_m);
FireflyState firefly_pulse_directed(constant FireflyControls& c, int i, float t, float distance_m, float3 home);
float3 firefly_glow(constant FireflyControls& c, float3 o, float3 d, float3 pos, float intensity, float pixel_rad, float depth);
float3 firefly_illuminance(constant FireflyControls& c, float3 p, float3 n, float3 pos, float intensity);
int firefly_part(constant FireflyControls& c, float3 o, float3 d, thread const float3* pos, thread const float* intensity, float pixel_rad, float depth);

float3 hover_home(constant HoverControls& c, int i);
float3 hover_position(constant HoverControls& c, int i, float t, float3 carry_m);
```

- **Units:** metres, Y up. `t` is absolute film time in seconds; pass each shutter sample its own time. Every time control (`hero_start_s`, `lock_s`, `release_s`, `pulse_s`) takes absolute seconds or a cue with an optional `offset_s`; both compose to the same bytes. Colour is scene-linear. `intensity` is the illuminance at 1 m on a facing surface.
- **Identity:** fly `i` in `[0, count)`. Fly 0 is the hero. The `seed` and `i` fix every fly's rhythm, answer order and phase, so the result is stable across runs. Flies outside the range are dark.
- **Parts:** fly 0 is the part `fly.hero`, with tags `hero` and `firefly`. Flies 1 to 63 are the part `fly`, with the tag `firefly`. `count` is at most 64, so every fly has an id and nothing is shared. `firefly_part` returns the index of the fly whose glow is strongest along a camera ray, or -1 when none adds at least 1/512 of visible glow. A tie goes to the lower index. It takes the same `o`, `d`, `pixel_rad` and `depth` as `firefly_glow`. The motion supplies positions, not the emitter, so the host passes `pos[i]` and `intensity[i]` for the flies `0..count-1` at the frame's time, exactly as it does for `firefly_glow`. The index is the part id. Glow, illuminance and the picture are unchanged.
- **Purity:** each function depends only on its arguments. It keeps no state and never wraps the clock, so seeking, repeating a frame and sampling in any order all give the same bits.
- **Separation:** `hover_*` takes no light input, and `firefly_*` computes no positions. Changing a light cue cannot move a fly.

### Composition

`tools/aetherlib.py` composes every `emitter` instance with the `group-motion` it attaches. Scenes without an emitter compose exactly as before.

```metal
float3 scene_emitter_glow(float3 o, float3 d, float t, float pixel_rad, float depth);  // sum over count
float3 scene_emitter_light(float3 p, float3 n, float t);                               // first light_count
int scene_emitter_part_<instance>(float3 o, float3 d, float t, float pixel_rad, float depth);  // only with part_hooks=True; one per emitter, -1 for none
// in shade(): after a geometry hit is shaded
    col += albedo * scene_emitter_light(w.p, w.n, t) / PI;   // albedo control of the shading, else 0.5
// after the atmospheres, before return
    col += scene_emitter_glow(ray.o, ray.d, t, 1. / (focal * 960.), depth);
```

`compose(project, part_hooks=True)` also emits `scene_emitter_part_<instance>`, for tools such as an object-ID pass. It is off by default, so every project still composes to the same bytes, and `shade()` never calls it, so it changes no pixel. It builds the arrays `firefly_part` needs from the same positions and intensities as the glow loop, and returns the fly index, which is the part id, or -1. Part ids belong to one emitter, so each emitter instance has its own function, and a scene with two emitters has two.

Each member takes `pos = <motion>_position(i, t, 0)` and `distance_m = |home(i) - home(0)|`, fixed for the shot, so the answer delay never drifts. A host that integrates wind (L0.5B) or uses an L0.5F motion calls the same entries itself and passes its own `carry_m` or `pos`.

## Model

**Pulse.** Each cycle holds one flash of `flash_s`: a sin² bump that peaks at `rise_fraction`. Between flashes the level rests at `rest_level`. The hero starts dark and begins its first flash at `hero_start_s`.

**Phase lock.** The phase counts in cycles, and `fract()` gives the position within a flash. Each responder runs freely at its own rate, which can differ from `period_s` by up to ±`period_jitter`. It answers at `L = lock_s + delay`, where `delay = distance_m / wave_mps + answer_spread_s · unit(seed, i)`. This makes the answer spread outward from the hero like a wave. From the moment `L`, the gap to the hero's phase, `answer_lag_s` behind, is fixed to the nearest whole cycle. A smoothstep weight over `lock_ramp_s` closes that gap. Release begins at `release_s + delay`. From there the phase continues at the fly's locked value and its rate eases back to its own over `release_ramp_s`. Every branch meets the previous one at its boundary, so the phase never jumps.

The phase never runs backward if `lock_ramp_s ≥ 2 · period_s` with `period_jitter ≤ 0.15`. `fireflies.py` enforces both. A responder's level is scaled by `idle_gain` until it answers. It then stays fully awake, through release as well.

**Directed pulse.** `firefly_pulse_directed` adds one authored flash at absolute time `pulse_s`. It leaves `pulse_origin` at `pulse_mps`, as a plane front along `pulse_dir`, or outward in every direction when `pulse_dir` is zero, and reaches each fly by its fixed home. Each fly gives a sin² flash of `pulse_width_s` at `pulse_gain`, and the brighter of the flash and the rhythm sets the level. It lights dark idle flies and never changes the phase or the lock. `pulse_gain` 0, the default, leaves `firefly_pulse` unchanged bit for bit.

**Glow is not light.** `firefly_glow` adds radiance along a camera ray: a Gaussian core of `body_radius_m`, widened to the pixel footprint so an unresolved fly keeps its energy and dims as 1/distance², plus a `halo_m` halo scaled by `halo_gain`. It is hidden behind `depth` and capped at `glow_max`. `firefly_illuminance` is the only function that lights a surface. It uses inverse square and cosine, is clamped closer than `light_near_m` and falls smoothly to zero at `light_range_m`. The halo never lights anything. Setting `hero_gain` to 0 leaves an invisible conductor that only keeps the beat.

**Cost bounds.** Glow tests at most `count` ≤ 64 points per ray, and each test is culled beyond 4 halo radii. Illumination uses at most `light_count` ≤ 8 lights per shaded point, starting with the hero. A hover sample costs 5 hashes and 6 sines.

## Presets and reuse

| Example | Motion | Light | Cues |
| --- | --- | --- | --- |
| [The Last Firefly](examples/the-last-firefly.json) | `hover.meadow`: a 10 m by 9 m meadow from 1.5 m in front of the origin, hero nearest. The untargeted camera sits 0.6 m behind it, so the whole group is ahead and the hero and a matte seed head stay in frame. The hero lights the seed head. | `firefly.last-firefly`: 48 flies, dark meadow (`idle_gain` 0), bright hero, slow 1.5 m/s answer, lag 0.2 s | `first_light` 3 s, `meadow_answers` 14 s, `let_go` 38 s |
| [One Wish](examples/one-wish.json) | `hover.valley`: 60 m valley, slow drift, wide camera. A seed (hit/0.1 geometry) crosses at 6 m/s. | `firefly.one-wish`: 64 free-twinkling flies, invisible hero, 6 m/s answer. A directed pulse along +x runs 6 m behind the seed. | `seed_crosses` 12 s (hero and pulse 4 s earlier), `wish_made` 22 s |

`firefly.free-twinkle` never locks within a film. It gives ambient fireflies for any scene.

## Integration

- **L0.5A loader and hit/0.1.** Loaded with `aetherlib.Package(extensions=["aether.fireflies@0.1.0"])`, which loads `aether.interface` first. Sealed with `tools/aetherlib.py seal aether.fireflies` and locked with `tools/aetherlib.py lock`; the examples pin the starter and both extension digests. The kinds `emitter` and `group-motion` are new, never replacements. The loader enforces the emitter's `count` and `light_count` controls and its `motion` slot. `glow.shading` gives emissive *surfaces*; this extension gives point emitters, and its light reaches any hit/0.1 geometry.
- **L0.5B wind.** `hover_position` takes `carry_m`, a displacement in metres. B's `wind_velocity` and `wind_lagged` return velocity, so the host or an adapter integrates it. The composer passes zero.
- **L0.5F motion.** Any motion can supply `pos`. F's `meadow_motion::evaluate` gives a grid slot per member, so its central slot can serve as the hero. Take `distance_m` from slot distance × spacing. No adapter is included.
- **L0.5C/E ground and plants.** Grass and terrain receive `firefly_illuminance` in their own shading. The meadow preset is placed for that ground but samples no height; offset `center` or `carry_m` instead.

## Checks

```sh
.venv/bin/python tools/aetherlib.py check
.venv/bin/python extensions/fireflies/fireflies.py check
.venv/bin/python -m unittest discover -s extensions/fireflies
AETHER_ROOT=/path/to/Aether extensions/fireflies/check/run.zsh
```

`run.zsh` generates the controls structs and compiles both sources with the Metal front end (`-std=metal3.0 -Werror`). A small kernel calls every entry through `constant&`. With `AETHER_ROOT` set, it also composes both examples through the shared loader, prepends Aether's `engine/base.metal` (checked against the package's sha256) and compiles them. It then compiles the same sources as C++ and checks:

- **Hero:** dark before `hero_start_s`, exactly 10 flashes in 10 periods, and a peak at `rise_fraction · flash_s`.
- **Count:** flies outside `[0, count)` stay dark, every fly inside lights, and intensity never exceeds `peak_intensity · max(hero_gain, 1)`.
- **Delay:** the same fly locks later at 20 m than at 0 m, and releases later too. A dark meadow stays dark until the answer arrives.
- **Lock:** after the ramp, every responder sits within 0.001 cycles of the hero minus `answer_lag_s`. Before the lock fewer than a third share the phase; well after release more than half have drifted apart.
- **Continuity:** with 1 ms steps through lock, release and an early release, the phase always advances and never jumps, and the level never steps. Checked on the defaults and both film presets.
- **Seek:** evaluating backward reproduces the forward values bit for bit, for light and for positions.
- **Motion:** changing every light cue changes the light but not a single position. Wander stays inside `wander_m` and `lift_m`, homes stay in the box, and `carry_m` adds exactly.
- **Directed pulse:** off, it is bit-identical to `firefly_pulse` for every fly on the defaults and both film presets. On, the peak arrives `distance / pulse_mps` after `pulse_s` along a plane front and radially, a dark idle fly flashes once and only then, phase and lock are unchanged, flies outside the count stay dark, and seeking at t ≈ 500 s reproduces the same bits.
- **Glow and light:** `halo_gain` changes the glow but not the illuminance. Illuminance follows inverse square, is zero facing away and beyond range, and stops rising inside `light_near_m`. Glow is capped, hidden behind depth and behind the camera, and dims as 1/d² when unresolved.

The checks were tested against deliberate faults, and each one fails as expected: a naive phase mix, a release that skips the anchor, a halo that lights, a missing wave delay and a missing count gate. A delay-free directed pulse is caught as well. The Python tests cover loading through the shared loader, the composed glow and geometry light, absolute times against cues, the camera framing of the meadow, and the rules and inputs: release before lock, a short lock ramp, a long flash, `light_count` above `count`, values out of range, wrong types or NaN, unknown controls or cues, a cue on a non-time control, a wrong version, a missing attachment, a preset for the wrong component, a tampered source, a project that does not opt in to either extension, a stale pin, an emitter without `light_count`, and unchanged starter compositions.

## Provenance

Original code. Recorded in each manifest:

- **Reference only:** `gokayfem/glsl-studies` @ `1dd7db63d48a661fd8d94471dfb5574ec6803c52`, `collective/lib/01_fireflies_finding_a_rhythm.glsl` (sha256 `fc555dbd…eb942`, MIT, Gökay Aydoğan). Two ideas were taken from it: a per-fly phase pulled toward a group phase, and a bright flash over a dim rest. No code, constants or tables were copied, so no notice is required. Upstream mixes phase linearly, which jumps when the lock changes, and wraps time every 3 s. It bakes 106 screen-space positions and uses an `exp2(cos)` pulse, a Hoskins float hash and an ACES fit. None of that is used here.
- **Adapted:** `fmix32` from `aappleby/smhasher` @ `07bb4de10a63e8cc2e1724865454eba635742383`, `src/MurmurHash3.cpp` lines 68–77 (sha256 `30f121ed…63e4e`). It is in the public domain. It was renamed per component (`firefly_fmix`, `hover_fmix`) and is credited in each source header. Integer hashing gives the same bits on the CPU and the GPU, with no fast-math `fract` drift.

License for original code: unselected, as for the starter.

## Deferred under the hard hold

The hard hold forbids renders, previews, GPU runs and timing. The coordinator's sequential pass after all L0.5 PRs merge should cover:

1. Render both composed examples. Seek from N+48 to N and compare decoded frames exactly.
2. Visual checks: unresolved flies at 20 m and beyond (no shimmer from the core widening), the halo against mist, grass lit by `light_count` flies, and the hero reading as "one light" against 47 dark responders.
3. Frame time at 960×402 with 2 shutter samples and 64 flies, recorded in `preview_cost`.
4. GPU/CPU parity of `firefly_pulse` on a few samples. The hash is integer-exact; the transcendental functions may differ by an ulp.

## Limits

- Flies do not interact. The lock is directed from the hero, not emergent Kuramoto coupling, so the lock time is authored and exact.
- There are no shadows from firefly light, and only `light_count` flies light surfaces. The rest are visible glow only. The composer lights hit/0.1 geometry only; paper and the lake do not receive firefly light.
- Glow is added after the atmospheres, so mist does not dim it. The engine does not give `shade()` the frame width, so the pixel footprint assumes the 960 px preview; larger frames see an unresolved fly over a few pixels.
- There is no wing or body geometry. A body can be added with A's geometry contract, using `firefly_pulse` for its emissive mask.
- `hover.motion` is a bounded wander, not flight. It has no collision or terrain following.
