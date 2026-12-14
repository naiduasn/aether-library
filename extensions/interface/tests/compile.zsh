#!/bin/zsh
# Offline Metal front-end compile of composed scenes. No GPU, no pipeline, no render.
# Needs Aether's engine/base.metal at the package's tested commit: AETHER_ROOT=/path/to/Aether.
# Compiles both starter fixtures, both interface examples and the seed with its material swapped.
set -euo pipefail
here=${0:A:h}
repo=${here:h:h:h}
py=$repo/.venv/bin/python; [[ -x $py ]] || py=python3
base=${AETHER_ROOT:?set AETHER_ROOT to an Aether checkout}/engine/base.metal
want=$($py -c "import json,sys; print(json.load(open(sys.argv[1]))['engine']['base_metal_sha256'])" $repo/aether-package.json)
[[ $(shasum -a 256 $base | cut -d' ' -f1) == $want ]] || { echo "base.metal does not match $want"; exit 1; }
if ! xcrun -sdk macosx metal -v >/dev/null 2>&1; then
  echo "SKIPPED metal compile: Metal Toolchain not installed"; exit 0
fi
out=$(mktemp -d)
trap 'rm -rf $out' EXIT
$py - $repo $out <<'PY'
import copy, json, sys
from pathlib import Path
repo, out = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(repo / "tools"))
import aetherlib as lib
ex = repo / "extensions/interface/examples"
scenes = {p.stem: lib.load_json(p) for p in [*sorted((repo / "fixtures").glob("*.json")), *sorted(ex.glob("*.json"))]}
swap = copy.deepcopy(scenes["seed-adrift"])
for inst in swap["instances"]:
    if inst["id"] == "husk":
        inst.update(component="glow.shading@0.1.0", preset="glow.answering-light")
scenes["seed-adrift-glow"] = swap
for name, project in scenes.items():
    (out / f"{name}.metal").write_text(lib.compose(project, pinned=name != "seed-adrift-glow")["metal"])
PY
for f in $out/*.metal; do
  cat $base $f > $f.full
  xcrun -sdk macosx metal -std=metal3.0 -Wno-unused-const-variable -Werror -x metal -c $f.full -o $f.air
  echo "metal compile ok: ${f:t}"
done
