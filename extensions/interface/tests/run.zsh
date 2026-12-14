#!/bin/zsh
# Lightweight, serial, non-render checks for aether.interface:
# 1. CPU logic checks: the exact .metal sources compiled as C++ (no GPU).
# 2. Offline Metal front-end compile of composed scenes, if AETHER_ROOT names an Aether checkout.
set -euo pipefail
here=${0:A:h}
repo=${here:h:h:h}
py=$repo/.venv/bin/python; [[ -x $py ]] || py=python3
out=$(mktemp -d)
trap 'rm -rf $out' EXIT
$py - $repo $out <<'PY'
import sys
from pathlib import Path
repo, out = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(repo / "tools"))
import aetherlib as lib
pkg = lib.check_package(repo, ["aether.interface"])
parts = [pkg.source("scene.interface"), pkg.source("hit.interface")]
for cid in ("ellipsoid.geometry", "matte.shading", "glow.shading"):
    m = pkg.components[cid]
    vals = ", ".join(lib.metal_literal(c, c["default"]) for c in m["controls"])
    parts += [lib.control_struct(m), f"static const {lib.struct_name(m)} {m['symbol']}_defaults = {{{vals}}};\n", pkg.source(cid)]
(out / "interface.h").write_text("".join(parts))
PY
cp $here/check.cpp $out/
clang++ -std=c++17 -O1 -Wall -Werror -Wno-unused-function -Wno-unused-variable $out/check.cpp -o $out/check
$out/check
if [[ -n ${AETHER_ROOT:-} ]]; then $here/compile.zsh; else echo "SKIPPED metal compile: set AETHER_ROOT to an Aether checkout"; fi
