"""Analytic single rays through the actual generated subject, water and emitter functions."""
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from proof import ROOT, control, lib, lit


def synthetic():
    signal = lib.load_json(ROOT / "extensions/connected/examples/the-signal.json")
    p = control(signal)
    del p["connected"]
    p["instances"] = [i for i in p["instances"] if not i["component"].startswith("sound.")]
    return p


class Rays(unittest.TestCase):
    def test_valid_control_ranges(self):
        for changes in (dict(quality=2), dict(limit=0), dict(environment=-1), dict(reflection=1.1),
                        dict(sky_to=[1, 2, float("nan")]), dict(ramp_start_s=8, ramp_end_s=8)):
            with self.subTest(changes=changes), self.assertRaises(lib.Invalid):
                p = synthetic()
                p["instances"][-1]["controls"].update(changes)
                lib.compose(p, pinned=False)

    def test_generated_branches(self):
        path = ROOT / "extensions/connected/examples/the-signal.json"
        for quality in (0, 1):
            p = lit(lib.load_json(path), quality=quality)
            world = lib.example_world(path)
            world["order"].append("fill")
            src = lib.compose(p, pinned=False, world=world)["metal"]
            self.assertNotIn("scene_emitter_light(", src)
            self.assertEqual(src.count("col += scene_emitter_glow("), 1)
            self.assertEqual(src.count("float3 incident = firefly_illuminance("), quality * 2)
            self.assertEqual(src.count("col += clamp(i_paper.tint"), quality)
            self.assertIn("Pose pose_glider = track_glide(t);", src)
            self.assertIn("paper_shade(i_paper, s, ld, scene_local(L.sun, p), L.day, t)", src)
            self.assertIn("botany_finish_shade(i_green, w, d, L, t)", src)

    @unittest.skipUnless(sys.platform == "darwin", "Apple SIMD headers required")
    def test_mirror_control(self):
        src = lib.compose(synthetic(), pinned=False)["metal"]
        # The CPU probe varies scene constants between calls to the same compiled functions.
        src = re.sub(r"^constant (\w+ i_)", r"\1", src, flags=re.M)
        src = re.sub(r"(?<![\w.])((?:\d+\.\d*|\.\d+)(?:[eE][+-]?\d+)?|\d+[eE][+-]?\d+)(?![\w.])", r"\1f", src)
        preamble = (HERE / "lake_harness.cpp").read_text().split('#include "composed.h"')[0]
        with tempfile.TemporaryDirectory() as tmp:
            probe = Path(tmp) / "probe.cpp"
            probe.write_text(preamble + ADAPTER + src + PROBE)
            exe = probe.with_suffix("")
            subprocess.run(["clang++", "-std=c++17", "-O1", str(probe), "-o", str(exe)], check=True)
            subprocess.run([str(exe)], check=True)


ADAPTER = """
using uint=unsigned; using std::asin; using std::atan2; using std::floor;
static inline F3 clamp(F3 a,float l,float h){return simd::clamp(a,mk3(l),mk3(h));}
static inline F3 min(F3 a,float h){return simd::min(a,mk3(h));}
static inline int min(int a,int b){return std::min(a,b);}
static inline int max(int a,int b){return std::max(a,b);}
"""

PROBE = r"""
#include <cassert>
int main(){
    const float t=.105f;
    Pose p=rest_motion(i_stand,t);
    F3 point=float3(0,0,-1), n=float3(0,1,0), d=normalize(float3(0,.3f,1));
    float depth=100.f;
    SceneLight L=sunlight_light(i_sun,t);
    F3 c=skyfill_subjects(point,d,t,L,&p,depth,float3(0));
    assert(abs(depth-(sqrt(1.09f)*.5f-.095f)) < 1.e-5f);
    assert(c.y > 0.f && skyfill_local(point,n,t,&p).y == 0);
    F3 eye=float3(0,.6f,-3);
    auto lake=[&](float power){
        i_lamp.peak_intensity=power;
        F4 caster=float4(p.pos,.095f);
        float z=100.f;
        F3 col=skyfill_lake(i_lake,i_fill,eye,normalize(point-eye),t,L,&caster,1,&p,.001f,z);
        assert(abs(z-length(point-eye)) < .0001f);
        return col;
    };
    F3 dark=lake(0.f), blocked=lake(.04f);
    assert(length(dark-blocked)<.00001f);
    p.pos.x=2;
    F3 e=skyfill_local(point,n,t,&p);
    auto pulse=firefly_pulse_directed(i_lamp,0,t,0.f,i_home.hero_home);
    F3 expected=firefly_illuminance(i_lamp,point,n,i_home.hero_home,pulse.intensity);
    assert(e.y > 0 && length(e-expected)<1.e-6f);
    // Looking back from the lamp, compare the real matte hit to exactly one diffuse term.
    p.pos.x=0;
    float z=2.f;
    F3 normal=normalize(i_home.hero_home-p.pos);
    auto sample=[&](){
        z=2.f;
        return skyfill_subjects(i_home.hero_home,-normal,t,L,&p,z,float3(0));
    };
    F3 bright=sample();
    F3 direct=skyfill_local(i_home.hero_home-z*normal,normal,t,&p);
    i_lamp.peak_intensity=0;
    F3 base=sample();
    assert(direct.y > 0 && length(bright-base-i_finish.albedo*direct/PI) < .00001f);
    i_lamp.peak_intensity=.04f;
    p.pos.x=2;
    assert(skyfill_local(point,n,-.01f,&p).y==0);
    F3 off=lake(0.f), open=lake(.04f);
    assert(open.y-off.y > .1f);
    i_fill.limit=.01f;
    assert(lake(.04f).y-off.y < .011f);
    i_fill.limit=8;
    i_fill.reflection=0;
    F3 local=lake(.04f);
    assert(local.y > off.y && local.y-off.y < e.y/PI);
    i_fill.local_gain=0;
    assert(length(lake(.04f)-off)<1.e-6f);
    i_fill.sky_from=float3(.25f);
    i_fill.sky_to=float3(.75f);
    SceneLight mid=skyfill_light(i_fill,L,4.f);
    assert(length(mid.zenith-.5f*L.zenith)<1.e-6f && length(mid.sun-L.sun)==0);
    printf("Mirror green delta %.6f, blocked %.6f, local only %.8f\n",
           open.y-off.y, blocked.y-dark.y, local.y-off.y);
}
"""
