"""Check private proof inputs, compile a representative matrix and restore into empty caches."""
import argparse
from hashlib import sha256
from pathlib import Path
import shutil
import sys
import tempfile

from proof import ROOT, lib
from director import preview

sys.path.insert(0, str(ROOT / "preservation"))
import aether_preservation as archive


def recover(project, result, root):
    authored = root / "authored"
    authored.mkdir(parents=True)
    shutil.copyfile(project, authored / "project.json")
    cache = root / "cache"
    refs = [archive.install_package(ROOT, cache)]
    folders = lib.extension_dirs()
    for name in result["lock"]["extensions"]:
        refs.append(archive.install_package(folders[name], cache))
    archive.pin(authored, cache, [tuple(r.split("@")) for r in refs], director=preview.ROOT)
    bundle = root / "take.zip"
    digest = archive.pack(authored, cache, bundle, director=preview.ROOT)
    dest, empty = root / "restored", root / "empty"
    report = archive.restore(bundle, dest, empty, expected_sha256=digest, director=preview.ROOT)
    if not report["ok"]:
        raise ValueError(report)
    restored = archive.compose_project(dest, empty, director=preview.ROOT)
    for key in ("metal", "sound", "controls", "lock", "schedule", "events", "omitted", "world"):
        if restored[key] != result[key]:
            raise ValueError(f"{project.name} changed {key} during recovery")
    print("restored", project.name, digest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        for name in ("control-open-on", "control-blocked-on", "signal-A-fast", "signal-A-full",
                     "signal-B-full", "ferry-A-full", "ferry-B-full", "ferry-A-dusk"):
            project = args.inputs / (name + ".json")
            _, result, _ = preview.prepare(ROOT, preview.load_project(project), 960, verify_seeks=True)
            scene = Path(tmp) / "scene.metal"
            scene.write_text(result["metal"])
            preview.metal_check(scene)
            print("compiled", name, sha256(scene.read_bytes()).hexdigest(), flush=True)
            if name in ("signal-A-full", "ferry-A-full"):
                recover(project, result, Path(tmp) / name)


if __name__ == "__main__":
    main()
