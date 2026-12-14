"""Analytic single rays through the actual generated subject, water and emitter functions."""
import os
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


def run_probe(probe, project=None):
    """Compile the generated scene plus probe as C++ and run it."""
    src = lib.compose(synthetic() if project is None else project, pinned=False)["metal"]
    # The CPU probe varies scene constants between calls to the same compiled functions.
    src = re.sub(r"^constant (\w+ i_)", r"\1", src, flags=re.M)
    src = re.sub(r"(?<![\w.])((?:\d+\.\d*|\.\d+)(?:[eE][+-]?\d+)?|\d+[eE][+-]?\d+)(?![\w.])", r"\1f", src)
    preamble = (HERE / "lake_harness.cpp").read_text().split('#include "composed.h"')[0]
    with tempfile.TemporaryDirectory(dir=os.environ.get("SCRATCH")) as tmp:
        cpp = Path(tmp) / "probe.cpp"
        cpp.write_text(preamble + ADAPTER + src + probe)
        exe = cpp.with_suffix("")
        subprocess.run(["clang++", "-std=c++17", "-O1", str(cpp), "-o", str(exe)], check=True)
        subprocess.run([str(exe)], check=True)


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
        run_probe(PROBE)

    @unittest.skipUnless(sys.platform == "darwin", "Apple SIMD headers required")
    def test_reflected_emitter(self):
        run_probe(EMITTER_PROBE)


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

