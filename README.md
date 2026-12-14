# Aether Library

Reusable components for [Aether](https://github.com/naiduasn/Aether) films. This repository is in development. No packages have been released.

## L0.1 · One world, two stories

Share one lake and paper material between a glider reunion and a boat in clearing rain. Prepare both folded shapes, their motions, camera and sound presets, mist, sunlight and rain rings before freezing the package. The second film must require only project edits.

This repository owns component source, metadata, tests and provenance. Aether owns the loader, project format, examples and end-to-end checks. Existing Aether films remain standalone.

### Starter package `aether.starter` 0.1.0

Release candidate, unreleased. [aether-package.json](aether-package.json) is the package description and the interface proposal. Each folder under [components](components) holds a `component.json` and its Metal source. [presets.json](presets.json) stores named choices against exact component versions.

| Component | Kind | Origin |
| --- | --- | --- |
| `scene.interface` | Shared types, folded-triangle test, surface hooks | Windward `paper.metal`, `flight.metal` |
| `sunlight.light` | Sun elevation and daylight ramp with sky tints | Windward `light.metal` |
| `lake.surface` | Waves, reflection, glitter, foam, subject shadows | Windward `world.metal` `sea()`, `wave()` |
| `rain-rings.effect` | Rain rings that die away, attached to water | Native |
| `mist.atmosphere` | Distance haze and a drifting low layer | Windward `world.metal`, `vapor.metal` |
| `paper.material` | Folded paper appearance | Windward `paper.metal` `paper()` |
| `glider.shape` | Windward's folded glider | Windward `paper.metal` |
| `boat.shape` | Folded paper boat | Native |
| `flight.motion` | Weave, climb, sag, formation join | Windward `world.metal` `track()`, `rollAt()` |
| `bob.motion` | Heave, pitch and roll on the attached surface | Native |
| `camera.rig` | Chase or hold on a target | Windward `flight.metal` `shade()` |
| `sound.foley` | Wind, rain on water, lapping, paper rustle | Data-only binding to Resonance Foley |
| `sound.phrase` | Sampled phrase or chord | Data-only binding to Aether's pinned CC0 VSCO-2-CE manifest |

Every manifest records an identifier, kind, version, dependencies, the base.metal helpers it uses, capabilities it provides and accepts, controls with defaults, units and ranges, a test scene, preview cost, provenance with the Aether commit, file hash, lines and modifications, license status and a digest. The package digest covers `aether-package.json`, `presets.json` and the listed component folders. `studies/`, `fixtures/`, `tests/` and `tools/` are excluded.

[fixtures](fixtures) holds *Wait for Me* and *After the Rain* as project data. They share the lake, paper, mist, sunlight and camera components. They differ only in instances, presets, controls, attachments and cues. Each project pins the package digest and every resolved component digest.

### Check offline

```sh
python3 -m venv .venv
.venv/bin/python tools/aetherlib.py check
.venv/bin/python -m unittest discover tests
```

`check` validates every manifest, preset, digest, helper declaration and test scene, then composes both fixtures. The tests cover digest scope, tampering, attachment and capability rejection, range and version errors, parameter changes and the Studio S0.1 revision: moving `friend_enters` from 8 s to 9 s changes only the friend's flight constant and moves the strings and piano from sample 384,000 to 432,000. The final chord and both flutters follow the join. Sustains stop at the project boundary. Foley tails are trimmed and attacks outside the film are rejected. After reviewing a component change, run `tools/aetherlib.py seal` and then `tools/aetherlib.py lock` on each project.

### Handoff to Aether

Aether owns the loader. The reference composition in `tools/aetherlib.py` shows the intended contract:

1. Resolve `component@version` against the pinned package digest. Merge defaults, then the preset, then project controls. Director resolves `{"cue": ...}` values to seconds.
2. Emit `engine/base.metal`, then component sources in dependency order, each preceded by a `<Symbol>Controls` struct generated from its manifest's control order. Emit one `constant` per instance.
3. Define `surface_disturbance()` from effects attached to the surface and `surface_height()` from the surface plus disturbance. Then define `SceneData` and `shade()`: light, motions, camera, surface, folded subjects through their material, then atmospheres. Pass the result to `aether::Scene` with `engine/sample.metal` and `engine/finish.metal` unchanged.
4. Turn the sound plan into Resonance calls. Foley uses `resonance.foley`. Phrases use the sampler with Windward's pinned `samples.json`, checked by hash.

Pending in Aether, in order, after all L0.1 and L0.2 PRs complete:

- Compile the composed Metal for both fixtures. The Metal Toolchain was not available for this PR, so no shader has been compiled yet.
- Render matched moving shots of the extracted lake, paper and glider against Windward as a control. Check flicker, scale, shading and cost, and record `preview_cost`.
- Two-film acceptance: pending. Record this package digest and an Aether commit, render *Wait for Me* and then *After the Rain*, and compare the scored MP4s. If either film needs a shader edit or film-specific code, record the missing control here, revise the package and repeat both.
- Known limits to check visually: one surface per scene; at most two live rings per rain cell; subjects are not reflected in the water; the boat and glider share Windward's world scale.

## Development

Use small, offline checks. During the L0.1 parallel PR phase, defer all rendering, including previews, audio generation, GPU tests and render jobs in CI. Record pending visual and performance checks explicitly. The coordinator will schedule a single sequential verification pass after all related PRs complete.

No license has been selected for original code. Preserve provenance and applicable notices for adapted material.
