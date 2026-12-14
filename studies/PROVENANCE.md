# Provenance (L0.2 studies)

Source inventory only, not legal review. Anything not checked is marked UNVERIFIED.

## Pins

| Repo | Commit | Commit date (UTC) | License | Retrieval |
|---|---|---|---|---|
| `gokayfem/glsl-studies` | `1dd7db63d48a661fd8d94471dfb5574ec6803c52` | 2026-12-13T17:18:50Z | MIT, "Copyright (c) 2026 Gökay Aydoğan" | single files from `raw.githubusercontent.com` at the SHA; no clone |
| `gokayfem/shader-skills` | `c6b9cbd0deab5a3ccc1bdc62285e6c07d9669e60` | 2026-12-13T17:18:48Z | MIT, "Copyright (c) 2026 gokayfem" | shallow clone outside this repo; inspected only |

Both pins matched upstream `HEAD` (`git ls-remote`) at inventory time. Commit dates come from the GitHub API.

## Adapted files (ported to Metal)

Upstream paths are relative to `glsl-studies`. Kept, modified and excluded items were checked against both the upstream source and the finished `.metal` files.

### `liquids/lib/14_rain_rings_on_a_pond.glsl` → `studies/rain-rings/rings.metal`

- Credit entry `liquids-lib-14-rain-rings-on-a-pond` (`credit.md` line 1815): [Liu et al., figures 5–6](https://agupubs.onlinelibrary.wiley.com/doi/full/10.1002/2015JC010975), David Hoskins hash, first commit `c3a6f6c`.
- Kept: `impact()` ring/splash calculation and its `bell()` Gaussian helper. The hash is Hoskins's original `hash13` (`.1031`, `31.32`), not upstream's `hash12` variant.
- Modified: metres in, 0.25 m per upstream unit; absolute film time and explicit drop birth instead of `mod(uTime,3.)`; footprint passed in metres instead of `dFdx`; slope returned to the host instead of shading. New `rrRain` scatter (space-time cells, rate ramp decided at birth, fixed cost bound) replaces the looping drop list.
- Excluded: camera/ray setup; 3 s loop (`mod(uTime,3.)`); drop list (26 hash-placed drops, 10 with hand-placed centres); ambient `fbm` wavelet slope; `noise2`/`fbm`/`branch` helpers; refraction, leaf bed and grove reflection; Narkowicz curve; gamma; `uCamMode`/`uLightMode`; 2-tap AA.

### `print/lib/01_folded_paper_crease_with_sheet_thickness.glsl` → `studies/paper-crease/crease.metal`

- Credit entry `print-lib-01-folded-paper-crease-with-sheet-thickness` (`credit.md` line 2227): [Holmen, Creasing and folding](https://www.holmen.com/en/board-and-paper/insights/paper-academy/paperboard-creasing-and-folding/). It also names the repo's own `previews/construction/05_exposed_plywood_plies.jpg` as a visual benchmark.
- Kept: constant-arc-length hinge radius; extruded annular-sector ray hit with sheet thickness and cut face; crease stress/crazing coating mask; fibre-noise structure.
- Modified: metres in, 10 upstream units per metre; sector generalised to any origin/axis, both cut ends, both roots, `t > 0`; noise band-limited by pixel footprint; returns masks (`coat`, `albedo`, `bump`, `ply`) instead of colour. Hash is Hoskins `hash12` (`.1031`, `33.33`).
- Excluded: integer `hash2`; looping `bend()` clock; camera; ground plane and contact-gap AO; sheet shadow; stamped lunar foil device; light modes and light pool; Narkowicz curve; gamma; 4-tap AA.
- `hash2`: neither `credit.md` nor `THIRD_PARTY_NOTICES.md` attributes it (no "Local helper" line; constants `1597334677`, `3812015801`, `2246822519` appear in neither). Origin UNVERIFIED, so it is replaced by the Hoskins hash. That substitution changes the noise pattern, and the Hoskins notice then applies to `crease.metal` too.

### Notice-file findings

- Hoskins: the notice lists `liquids` 01–15, which covers the rain study. It does not list the print study.
- Narkowicz ACES curve: offered by its author as CC0 or MIT; `glsl-studies` uses it under CC0. Both study headers name it. Not ported.
- The print study uses no other helper that the notices identify. The notices give some uses only as counts ("143 standalone studies"), so per-file coverage rests on headers and `credit.md`.

## `shader-skills` inventory

Read: `LICENSE`, `CREDITS.md`, `README.md` (searched), the `skills/` and `adapters/` trees.

- `adapters/`: `chatgpt-custom-gpt.md`, `claude-project.md`, `gemini-gem.md`, `universal-system-prompt.md`, `copilot/`, `cursor/` (agent instruction text).
- `skills/shader-art-coding/`: `SKILL.md`, `glsl/` (25 modules), `templates/`, `showcases/` (before/after pairs + `catalog.json`), `multipass/`, `references/`, `scripts/`, `viewer/`, `agents/`.

**Nothing was copied.** The two ports need none of it.

`CREDITS.md` states the library and templates are original MIT implementations with no third-party shader source copied. That is the upstream claim, not independently audited. Paths below are under `skills/shader-art-coding/`.

| Path | Purpose | License / credit | Recommendation |
|---|---|---|---|
| `glsl/water.glsl` `shorelineWaveMask` | shore ripple + foam mask | MIT; concept credited to Felix Turner, hex-map-wfc; needs `waterDispersion`, `TAU` | reference only: shoreline bands, not drop impacts |
| `glsl/water.glsl` `waterWaveD`, `waterDispersion` | analytic wave height/derivatives, dispersion | MIT; Finch (GPU Gems ch. 1), MIT OCW | adopt later: small base for persistent swell |
| `glsl/water.glsl` `causticLace` | caustic filaments | MIT; marked original | adopt later: only if a study gets a visible bed |
| `templates/ocean.glsl` capillary ripples | footprint-filtered flow-noise ripples | MIT | reference only: coupled to a full ocean scene and noise module |
| `templates/curled-leaf.glsl` | thin sheet intersection, translucency, crease bounce | MIT | reference only: thin-material ideas, large leaf-specific file |
| `glsl/transfer.glsl` | relightable transfer for thin shells/paper | MIT | reference only: needs a baking pipeline |
| `scripts/glsl_tools.py` (`bundle`, `check`) | GLSL dependency resolution and compile check | MIT | reference only: GLSL-specific, no Metal support |
| `showcases/` + `catalog.json`, `scripts/build_showcases.py` | paired before/after demo convention, `--check` compile | MIT | adopt later: copy the convention, not the code |
| `worlds/dive/` | bundled WebGPU world | MIT, "Copyright (c) 2026 Maksymilian Dendura" | exclude: third-party, unrelated |
| `worlds/landscape-engine/` | bundled WebGPU world | MIT, "Copyright (c) 2026 SamG-Coder" | exclude: third-party, unrelated |
| `gallery/`, preview media | built viewers and renders | per-asset rights UNVERIFIED | exclude: not needed |

## Exclusions and unresolved rights

- `glsl-studies` print `hash2`: origin UNVERIFIED; do not reuse.
- Narkowicz curve, demo scenes, lunar foil device: excluded from the ports.
- `shader-skills` `worlds/`: third-party works under their own notices.
- Techniques credited to sources with no stated licence (Inigo Quilez articles) or dual/non-commercial terms (Mercury `hg_sdf`, "MIT OR CC BY-NC 4.0") are described upstream as reimplemented. Recheck the specific function before adopting any of them.
- `shader-skills` `CREDITS.md` notes that Shadertoy's default licence (CC BY-NC-SA 3.0) is incompatible with MIT. Do not import unattributed Shadertoy code.

## Notice obligations

Anything distributing an adapted file, or a substantial portion of one, must include the copyright line and full permission notice:

| Adapted file | Ship with |
|---|---|
| `rain-rings/rings.metal` | [`LICENSES/glsl-studies-MIT.txt`](LICENSES/glsl-studies-MIT.txt), [`LICENSES/hoskins-hash-without-sine-MIT.txt`](LICENSES/hoskins-hash-without-sine-MIT.txt) |
| `paper-crease/crease.metal` | both of the above (Hoskins because it replaces `hash2`) |

Keep a source header in each `.metal` file naming the upstream path and commit, and pointing at these files. Binary or app distributions need the notices too.

## Not done

- Liu et al. and Holmen links were not fetched.
- Upstream file history (including commit `c3a6f6c`) was not inspected.
- Original Hoskins Shadertoy page and Narkowicz terms page were not fetched; terms are as quoted by `glsl-studies`.
- No line-by-line originality audit of `shader-skills`; no code was run or rendered.
- No legal review.
