"""Write private matched inputs from the connected review pack. No rendering."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import aetherlib as lib


def lit(base, **controls):
    result = deepcopy(base)
    result["extensions"].append("aether.lighting@0.1.0")
    result["instances"].append(dict(id="fill", component="skyfill.illumination@0.1.0", controls=controls))
    return result


def control(signal, occupied=True, on=True):
    # Flat lake. Camera (0,.6,-3), mirror point (0,0,-1), hero (0,.3,0).
    # The blocker straddles the reflected ray, clear of the camera-to-hero ray.
    p = deepcopy(signal)
    p["title"] = "Mirror control"
    del p["connected"]["tracks"], p["connected"]["locks"]
    p["instances"] = [i for i in p["instances"] if i["id"] in ("night", "chime", "sun")]
    p["instances"] += [
        dict(id="lake", component="lake.surface@0.1.0", controls=dict(wave_height_m=0, glitter=0, foam=0)),
        dict(id="camera", component="camera.rig@0.1.0",
             controls=dict(distance_m=3, height_m=.6, yaw_rad=0, frame_y=0, sway_rad=0)),
        dict(id="home", component="hover.motion@0.1.0",
             controls=dict(hero_home=[0,.3,0], wander_m=0, lift_m=0)),
        dict(id="lamp", component="firefly.emitter@0.1.0", attach=dict(motion="home"),
             controls=dict(count=1, light_count=1, rest_level=.2, peak_intensity=.04 if on else 0, halo_m=.035)),
    ]
    if occupied:
        p["instances"] += [
            dict(id="stand", component="rest.motion@0.1.0", controls=dict(position_m=[0,.15,-.5])),
            dict(id="finish", component="matte.shading@0.1.0"),
            dict(id="screen", component="ellipsoid.geometry@0.1.0", controls=dict(radii_m=[.095]*3),
                 attach=dict(motion="stand", material="finish")),
        ]
    return lit(p)


def recipes(watch):
    for name, stem in [("ferry", "01-The-Last-Ferry"), ("signal", "03-The-Signal")]:
        for take in "AB":
            p = lib.load_json(watch / f"{stem}-{take}.json")
            variants = {"base": p, "full": lit(p)}
            if take == "A":
                variants.update(fast=lit(p, quality=0), mirror_off=lit(p, reflection=0),
                                contact_off=lit(p, contact=0), local_off=lit(p, local_gain=0),
                                dusk=lit(p, sky_from=[1.4,.9,.7], sky_to=[.45,.6,1.2],
                                         ramp_start_s=3, ramp_end_s=8))
            yield f"{name}-{take}", variants
            if name == "signal" and take == "A":
                yield "control", {f"{obj}-{lamp}": control(p, obj == "blocked", lamp == "on")
                                  for obj in ("open", "blocked") for lamp in ("off", "on")}


def main():
    from director.connected import prepare
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("watch", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    args.out.mkdir(parents=True)
    for name, variants in recipes(args.watch):
        reference = None
        for mode, p in variants.items():
            pkg = lib.check_package(ROOT, p["extensions"])
            result = prepare(p, lib, pkg, 960, pinned=mode == "base", verify_seeks=True)
            if reference is None:
                reference = result["sound"]
            if reference != result["sound"]:
                raise ValueError(f"{name}-{mode} changed the sound plan")
            p["library"] = result["lock"]
            (args.out / f"{name}-{mode}.json").write_text(json.dumps(p, indent=1) + "\n")


if __name__ == "__main__":
    main()
