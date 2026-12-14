# `aether.connected` 0.1.0 · Wind and Water interactions

This is an opt-in extension for shots that Aether's Director directs. A gust lifts a seed onto a moving boat, a pebble skips and sinks, and a glider turns toward the light. The project file says what happens and when. Director resolves events into one schedule, and this library turns that schedule into poses, rings, wind and sound. The starter package and every L0.5 extension are unchanged. Projects without `connected` compose byte for byte as at `08e5d17`, including the 960 px glow assumption.

Status: release candidate, unreleased. No render, GPU timing or decoded film yet. See [Pending](#pending).

## Ownership

| Director (Aether, `director/connected.py`) | Library (this extension, `tools/aetherlib.py`) |
| --- | --- |
| `connected.events`, `tracks`, `locks`, `pans` and top-level `choices` | The action formulas, on the CPU and in Metal |
| Event times, dependency order, cycles and contiguous actions | Anchors on subjects, surface height and normal queries |
| Frames and samples resolved from one clock | Contact positions, rings, wind on plants and glow width |
| The world v1 handed to the library, plus checks on what comes back | Compose, with events and omissions returned for the receipt |

A project with `connected` must name `aether.connected@0.1.0` and must be composed with a world. `compose(project)` without one raises `connected project needs a Director world`. It is never composed as a legacy project.

## World v1

```json
{"version": 1, "width": 960, "order": ["…every instance id…"],
 "cues": {"gust": 3.0, "lift": 3.5, "land": 7.0},
 "tracks": {"seed_rest": [
   {"kind": "settle", "start_s": 3.5, "end_s": 7.0, "height_m": 0.35,
    "target": {"instance": "boat", "anchor": "deck", "offset": [0, 0, 0]}},
   {"kind": "ride", "start_s": 7.0, "end_s": 12.0, "target": {"instance": "boat", "anchor": "deck", "offset": [0, 0, 0]}}]},
 "contacts": {"land": {"time_s": 7.0, "subject": "seed_rest", "target": {"instance": "boat", "anchor": "deck", "offset": [0, 0, 0]}}}}
```

- `compose(project, pkg=None, pinned=True, world=None)` returns the usual `metal`, `sound`, `controls` and `lock`. For a connected project it adds:
  - `events`: each contact as `{id, time_s, subject, target, position_m}`, sorted by time;
  - `omitted`: `[{instance, component, reason}]`;
  - `world`: the world it consumed.
- `resolve(project, pkg, world=None)` returns the active instances.
- `sample_pose(project, pkg, world, instance, anchor="origin", offset=(0,0,0), t=…)` returns `{pos, right, up, fwd}` in world metres, +Y up. It is the CPU reference. It covers `lake.surface` with contact rings, `bob.motion`, `rest.motion`, the anchors below and every action. Anything else raises `no CPU reference for …`.
- Instance controls `{"cue": …}` resolve against `world.cues`. A sound's seconds control may bind `{"contact": id, "offset_s": …}`. If that contact is not in the take, the sound is left out and listed in `omitted`. Its ring disappears with it, because rings come from the same contacts.
- `{"choice": name, "values": {…}}` picks by the project's top-level `choices`. Director pre-resolves these; values that are already resolved pass through unchanged.
- `tools/aetherlib.py compose|lock PROJECT [WORLD]` defaults to `examples/worlds/<name>.json` beside an example.

### Anchors

Anchors are data in [aether-extension.json](aether-extension.json): `origin` for every subject or motion; `boat.shape` `deck`, inside the hull just above the waterline (the lake passes through the open hull), scaled by `scale_m`; `hover.motion` and `firefly.emitter` `center`, the group's fixed centre. A surface target uses anchor `surface` with the world X and Z in `offset`; its height and normal are sampled at the action's end.

### Actions

Times are absolute seconds. Each action starts at the previous pose. Settle and turn inherit the incoming velocity. The composer uses the declared velocity at a release or sink endpoint, a backward difference over at most 1 ms at a ride or skip endpoint, and a central difference (±1 ms) elsewhere. A bounce changes velocity on contact. Release and sink set their own outgoing velocity. The composer writes entry states and fixed end points from the CPU reference into the shader. Metal evaluates moving targets at shutter time.

| Kind | Motion | After `end_s` |
| --- | --- | --- |
| `settle` | Hermite from the entry pose and velocity to the moving target, matching its velocity. A `height_m` sin² arc. The frame blends to the target's. | follows the target |
| `ride` | the target anchor's pose | holds the pose at `end_s` |
| `turn` | Hermite through the target point, leaving at `speed_mps` (default: entry speed) toward it. The frame blends to the heading. | coasts |
| `skip` | linear across, `4·height_m·u(1−u)` up, meeting the surface point exactly | the next skip or sink |
| `release`, `sink` | the entry pose moving at `velocity_mps` | holds |

A track that depends on itself through its targets, a skip without a successor, a turn from rest without `speed_mps` and a contact that no settle or skip reaches are all rejected before any Metal is written.

### Rings, wind and width

- `contact-rings.effect` attached to the lake adds a ring at each contact on that surface. A ring starts strictly after its contact, so a contact's height never includes its own ring. The composer defines `scene_contact_count()` and `scene_contact(i)`.
- A plant's `wind_mps` may bind `{"wind": "<wind.field instance>"}`. The composer then defines botany's existing `BOTANY_LOCAL_WIND(c, t)` hook around `botany.geometry`. It samples the shared field at the plant's root, in the plant's frame, at shutter time, so a gust bends plants when it arrives. Plants without a binding keep their fixed vector. Botany is unchanged at 0.5.0. A component without such a hook rejects the binding.
- Firefly glow uses `world.width` for the pixel footprint. Legacy projects keep 960.

## Components

| Component | Kind | Notes |
| --- | --- | --- |
| `track.interface` | interface | `track_settle`, `track_turn`, `track_skip`, `track_glide`, `track_at`, frame helpers |
| `rest.motion` | motion | fixed position, heading and roll; the base before a track |
| `contact-rings.effect` | effect | presets `contact-rings.pebble`, `contact-rings.seed` |

## Examples

Each example's world was produced by Aether's `director.connected.prepare` at PR #40 (`f19771e`), width 960. Revisions are project edits only:

| Project | Edit | Result |
| --- | --- | --- |
| [the-last-ferry.json](examples/the-last-ferry.json) | `cues.gust` 3 → 4 | lift 4.5 s, landing 7 → 8 s, note at sample 336,000 → 384,000, rustle 144,000 → 192,000; boat, camera and lapping unchanged; four seconds aboard |
| [skipping-stones.json](examples/skipping-stones.json) | delete `connected.tracks.pebble_hand[2]` | sink starts at the second touch, rings 3 → 2, `tap3` omitted, earlier flight and taps unchanged |
| [the-signal.json](examples/the-signal.json) | `choices.side` left → right | approach identical through the fork, then a turn to the right group; lights and chime pan swap; camera unchanged |

## Checks

```sh
python3 tools/aetherlib.py check
python3 -m unittest discover -s extensions/connected/tests
AETHER_ROOT=/path/to/Aether extensions/connected/tests/run.zsh
```

`run.zsh` compiles the composed `track_*` functions as C++ in float, using Apple's simd. It compares them with `sample_pose` at every join (±1 ms), at interval midpoints and at 50 uniform times. With `AETHER_ROOT`, it also compiles each full composed scene with `xcrun metal -Werror`. No GPU is used. Measured agreement: at most 6.0e-7 m in position and 4.2e-7 on any axis.

The tests cover the following:

- Legacy projects compose exactly like the `08e5d17` composer.
- World shape rejections, bad tracks, bindings and cycles.
- Each of the three revisions: sample positions, locks, unchanged controls and poses, and contacts on the water.
- Ring and tap omission, velocity continuity at the tested settle and turn joins, seek repeatability, the moving deck evaluated in Metal, and wind and width codegen.


## Pending

These checks wait for the coordinator's sequential pass after the related PRs merge:

- Render each original and revision.
- Check the seed against the hull, the pebble against the water line and the rings at the contact points frame by frame.
- Record `preview_cost`.

Known limits:

- Preservation pins, packs and restores connected projects only with an explicitly supplied, clean Aether checkout at the project's engine commit. It recomputes the world from the project and pinned packages. See [preservation](../../preservation/README.md#connected-projects-opt-in-director). Without that checkout it refuses them.
- `deck` is placed for the default hull proportions.
- Frames blend by normalized lerp, which is not suitable for a half turn.
- The surface normal for a surface target uses a 5 cm difference.
- Plants sample wind at their root only.

Water and light:

- The lake receives sunlight and sky only. Firefly light (`scene_emitter_light`) reaches geometry hits but not the water, and the lights are not reflected in it. In *The Signal* the fork reads through the flies' own glow, not through their reflection.
- Adding reflection would need a lake hook for emitter radiance. That is a rendering change outside this release and is recorded for a later decision.
- Subjects, including the boat and seed, are still not reflected.

Original code, license unselected.
