# Sky fill and lake reflections

Private Library 1.2B. The starter stays pinned to `7d07513e…`. Include
`aether.lighting@0.1.0` in the project's extensions and add one instance.
A new project lock is required. Loading the extension by itself leaves the
generated lighting path unchanged.

```json
{
  "id": "fill",
  "component": "skyfill.illumination@0.1.0",
  "controls": {
    "quality": 1,
    "ramp_start_s": 3, "ramp_end_s": 8,
    "sky_from": [1.4, 0.9, 0.7], "sky_to": [0.45, 0.6, 1.2],
    "environment": 0.35, "contact": 1, "reflection": 1,
    "local_gain": 1, "limit": 8
  }
}
```

Use the existing sunlight elevation, day and colour controls for the sun.
The independent smooth RGB ramp multiplies the sky seen by the camera,
atmosphere and world-space materials. Seconds accept cue bindings. Every
query uses the single shot's absolute shutter time, including wind, animated
ellipsoid radii, paper flutter, tracked poses and directed firefly pulses.
There is no previous-frame state. Camera placement, focus, timing and sound
stay with their existing owners.

* **Quality 0** or preset `lighting.preview` uses up to 24 water steps,
  soft proxy shadows, environmental reflection and camera glow. It omits
  reflected objects, reflected glow, local irradiance and secondary rays.
* **Quality 1** uses up to 512 primary steps, actual subject intersections
  toward the sun and local lights, and one reflected ray clipped against
  waves and the nearest subject. A reflected hit calls the same material
  as the camera. Wave detail includes the authored disturbances. Like the
  starter, receiver depth uses the trace octaves and rings affect normals.
  The sky reflection excludes the sun disc. Its energy enters through a
  single slope-filtered glint, substantially dimmer than the starter glitter.
  Glint and directional shadow strength fade smoothly over the last 1.15°
  of solar elevation. The camera sky keeps its visible sun disc during this fade.
* `environment` blends the authored water tint toward sky radiance.
  Folded paper already has a day/night palette. For both camera and mirror
  hits, multiply its shaded colour by a blend from white to the animated
  RGB multiplier, clamped per channel to [0, 2] before blending. White
  endpoints or zero environment leave the palette unchanged even under
  a black sky. This scales the whole baked paper response, including its
  markings. It needs no division by sky radiance. Matte, glow shell and
  botany already sample the sky.
* Local diffuse light is added after tinting. It uses the
  paper tint with fold attenuation, matte albedo, shell colour or plant
  part finish. Set `local_gain` to zero to remove all local irradiance while
  keeping visible emitters. The first `light_count` members of each group
  light receivers. All visible members can reflect. Zero `peak_intensity`
  removes a group completely. `limit` caps summed irradiance before albedo
  and division by π, and reflected glow before Fresnel, per channel.
  Camera glow retains its own emitter controls. HDR material and sun
  radiance can exceed one.
* `reflection` weights subjects and glow, preserving the underlying lake
  at zero. `contact` scales the lake shadow control. Ambient contact uses
  a spherical approximation in both modes. Ellipsoids use their rotated
  offset and current largest radius. Folded shapes use their pose and scale,
  plants their root and bound. The full sun test uses actual geometry.

Only lake.surface is supported. This is an above-water model. Underwater
views, multiple bounces, refraction, volumetric light transport and shadowing
between arbitrary subjects by the sun are outside this component. Local rays
check geometry and source height. They can cross intervening wave crests.
Reflection visibility samples up to 96 steps over 200 m and can miss thin
crests. The far horizon blends into the sky. Pixel footprint uses the
rig focal control and Director width, or 960 on legacy projects. Directed
cameras use the live focal with engine `20f30c9`. A reflected fly's core
uses the camera-to-water distance plus the source distance projected onto
the outgoing ray. The visibility interval starts strictly at the water
point and ends at the nearest blocker. This footprint approximates a flat
mirror locally and ignores focusing by curved waves. Check silhouettes, especially
where a reed or a partially submerged hull crosses a bright reflection.

## Offline evidence

At private baseline `37cad71` and Director `3fa7163`, the review pack's
Ferry A composed to 57,171 Metal bytes and Signal A to 67,422. Signal
applied local irradiance at six geometry sites and none on paper or water.
The old lake used a fixed sky tint and an XZ shadow independent of height.
The tests freeze earlier source and pin hashes. The analytic fixture uses
a flat lake, an eye at (0, .6, −3), mirror point (0, 0, −1), one lamp at
(0, .3, 0) and a removable sphere at (0, .15, −.5). Its radius is .095 m.
The eye can see the lamp directly with the sphere in place.

Run from the private Library root. Point AETHER at the clean matching
engine checkout, WATCH at the connected review pack's watch folder and
BUILD at a private scratch parent. The reviewed inputs reference the engine
commit above. A new engine needs its own reviewed project binding before
preservation checks. Use Python with Apple's clang++, SIMD and Metal tools.

