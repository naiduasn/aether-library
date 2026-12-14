# Aether Library

Reusable components for [Aether](https://github.com/naiduasn/Aether) films. This repository is in development. No packages have been released.

## L0.1 · One world, two stories

Share one lake and paper material between a glider reunion and a boat in clearing rain. Prepare both folded shapes, their motions, camera and sound presets, mist, sunlight and rain rings before freezing the package. The second film must require only project edits.

This repository owns component source, metadata, tests and provenance. Aether owns the loader, project format, examples and end-to-end checks. Existing Aether films remain standalone.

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

`check` and `apply` take a project, the new instance's attachments, an optional preset and controls. The catalog first confirms the project's existing pin, then composes the edited project with aetherlib. `apply` returns the instance to add and the refreshed library lock, which together form a project edit. Rejections come back as reasons, for example `rain_rings: surface needs a surface, but boat is a shape`. The walkthrough adds the passing shower to *Wait for Me*'s lake and composes the edited film against its new pin. It also shows why *After the Rain*'s paper boat rejects rain.
