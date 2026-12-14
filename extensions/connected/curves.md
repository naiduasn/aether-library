# Director world v1 motion curves

Check for `DIRECTOR_CURVES == 1` on the installed loader before opting in.
Director plans each trajectory and validates targets, contacts, physical
limits and non-degenerate headings. The Library consumes the resulting
world without changing it. A bounded skip, sink, release, settle or turn
can add this field alongside its existing action fields.

```json
{"curve":{"p0":[0,0,0],"p1":[1,0,1],"v0":[1,0,0],"v1":[0,0,1],"lift_m":0.2}}
```

The four vectors are finite world-space lists in metres and metres per
second. Lift is a finite signed displacement in metres. The interval must
remain positive and normal in Metal float arithmetic. At absolute shutter
time t use D = end_s − start_s and u = clamp((t − start_s) / D, 0, 1).
Evaluate cubic Hermite with tangents D·v0 and D·v1. Add
16·lift_m·u²·(1−u)² to Y. The old height control contributes no further lift.

* Skip, sink and release keep the entry axes and hold p1 after the end.
* Settle blends toward the current target axes and rides the live anchor
  from the end onwards. Ride itself takes no curve.
* Turn blends toward the tangent including 32·lift_m·u·(1−u)·(1−2u)/D
  on Y, then coasts at v1. A stationary or vertical tangent or a collapsed
  frame blend preserves the entry axes. This fallback cannot guarantee
  smooth rotation through a reversal.
* Curves specify their own p0 and v0. A legacy successor starting exactly
  at the join inherits v1. Partially planned tracks can still be queried.
  Director is responsible for matching positions and velocities at joins.

The loader emits extra Metal only for worlds containing curves. Package
and extension digests exclude the loader and these tests. Record the
Library Git revision with the Director revision to reproduce a curved shot.

## Offline verification

From the Library root with AETHER_ROOT set to the matching engine checkout
and SCRATCH set to a fresh directory, run the following serially.

```sh
python3 -B -m unittest discover -s tests
python3 -B -m unittest discover -s extensions/connected/tests
CURVES=0 zsh extensions/connected/tests/run.zsh
CURVES=1 zsh extensions/connected/tests/run.zsh
```

Export AETHER_ROOT and SCRATCH first. The harness checks generated functions
as C++ with Apple SIMD against Python at joins, ±1 ms and interior times.
It also compiles Metal offline. The synthetic curves test evaluation only.

## After review and merge

Run from Aether on the M2. Set LIBRARY to the integrated private checkout,
LEGACY and CURVED to matched pinned projects with identical timing, OUT to
a fresh directory and RANGE to a 72-frame interval around the change.
Use 144:216 for the landing, 36:108 for the skips and 108:180 for the turn.

```sh
export PYTHONPATH="$PWD:$PWD/resonance/src"
preview_pair_take() {
  uv run --frozen --project resonance python -B -m director.preview "$LIBRARY" "$@" \
    --seeks --instruments "$PWD/examples/windward/music/instruments"
}
preview_pair_take "$LEGACY" "$OUT/base" --check
preview_pair_take "$CURVED" "$OUT/curve" --check
preview_pair_take "$LEGACY" "$OUT/base"
preview_pair_take "$CURVED" "$OUT/curve"
preview_pair_take "$CURVED" "$OUT/repeat" --expect "$OUT/curve/receipt.json"
preview_pair_take "$CURVED" "$OUT/loop" --frames "$RANGE"
cmp "$OUT/base/score.wav" "$OUT/curve/score.wav"
```

Check decoded frames near every contact for deck attachment, ring alignment
and heading. Compare receipt sample positions, stem hashes, decoded stereo
checks and timing.json phase costs. A changed contact schedule needs separate
audio expectations. CPU agreement and compilation do not measure GPU cost
or establish visual quality.
