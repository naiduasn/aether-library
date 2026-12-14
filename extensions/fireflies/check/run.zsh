#!/bin/zsh
# Lightweight, serial, non-render checks for aether.fireflies:
# 1. Generate the controls structs from the manifests.
# 2. Compile the real sources with the Metal front end (no GPU, no pipeline, no render).
# 3. Compile the same sources as C++ through Apple's simd types and run the CPU assertions.
set -euo pipefail
here=${0:A:h}
root=${here:h:h:h}
py=$root/.venv/bin/python
[[ -x $py ]] || py=python3
out=$(mktemp -d)
trap 'rm -rf $out' EXIT
$py $here/../fireflies.py emit $out
if xcrun -sdk macosx metal -v >/dev/null 2>&1; then
  xcrun -sdk macosx metal -std=metal3.0 -Werror -c $out/fireflies_check.metal -o $out/fireflies.air
  echo "metal compile ok: firefly.metal hover.metal"
else
  echo "SKIPPED metal compile: Metal Toolchain not installed (xcodebuild -downloadComponent MetalToolchain)"
fi
clang++ -std=c++17 -O1 -Wall -Werror -I$out $here/check.cpp -o $out/check
$out/check
