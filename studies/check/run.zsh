#!/bin/zsh
# Lightweight, serial, non-render checks for the L0.2 studies:
# 1. Compile each study with the Metal front end (no GPU, no pipeline, no render).
# 2. Run the CPU logic checks against the same sources.
set -euo pipefail
here=${0:A:h}
out=$(mktemp -d)
trap 'rm -rf $out' EXIT
if xcrun -sdk macosx metal -v >/dev/null 2>&1; then
  for f in $here/../rain-rings/rings.metal $here/../paper-crease/crease.metal; do
    xcrun -sdk macosx metal -std=metal3.0 -Werror -c $f -o $out/${f:t:r}.air
    echo "metal compile ok: ${f:t}"
  done
else
  echo "SKIPPED metal compile: Metal Toolchain not installed (xcodebuild -downloadComponent MetalToolchain)"
fi
clang++ -std=c++17 -O1 -Wall -Werror $here/check.cpp -o $out/check
$out/check