```sh
export LIBRARY="$PWD" PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$AETHER:$AETHER/resonance/src"
export RUN="$(mktemp -d "$BUILD/light.XXXXXX")"
export TMPDIR="$RUN"
rtk python3 tools/aetherlib.py check
rtk python3 -m unittest discover -s extensions/lighting/tests
rtk python3 extensions/lighting/proof.py "$WATCH" "$RUN/inputs"
rtk python3 extensions/lighting/verify.py "$RUN/inputs"
```

The recipe creates 22 pinned inputs including both A/B takes of Ferry
and Signal, their baselines, isolated switches and the four occupancy
and power controls. It compares sound plans within each take. Verification
uses Director prepare with seek checks, compiles eight scenes with the
engine front and back ends, then tests archive restoration of both full A
projects into independent empty caches. No media is produced.

At 2 m eye height, 64 azimuths at each of four slopes and one shutter
time gave a worst full-quality depth error of 0.24% against a 4 mm march.
Preview reached 15.59% at slope −.015 and missed the first crest by over
2% on 36 of 64 rays. At **0.6 m eye height**, slope −.015 and three times,
one of 192 full-quality rays landed 6.825 m late (28.38%). These are
sampled errors. Both the finite march and reference can miss narrow tips.

The reflected-ray test compares spheres before and beyond broad crests.
The independent review's denser 2 mm scan found 10 leaks in 109 crest
crossings, with underwater intervals of 16–114 mm on the missed rays.
This remains a limitation for grazing angles, tall waves and thin crests.
The primary and reflected depth searches are unchanged in this revision.

The camera and mirror paper probes exercise two differently scaled
gliders at seven times. The flat-water footprint probe uses one fly
150 m from camera to water and 50 m farther along the outgoing ray,
with a 0.001 radian pixel and no glow clipping. Across 64 subpixel phases
the direct and reflected energy ranges were both 0.702–1.372 times the
analytic source energy. Filtering only the outgoing leg gave 0–15.383.
This checks the core width and sampling variation. It does not cover
a halo cut by the waterline or animated multi-source flicker.

The single-ray green change at peak was 1.44572 open, zero blocked and
0.00006615 from local light alone. These are CPU diagnostics, independent of encoding and exposure.

## M2 comparison after review and merge only

Run sequentially from the engine root using the same variables and a fresh
RUN. Use the original unmodified inputs for both cold and warm checks.
The script below makes scored full-length films, a repeat with receipt
comparison, short matched edits and lossless decoded inspection frames.

```sh
cd "$AETHER"
set -eu
lighting_take() {
  name="$1"; out="$RUN/$2"; shift 2
  rtk uv run --frozen --project resonance python -B -m director.preview \
    "$LIBRARY" "$RUN/inputs/$name.json" "$out" --seeks --width 960 --samples 2 \
    --instruments "$AETHER/examples/windward/music/instruments" "$@"
}
for take in ferry-A signal-A ferry-B signal-B; do
  for mode in base full; do
    lighting_take "$take-$mode" "$take-$mode"
  done
  rtk proxy cmp "$RUN/$take-base/score.wav" "$RUN/$take-full/score.wav"
done
lighting_take ferry-A-full repeat --expect "$RUN/ferry-A-full/receipt.json"
for take in ferry-A signal-A; do
  frames=144:216
  if [ "$take" = signal-A ]; then frames=156:228; fi
  for mode in full fast mirror_off local_off contact_off dusk; do
    lighting_take "$take-$mode" "$take-loop-$mode" --frames "$frames"
    rtk proxy cmp "$RUN/$take-loop-full/range.wav" "$RUN/$take-loop-$mode/range.wav"
  done
done
for state in open-on open-off blocked-on blocked-off; do
  lighting_take "control-$state" "control-$state" --frames 0:24
  rtk proxy cmp "$RUN/control-open-on/range.wav" "$RUN/control-$state/range.wav"
done
for movie in "$RUN"/*/*.mp4; do
  rtk proxy ffmpeg -v error -i "$movie" -vf 'select=eq(n\,2)+eq(n\,24)+eq(n\,48)+eq(n\,168)+eq(n\,192)+eq(n\,204)' \
    -fps_mode passthrough -frame_pts 1 "${movie%.mp4}-%04d.png"
done
```

Compare identical frame numbers at full speed and frame by frame. Ferry A
lands on 168 and B on 192. Track the seed, waterline and deck through both.
Signal turns at 120 and reaches the chosen group at 204. Compare both
banks and isolate the mirror, illumination, contact and sky edits. Inspect
control frame 2 for a visible lamp and the blocked mirror. Check decoded
stereo and frame timing, then compare receipt plan, onset, stem and PCM
hashes within each matched take. The authored A/B edits intentionally
differ in cue timing or pan. Record wall time, startup and timing.json
phases separately for first run, repeat and 72-frame loops. Record both
commits and retain inputs, receipts and decoded frames privately. No GPU
cost, speedup, sound identity or artistic acceptance is claimed pre-merge.
