#!/bin/zsh
# Lightweight, serial, non-render checks for aether.fireflies:
# 1. Generate the controls structs from the manifests.
# 2. Compile the real sources with the Metal front end (no GPU, no pipeline, no render).
# 3. Compile the same sources as C++ through Apple's simd types and run the CPU assertions.
# 4. With AETHER_ROOT set: compose both examples through the shared loader, prepend Aether's
#    engine/base.metal (checked against the package's sha256) and compile them with the Metal front end.
set -euo pipefail
here=${0:A:h}
root=${here:h:h:h}
py=$root/.venv/bin/python
[[ -x $py ]] || py=python3
out=$(mktemp -d)
trap 'rm -rf $out' EXIT
$py $here/../fireflies.py emit $out
metal=0
xcrun -sdk macosx metal -v >/dev/null 2>&1 && metal=1
if (( metal )); then
  xcrun -sdk macosx metal -std=metal3.0 -Werror -c $out/fireflies_check.metal -o $out/fireflies.air
  echo "metal compile ok: firefly.metal hover.metal"
else
  echo "SKIPPED metal compile: Metal Toolchain not installed (xcodebuild -downloadComponent MetalToolchain)"
fi
clang++ -std=c++17 -O1 -Wall -Werror -I$out $here/check.cpp -o $out/check
$out/check
if [[ -z ${AETHER_ROOT:-} ]] || (( ! metal )); then
  echo "SKIPPED composed example compile: set AETHER_ROOT to an Aether checkout and install the Metal Toolchain"
  exit 0
fi
base=$AETHER_ROOT/engine/base.metal
want=$($py -c "import json,sys; print(json.load(open(sys.argv[1]))['engine']['base_metal_sha256'])" $root/aether-package.json)
[[ $(shasum -a 256 $base | cut -d' ' -f1) == $want ]] || { echo "base.metal does not match $want"; exit 1; }
$py - $root $out <<'PY'
import sys
from pathlib import Path
root, out = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(root / "tools"))
import aetherlib as lib
for p in sorted((root / "extensions/fireflies/examples").glob("*.json")):
    (out / f"example-{p.stem}.metal").write_text(lib.compose(lib.load_json(p))["metal"])
PY
for f in $out/example-*.metal; do
  cat $base $f > $f.full
  xcrun -sdk macosx metal -std=metal3.0 -Wno-unused-const-variable -Werror -x metal -c $f.full -o $f.air
  echo "metal compile ok: ${f:t}"
done
