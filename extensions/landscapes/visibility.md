# Low bank visibility

The L0.5 firefly draft uses the Meadow Valley preset with water and bend
zero, channel 1, meadow 5, run 75 and relief 27 metres. At time zero the eye
is (0, 0.265, −0.92), looking at (0, 0.298, 0) with focal 0.84, yaw and
frame offsets zero and sway 0.009 rad. The final lake cut bypasses this case.

On the private 0.1.0 baseline, tracing the normalized (0.03, 0.003, 1) ray
from that eye with the pinned CPU noise adapter gave the following results.

* The last of 144 terrain samples was at 9.997 m. With occupancy zero the
  result was sky. With the original occupancy 0.55 the grove won at 307.349 m.
* Raising only the old loop cap to 2000 in scratch found soil on visit 779
  and refined to 127.279 m with either occupancy. The old samples stopped
  well before the crossing. The tree's distance was genuine.
* The new composed hit is 127.277 m. Dense sampling first crosses at
  127.280 m. Increasing the ray's Y slope to 0.009 clears the foreground
  and still shows the stand. The tree sampler and ellipsoids are unchanged.

The minimum stride grows with distance and reaches 4 km in 285 advances.
Within the wet channel the bank can approach no faster than
`abs(dx) + bend_m * 0.035 * abs(dz)` metres per metre of travel.
Skip that safe portion and clip against the analytic water distance. Above
the maximum possible shelf and relief at each sample, skip noise. Only a
bracketed hit needs refinement. Worst-case samples increased from 144 to
288 plus up to 16 bisections instead of seven. Grove work stays bounded by
96 cells. These counts do not predict frame time. At distance the spacing
grows beyond crown diameter and narrow terrain features can still alias.

## Matched decoded proof after independent reviews and merges

Use fresh private scratch on the external SSD. Set BEFORE to a full private
checkout at `08e5d17a44c53c4f5614ba48241ef9afde30bcf1` and AFTER to this
PR's tested implementation checkout with merge ancestry for #5–10. Keep
Aether at `51162642fb0d347fa88fe9c2f3f57a9d2db9fc66` in a separate scratch
checkout. Copy L0.5 film.py, main.cpp and heads.json into its empty output/l05.
Set L05 to the read-only evidence directory and INS to the pinned Windward
bank. Run from that scratch engine root with the Resonance Python environment.
Use first.py from the original draft, as stories.py selects the lake.
The draft's 1.6 s firefly lock ramp fails the merged loader's minimum of
two periods. Apply the final project's 3.4 s ramp on both sides in scratch.
This preserves the original camera and terrain. The emitter timing differs
from the draft.

```sh
for side in before after; do
  lib="$BEFORE"
  if [ "$side" = after ]; then lib="$AFTER"; fi
  for mm in 255 265 275; do
    name="$side-$mm"
    mkdir "output/l05/input-$name"
    sed "s/height_m=.265,/height_m=.$mm,/;s/lock_ramp_s=1.6/lock_ramp_s=3.4/" "$L05/first.py" > "output/l05/input-$name/first.py"
    python -B "output/l05/input-$name/first.py" "$lib"
    cp "output/l05/input-$name/the-last-firefly.json" "output/l05/$name.json"
  done
done
```

Before rendering, compare paired JSONs excluding the two Landscape lock
entries and version strings. Require identical controls, cues and other pins.

```sh
for side in before after; do
  lib="$BEFORE"
  if [ "$side" = after ]; then lib="$AFTER"; fi
  for mm in 255 265 275; do
    name="$side-$mm"
    time python -B output/l05/film.py "$lib" "output/l05/$name.json" \
      --instruments "$INS" --aspect 16:9 --width 960 --samples 2
  done
done
```

Repeat warm runs with distinct names to retain receipts. Record hashes,
setup, elapsed seconds including sound and mux, decode time and peak memory.
Verify all 288 decoded timestamps at 24 fps, 960 × 540 frames and matching
score hashes. For each height, use FFmpeg on the paired MP4s in
`output/l05/{side}-{mm}/` to inspect synchronized full-frame motion.

```sh
for mm in 255 265 275; do
  ffmpeg -i "output/l05/before-$mm/before-$mm-960px-2spp.mp4" \
    -i "output/l05/after-$mm/after-$mm-960px-2spp.mp4" \
    -filter_complex '[0:v][1:v]hstack=inputs=2' -an -crf 12 "pair-$mm.mp4"
done
```

Inspect the bank under crowns on both sides at normal speed and frame by
frame through the sway. Reject new gaps, popping, lost unobstructed crowns
or foreground leaks. Compare decoded RGB pairs before stacking, report
per-frame changed pixel fractions above three code values in any channel
and check neighboring frames for sudden spikes. Keep all outputs private.
