#!/bin/zsh
# Lightweight, serial, CPU-only agreement check for aether.connected: the composed Metal track_* functions,
# compiled as C++ (no GPU, no rendering), against the Python reference aetherlib.sample_pose.
# Build outputs go to a fresh directory under $SCRATCH (default $TMPDIR), removed on exit.
set -euo pipefail
here=${0:A:h}
repo=${here:h:h:h}
py=$repo/.venv/bin/python; [[ -x $py ]] || py=python3
out=$(mktemp -d "${SCRATCH:-${TMPDIR:-/tmp}}/agree.XXXXXX")
trap 'rm -rf $out' EXIT
PYTHONDONTWRITEBYTECODE=1 $py - $repo $out <<'PY'
import os, re, sys
from pathlib import Path
repo, out = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(repo / "tools"))
import aetherlib as lib
KEEP = ("scene.interface", "lake.surface", "bob.motion", "rest.motion", "track.interface", "contact-rings.effect")
for name in ("the-last-ferry", "skipping-stones", "the-signal"):
    path = repo / "extensions/connected/examples" / f"{name}.json"
    project, world = lib.load_json(path), lib.example_world(path)
    pkg = lib.check_package(repo, [f"{e}@{v}" for e, v in lib.project_extensions(project).items()])
    if os.environ.get("CURVES") == "1":
        # Synthetic planning inputs. Preserve non-flat water endpoints and leave a legacy
        # skip between two curves to exercise both directions of a mixed transition.
        cpu = lib._Cpu(pkg, lib.resolve(project, pkg, world), world)
        for motion, acts in world["tracks"].items():
            for k, a in enumerate(acts):
                if a["kind"] == "ride" or (k == 1 and a["kind"] == "skip"):
                    continue
                a["curve"] = dict(p0=cpu.segment(motion, k, a["start_s"])["pos"],
                                  p1=cpu.segment(motion, k, a["end_s"])["pos"],
                                  v0=[.12, .3, .5], v1=[.2, -.1, .4], lift_m=.27)
    metal = lib.compose(project, pkg, world=world)["metal"]
    (out / f"{name}.metal").write_text(metal)
    head, tail = metal.split("\n// Instances\n")
    chunks = re.split(r"(?m)^(?=// [\w.-]+@\d+\.\d+\.\d+ sha256:)", head)
    kept = [c for c in chunks if c.startswith("// ") and c[3:].split("@")[0] in KEEP]
    structs = set(re.findall(r"(?m)^struct (\w+Controls)\b", "".join(kept)))
    consts = [l for l in tail.splitlines() if (m := re.match(r"constant (\w+) i_\w+ = ", l)) and m[1] in structs]
    hooks = re.search(r"(?ms)^(?:constant float4 scene_contacts.*?)?^float surface_disturbance\(.*?^float surface_height\([^\n]*\n", tail)[0]
    tracks = re.search(r"(?ms)^// Director tracks.*?(?=^// \w+_LOCAL_WIND|^struct SceneData)", tail)[0]
    code = "".join(kept) + "\n".join(consts) + "\n" + hooks + tracks
    # Metal reads unsuffixed floating literals as float; C++ would read double.
    code = re.sub(r"//[^\n]*", "", code)
    code = re.sub(r"(?<![\w.])((?:\d+\.\d*|\.\d+)(?:[eE][+-]?\d+)?|\d+[eE][+-]?\d+)(?![\w.])", r"\1f", code)
    assert not re.search(r"\bfloat[234]\([^(),]*\)", code), "single-argument vector constructor: simd would not splat"
    d = out / name
    d.mkdir()
    (d / "composed.h").write_text(code)

    rows, duration = [], float(project["duration_s"])
    for motion, acts in world["tracks"].items():
        marks = sorted({float(a[k]) for a in acts for k in ("start_s", "end_s") if a.get(k) is not None})
        knots = sorted({0., duration, *marks})
        times = [m + s for m in marks for s in (-.001, 0., .001)]
        times += [(a + b) / 2 for a, b in zip(knots, knots[1:])]
        times += [duration * i / 49 for i in range(50)]
        for t in sorted(times):
            p = lib.sample_pose(project, pkg, world, motion, t=t)
            values = ", ".join(repr(float(x)) for k in ("pos", "right", "up", "fwd") for x in p[k])
            rows.append(f'    {{"{motion}", track_{motion}, {t!r}, {{{values}}}}},\n')
    (d / "samples.h").write_text(f'#define EXAMPLE "{name}"\nstatic const Sample samples[] = {{\n' + "".join(rows) + "};\n")
PY
failed=0
for name in the-last-ferry skipping-stones the-signal; do
    cp $here/agree.cpp $out/$name/
    clang++ -std=c++17 -O1 -ffp-contract=off -Wall -Werror -Wno-unused-function -Wno-unused-variable \
        $out/$name/agree.cpp -o $out/$name/agree
    $out/$name/agree || failed=1
done
# Offline Metal front-end compile of the full composed scenes, when an Aether checkout is named. No GPU.
if [[ -n ${AETHER_ROOT:-} ]]; then
    base=$AETHER_ROOT/engine/base.metal
    want=$($py -c "import json,sys; print(json.load(open(sys.argv[1]))['engine']['base_metal_sha256'])" $repo/aether-package.json)
    [[ $(shasum -a 256 $base | cut -d' ' -f1) == $want ]] || { echo "base.metal does not match $want"; exit 1; }
    for name in the-last-ferry skipping-stones the-signal; do
        cat $base $out/$name.metal > $out/$name.full.metal
        xcrun -sdk macosx metal -std=metal3.0 -Wno-unused-const-variable -Werror -x metal -c $out/$name.full.metal -o $out/$name.air
        echo "metal compile ok: $name"
    done
else
    echo "SKIPPED metal compile: set AETHER_ROOT to an Aether checkout"
fi
exit $failed
