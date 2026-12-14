# Botany · L0.5C

Opt-in local geometry and thin materials for Aether. Requires the shared extension loader and `aether.interface@0.1.0` from PR #9. The starter and both film locks stay unchanged. [botany.json](botany.json) describes the two entries, ordered fields, presets, source order and optional wind dependency. Use [controls.py](controls.py) to validate and resolve defaults, preset and instance overrides before constructing Metal values by field name. Units are metres, Y up and linear RGB. The integer seed changes blade twist, leaf and wing camber or the petal whorl. Keep it stable across frames.

## Shared loader

[aether-extension.json](aether-extension.json) registers `aether.botany@0.5.0`. Opt into both interface and botany as in [meadow](examples/meadow.json) and [closeup](examples/closeup.json). These locked, silent projects reproduce the six standalone subjects with a fixed upright `botany.motion` at each root. The meadow uses a constant local breeze of [0.8, 0, 0.25] m/s. The close-up uses still air. Neither project samples a live field.

* `botany.geometry` uses the maple, rolled, fescue and field presets. Attach a motion and a shading instance. The loader validates individual ranges. The Metal entry caps width at 75% of length because the loader cannot express that joint constraint. Standalone Python validation rejects excessive widths.
* `botany.shading` uses parchment, green, ivory and copper. All eight preset ids start with `botany.`. The shading expects botanical part numbers and normalized UVs. The shared field check cannot enforce those semantics. The plant advertises neither thickness nor edge distance.
* `botany.interface` supplies the shared functions once. The loader requires local sources and generates control structs. Keep its three files identical to their public counterparts here and copy the corresponding entry functions from interface_entries.metal into the geometry and shading folders without the structs. After changes run `python3 tools/aetherlib.py seal aether.botany` from the repository root, review the changes and run `python3 tools/aetherlib.py lock <project>` on each example.

## Two uses

[examples.json](examples.json) contains input records exercised by the CPU test. Each root is a world translation for an identity pose.

* **The Last Firefly, meadow** reuses fescue at two heights and seeds, a low subdivision rolled leaf, and an ivory field daisy. Place a light at the moving flower disk with `root_m + axis(plant, wind, 1).p`. Offset along the returned Y tangent by `0.075 * width_m` for its crown. The host owns lights and their timing.
* **One Wish, close-up** pairs a parchment maple samara with the same rolled leaf in copper at quality 3. The samara pivots at the nut centre. Its wing grows toward local +Y and the spar follows the negative-X edge. Pass the pivot and axes to the whole-object motion track for flight. There is no baked descent or spin.

## Host integration

Append botany.metal then appearance.metal after the standard Metal prelude. No base helper is required. All symbols below are in namespace `botany`.

1. Sample world velocity once at the pivot at **absolute shutter seconds**. Rotate it into local m/s using the inverse rigid rotation. For L0.5B, append wind_adapter.metal after both sources and wind.metal, then call `localWind(field, pivot_m, localToWorld, shutter_s)`. The field may be still at ground height with shear. Sample above the root if appropriate for the canopy. Without B supply a finite test vector or zero. Vertical flow is ignored. Horizontal response saturates below one radian on top of signed rest curl toward Z. The moving frame preserves axial arc length analytically. Straight triangle edges approximate that arc.
2. Construct `Plant` and independent `Palette` values. Length measures the axial arc, including the leaf petiole or flower stem. Width is a nominal sheet scale or flower diameter. Keep width at most 75% of length. For each patch in `[0, patches(c))` and face in `[0, faces(c,patch))`, call `corner(c, wind, patch, face, k)` with k = 0, 1, 2. Transform local positions by the host pose. Use two-sided triangles with face-forward geometric normals. These trusted inner functions require validated indices and controls.
3. Interpolate u and v and keep the face's part tag flat. Call `appearance(palette, part, u, v, footprint)` with a nonnegative filter radius in normalized sheet coordinates, e.g. the larger uv differential. Bind linear albedo, roughness and transmission to host lighting. The rib color covers stems, petioles and veins. Core controls the nut or pollen disk. Transmission is a scalar weight, with solid parts opaque.
4. For the optional L0.5A path append hit_adapter.metal after scene.interface, hit.interface and the core. Use `hit(plant, wind, localOrigin, unitLocalDirection)`, test t against scene depth, apply `hit_to_world` and call `botany::shade(palette, worldHit, light, footprint)`. UV is dimensionless here. All faces are treated as thin surfaces with no interior traversal or edge distance. The reference path scans every face after sphere rejection. Prefer candidate faces from host culling for a meadow. The shared composer handles depth and world conversion. Time-dependent field binding remains host-owned. The core needs no sibling checkout. No Studio or scene entry point is installed.

For A's geometry and shading signatures append interface_entries.metal last. The extra controls in botany.json follow the core fields. Bind botany_plant to material and motion, and use botany_finish only with these botanical part tags and UVs. The standalone wrapper takes a constant local wind sample. For a time-dependent field define `BOTANY_LOCAL_WIND(c,t)` to return the subject's local velocity sample at t, then undefine it after composition. If the host emits the two structs, define `BOTANY_GENERATED_CONTROLS` while including the wrappers. The shared loader already supplies the wrappers and structs. Do not append them again.

Quality q ranges from 1 to 3. Leaf and grass emit 32q² triangles each. Samara adds 12q(4q−1) for the nut. Daisy emits 160q² + 12q(4q−1), at most 1,836. Generate once per instance and shutter sample where possible. No acceleration structure is included. Sheets have open edges, stem base is uncapped and attached surfaces overlap inside the nut or disk. This is unsuitable for watertight volume queries. Strong bends and broad sheets can self-intersect.

## Verification

From this folder on macOS with Apple Clang and the Metal toolchain, run serially.

```sh
python3 -B test_botany.py
python3 -B test_integration.py
python3 -B ../../tools/aetherlib.py check
(printf '#include <metal_stdlib>\nusing namespace metal;\n'; cat botany.metal appearance.metal) | xcrun -sdk macosx metal -x metal -c - -o /dev/null
```

The CPU shim includes the shipped Metal functions directly. It checks bounds, seams, triangle areas and counts, material ranges, single hit/miss geometry queries, attachment and root stability, arc length, rigid response, seed variation, seek/repeat and invalid controls. It does not establish GPU parity. Both composed projects compiled offline with Aether base.metal at 51162642fb0d347fa88fe9c2f3f57a9d2db9fc66. With loader 1a71e18 use `-Wno-error=unused-variable` alongside `-Werror` because scenes without a surface leave the generated casters array unused. The standalone wind adapter also compiled against the sibling wind source. Coordinator evidence pending for silhouettes, thin-edge flicker, backlighting, motion, occlusion and actual cost. No render, audio, preview, GPU execution or timing job was run.

## Provenance

Original code for this repository, license unselected. The Aether discovery inventory suggested the subjects through Gökay Aydoğan's glsl-studies at `1dd7db63d48a661fd8d94471dfb5574ec6803c52` (plants/lib/08_winged_samara_seed.glsl, leaves/lib/10_grass_blade.glsl and leaves/lib/11_curled_leaf.glsl) and shader-skills at `c6b9cbd0deab5a3ccc1bdc62285e6c07d9669e60` (skills/shader-art-coding/showcases/examples/example-curled-leaf/after.glsl). Inventory titles only. No upstream implementation, assets or helpers were imported, adapted or executed. No third-party notice is added.
