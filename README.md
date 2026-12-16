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

Every manifest records an identifier, kind, version, dependencies, the base.metal helpers it uses, capabilities it provides and accepts, controls with defaults, units and ranges, a test scene, preview cost, provenance with the Aether commit, file hash, lines and modifications, license status and a digest.

### Named parts

Every subject names its parts, so a tool can point at a wingtip rather than the whole glider. A kind with `"parts": true` (`shape`, and `geometry` in `aether.interface`) must list `parts` in its manifest. Each entry has an `id`, or an `ids` range such as a run of ribs. It also has a dotted snake_case `name` such as `wing.right.tip` and optional `tags` such as `wingtip`. IDs run from 0 to 63 and are never reused or renumbered, so later versions only add IDs. Left and right are the subject's own sides, along `Pose.right`. The shape reports the part it hit in `PaperSample.part`, and geometry reports it in `SurfaceHit.part`. A miss is recognized by `t`, not by `part`. Kinds with no part field in their output, such as `surface` and `emitter`, provide `int <symbol>_part(...)` instead, and `check` requires it once the manifest names parts. Painted markings that have their own names take precedence over the panel beneath them. `check` rejects a missing list, reused IDs, IDs outside 0 to 63 and bad names or tags. Reporting a part changed no rendered pixel in either starter film. The package digest covers `aether-package.json`, `presets.json` and the listed component folders. `studies/`, `fixtures/`, `tests/` and `tools/` are excluded.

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

## L0.3 · Offline catalog

[catalog/aether_catalog.py](catalog/aether_catalog.py) indexes a package so Studio and its AI assistant can find, inspect and add components through one JSON entry point, `query(catalog, request)`. The CLI wraps the same call.

```sh
.venv/bin/python catalog/aether_catalog.py search rain
.venv/bin/python catalog/aether_catalog.py show rain-rings.effect
.venv/bin/python catalog/aether_catalog.py apply rain-rings.effect --project fixtures/wait-for-me.json \
    --attach surface=lake --preset rain-rings.passing-shower --set strength_m=0.006
.venv/bin/python catalog/examples/rain_walkthrough.py
.venv/bin/python -m unittest discover -s catalog
```

Loading runs `tools/aetherlib.py` from this repository over the package: every manifest, preset, component digest and test scene is checked, and `--digest` pins the package digest. `--root` selects another package; only its data is read and no code is imported from it. `show` lists controls with units and ranges, transitive dependencies with digests, provenance, license status, preview and preview cost. Neither *preview* nor *preview cost* exists yet: both report their pending status instead of a value.

`check` and `apply` take a project, the new instance's attachments, an optional preset and controls. The catalog first confirms the project's existing pin, then composes the edited project with aetherlib. `apply` returns the instance to add and the refreshed library lock, bound to the original project revision. Re-request an edit after any other change. Rejections come back as reasons, for example `rain_rings: surface needs a surface, but boat is a shape`. The walkthrough adds the passing shower to *Wait for Me*'s lake and composes the edited film against its new pin. It also shows why *After the Rain*'s paper boat rejects rain.

## L0.5 · Opt-in extensions

Extensions live in `extensions/<dir>/`. Each holds an `aether-extension.json`, its presets and components, and its own examples and tests. An extension adds components, presets and kinds on top of the starter. It never edits the starter or changes its digest. A project opts in by listing `"extensions": ["id@version"]`, and its lock then pins each extension digest. The loader reads only data from an extension and never runs its Python. [extensions/interface](extensions/interface/README.md) defines the shared geometry and shading contract `hit/0.1` and the conventions every L0.5 extension follows.

## L0.6 · Wind and Water

[extensions/connected](extensions/connected/README.md) (`aether.connected` 0.1.0) composes shots that Aether's Director schedules. A project with a `connected` block needs a Director world v1 and is never composed as a legacy project. The extension adds:

- a seed settling onto a moving boat and riding it;
- a pebble skipping with rings and taps tied to each contact;
- a glider turning toward a chosen group of lights;
- plants bending in a shared gust;
- glow sized from the real render width.

*The Last Ferry*, *Skipping Stones* and *The Signal* are editable examples. Each one's revision is a project edit only. Legacy projects compose byte for byte as before.
