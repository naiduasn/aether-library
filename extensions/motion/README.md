# meadow.motion 0.5.0

Opt-in Metal performance for a solo subject or a group of up to 25. The local
[description](component.json) lists controls in ABI order, bounds, defaults and
presets. No geometry, light, colour, sound, scene hooks or starter dependencies.
This folder does not register anything with the starter composer or catalog.

## Use

From this directory, run `python3 -B bind.py` for a standalone Metal translation
unit with callable examples. In a host that already supplies metal_stdlib and
`using namespace metal;`, append `bind.fragment()` once and emit
`bind.instance(path)` as the validated Controls expression. Both helpers consume
trusted local source and metadata. Only pass data to resolve/instance.

```metal
meadow_motion::Sample s = meadow_motion::evaluate(
    controls, subjectID, slot, shutterSeconds, windStart, windEnd);
```

- Sample absolute shutter seconds, including subframes. Negative time holds the
  initial pose. Use finite, film-scale times (tested on short shots). Resolve
  director cues to absolute release_s and gather_s before binding.
- Inputs use world metres, Y up. Read position in m, velocity in m/s and the
  orthonormal right, up, forward columns. Positive heading turns +Z toward +X.
  Yaw follows heading plus signed rotor turns. Pitch optionally follows climb
  with a 0.2 m/s soft floor on horizontal speed. Hover, vertical descent and
  backwards drift keep authored yaw. Flutter rolls the entire pose about
  forward. It does not articulate wings.
- Each subjects pair is [uint32 identity, slot]. Persist both across edits.
  Slot -1 is solo. Slots 0…24 index a row-major XZ grid centred on 12.
  The phase uses only seed and identity. Adding, removing or sorting members
  leaves retained paths unchanged. Different IDs can share a phase.
- Supply two fixed wind_mps vectors (each axis −50…50 m/s in the binder).
  The first is sampled at release. Motion accelerates from rest for ramp_s,
  then wind changes linearly over transition_s to the second velocity and
  holds. Position integrates this curve exactly. Substituting a fresh sample
  at each shutter invalidates the velocity derivative. Pass zeros for calm.

### Reuse

[examples.json](examples.json) drives both demonstrations. In One Wish,
`seed_release_91(t)` holds at 12 m until 1.25 s, spins up to 2.3 Hz and
descends through a strengthening crosswind. Set radius_m and spin_hz to zero
for simple drift, or use petal for a fluttering fall. In The Last Firefly,
`firefly_gathering_73(t)` occupies the central slot while eight companions
close from 1.4 m to 0.32 m grid spacing between 3.5 and 6.5 s. They share
forward travel and retain independent hover. Use crossing for faster directed
flight. Timing of light responses belongs to the caller.

### Limits and integration gates

The group is a contracting formation with a shared trajectory, not a boids
simulation. There is no collision, terrain, landing or aerodynamic solver.
Relative to a moving cell, horizontal deviation is bounded by twice radius_m
plus sway_m, vertical deviation by sway_m. For shared controls and wind,
horizontal centre separation is at least spacing_m − 4 × radius_m − 2 × sway_m
in exact arithmetic (0.16 m for meadow). Leave clearance for subject dimensions
and float precision, particularly far from the origin. The centre can travel
indefinitely. Acceleration can step at cue boundaries.

Optional [wind_adapter.metal](wind_adapter.metal) adds
`meadow_motion::in_wind(controls, subjectID, slot, shutterSeconds, field)`.
Append after both the fragment and L0.5B's wind_velocity with default constant
WindControls. It samples the fixed origin at release and at the end of the
transition. Short gusts and spatial variation along the path can be missed.
The adapter is isolated from standalone builds. Recheck the merged wind API
and validate field bounds before adoption. Bind the local Sample to the
shared pose and register through L0.5A only after confirming its final schema.
No other checkout is required.

## Verification and origin

```sh
python3 -B test_motion.py
python3 -B bind.py | xcrun -sdk macosx metal -x metal -c -o /dev/null -
```

The serial macOS test compiles the emitted source with Clang and Apple CPU SIMD,
mapping Metal vector constructors and using a synthetic wind provider. It checks
repeat/seek, cue continuity, velocity, rotor period, basis degeneracy, flutter,
spacing, seed changes, wind timing and invalid data. Offline compilation checks
Metal syntax. GPU agreement, decoded motion, visual quality, cost and film
integration remain deferred to the coordinator.

Original code, license unselected. The Aether 5116264 discovery inventory's
winged samara and firefly rhythm entries suggested separate descent and group
timing. No external code, assets or starter implementations were adapted.
See [study provenance](../../studies/PROVENANCE.md) for the reference pins.