EMITTER_PROBE = r"""
#include <cassert>
// Flat water at y=0. The camera sees a fly 200 m away along the folded path: 150 m to the water, 50 m on,
// which holds the fly 6.7 m up, clear of the pixel grid, so no sampled ray meets water behind it.
static const float T=.105f, PIX=.001f;
static F3 eye=float3(0,20,0), water=float3(0,0,sqrt(150.f*150.f-400.f));
static F3 mirrored(F3 v){ return float3(v.x,-v.y,v.z); }
// One camera ray through pixel offset (a,b), seen directly (virtual source) and off the water.
static void rays(F3 lamp, float a, float b, float& direct, float& refl, float footprint=1.f){
    F3 d=normalize(water-eye+length(water-eye)*float3(a,b,0));
    float u=-eye.y/d.y;
    i_home.hero_home=mirrored(lamp);
    direct=scene_emitter_glow(eye,d,T,PIX,1.e5f).y;
    i_home.hero_home=lamp;
    refl=skyfill_emitter_glow(eye+u*d,mirrored(d),T,PIX,1.e5f,footprint*u).y;
}
int main(){
    assert(abs(surface_height(water.xz,T))<1.e-6f);
    i_lamp.glow_max=1.e9f;  // an energy check must not clip
    F3 out_dir=mirrored(normalize(water-eye));
    F3 lamp=water+50.f*out_dir;
    float S=length(water-eye)+50.f;
    i_home.hero_home=lamp;
    assert(length(hover_position(i_home,0,T,float3(0))-lamp)<1.e-5f);  // the fly is where we put it
    float I=firefly_pulse_directed(i_lamp,0,T,0.f,lamp).intensity;
    float total=I*i_lamp.color.y*(1.f+i_lamp.halo_gain);
    assert(total>0 && i_lamp.body_radius_m<.5f*PIX*S);  // the fly is subpixel

    // Pixel-grid energy over 64 subpixel phases, relative to the source's analytic energy.
    float lo[3]={9,9,9}, hi[3]={0,0,0}, mean[3]={0,0,0}, worst=0, peak=0;
    for(int px=0;px<8;px++) for(int py=0;py<8;py++){
        float sum[3]={0,0,0};
        for(int x=-6;x<6;x++) for(int y=-6;y<6;y++){
            float a=(x+px/8.f)*PIX, b=(y+py/8.f)*PIX, direct, refl, unused, leg;
            rays(lamp,a,b,direct,refl);
            rays(lamp,a,b,unused,leg,0.f);  // negative control: footprint from the water->source leg only
            worst=max(worst,abs(refl-direct)); peak=max(peak,direct);
            sum[0]+=direct; sum[1]+=refl; sum[2]+=leg;
        }
        for(int i=0;i<3;i++){
            float e=sum[i]*sq(PIX*S)/total;
            lo[i]=min(lo[i],e); hi[i]=max(hi[i],e); mean[i]+=e/64;
        }
    }
    printf("energy direct %.3f [%.3f, %.3f], reflected %.3f [%.3f, %.3f], leg-only %.3f [%.3f, %.3f]; "
           "worst per-ray error %.5f of peak\n", mean[0],lo[0],hi[0], mean[1],lo[1],hi[1], mean[2],lo[2],hi[2],
           worst/peak);
    assert(worst<.005f*peak);
    for(int i=0;i<2;i++) assert(abs(mean[i]-1)<.01f && lo[i]>.6f && hi[i]<1.4f);
    assert(lo[2]<.3f && hi[2]>2.f);  // without eye_distance the fly twinkles out between pixels

    // Exercise the actual lake dispatch too. A callback-only test would
    // miss an incorrect camera distance supplied by the receiver.
    {
        Pose screen=rest_motion(i_stand,T);
        screen.pos=float3(50,0,0);
        F4 proxy=mk4(screen.pos,.095f);
        SceneLight L=sunlight_light(i_sun,T);
        float direct, reflected;
        rays(lamp,0,0,direct,reflected);
        auto receiver=[&](float power){
            i_lamp.peak_intensity=power;
            float z=1.e5f;
            F3 col=skyfill_lake(i_lake,i_fill,eye,normalize(water-eye),T,L,&proxy,1,&screen,PIX,z);
            assert(abs(z-150.f)<.001f);
            return col.y;
        };
        float off=receiver(0.f), on=receiver(.04f);
        float expected=direct*skyfill_fresnel(out_dir.y);
        assert(expected>.1f && abs(on-off-expected)<.001f*expected);
    }

    // Blockers: depth is measured from the water point, not the camera.
    F3 r=out_dir;
    auto glow=[&](F3 pos,float depth){
        i_home.hero_home=pos;
        return skyfill_emitter_glow(water,r,T,PIX,depth,150.f).y;
    };
    assert(glow(lamp,50.1f)>0 && glow(lamp,49.9f)==0);
    // Behind the reflection origin, including a footprint-wide miss just behind it.
    F3 high=float3(0,5,0);  // raised origin, so the water check cannot hide a missing guard
    for(F3 pos : {high-10.f*r, high-.001f*r+float3(.01f,0,0)}){
        i_home.hero_home=pos;
        assert(pos.y>0 && skyfill_emitter_glow(high,r,T,PIX,1.e5f,150.f).y==0);
    }
    // Below water: the same ray and fly glow without the water, but not reflected.
    r=normalize(float3(0,-.05f,1));
    F3 sunk=water+10.f*r;
    i_home.hero_home=sunk;
    assert(sunk.y<0 && scene_emitter_glow(water,r,T,PIX,1.e5f).y>0 && glow(sunk,1.e5f)==0);

    // Local light: no light from below water, even onto a receiver facing it; then the per-channel limit.
    Pose p=rest_motion(i_stand,T);
    p.pos=float3(50,0,0);  // screen out of the way
    F3 at=float3(0,0,0), up=float3(0,1,0);
    i_fill.local_gain=1; i_fill.limit=64;
    i_home.hero_home=float3(0,-.3f,.1f);
    assert(firefly_illuminance(i_lamp,at,-up,i_home.hero_home,I).y>0 && skyfill_local(at,-up,T,&p).y==0);
    i_home.hero_home=float3(0,.3f,.1f);
    F3 free=skyfill_local(at,up,T,&p);
    assert(free.y>0 && free.y<64);
    i_fill.limit=.5f*free.y;
    F3 capped=skyfill_local(at,up,T,&p);
    for(int i=0;i<3;i++) assert(abs(capped[i]-min(free[i],i_fill.limit))<1.e-7f);
    assert(capped.y<free.y);
}
"""


if __name__ == "__main__":
    unittest.main()
