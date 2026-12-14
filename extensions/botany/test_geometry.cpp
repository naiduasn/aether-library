// CPU-only shim for Metal vector operations. Compile the actual component.
#include <algorithm>
#include <cassert>
#include <cmath>
#include <iostream>
#include <simd/simd.h>
using namespace std;
using float3 = simd_float3;
#define float3(...) simd_make_float3(__VA_ARGS__)
inline float dot(float3 a, float3 b) { return simd_dot(a,b); }
inline float length(float3 a) { return simd_length(a); }
inline float3 mix(float3 a, float3 b, float t) { return a+(b-a)*t; }
inline float smoothstep(float lo, float hi, float x) {
    float t = clamp((x-lo)/(hi-lo),0.f,1.f);
    return t*t*(3-2*t);
}
#include "botany.metal"
#include "appearance.metal"
// Minimal test doubles for the optional hit adapter, without a loader.
using float2 = simd_float2;
#define float2(...) simd_make_float2(__VA_ARGS__)
inline float mix(float a, float b, float t) { return a+(b-a)*t; }
inline float3 cross(float3 a, float3 b) { return simd_cross(a,b); }
inline float3 normalize(float3 a) { return simd_normalize(a); }
struct SurfaceHit {
    float3 p, n, tangent;
    float2 uv;
    float t = 1e6f, facing, part;
};
SurfaceHit hit_miss() { return {}; }
struct SceneLight { float3 horizon, zenith, sun, sunColor; float day; };
#include "hit_adapter.metal"
using namespace botany;

const float3 calm = {0,0,0};

// Analytic test input only. A host samples the field at the world pivot
// and transforms the velocity into local coordinates before calling corner.
float3 sampleAt(float3 root, float seconds) {
    return float3(4*sin(seconds+root.x),1,3*cos(seconds-root.z));
}

void checkMesh(Plant c, Palette palette, float3 wind) {
    int total = 0;
    for (int p=0; p<patches(c); ++p) {
        int count = faces(c,p);
        total += count;
        if (roundPatch(c,p)) {
            for (int i=0; i<=rows(c,p); ++i)
                assert(length(point(c,wind,p,i,0).p-point(c,wind,p,i,columns(c,p)).p)==0);
        }
        for (int i=0; i<count; ++i) {
            Vertex a = corner(c,wind,p,i,0), b = corner(c,wind,p,i,1), d = corner(c,wind,p,i,2);
            assert(a.part==b.part && b.part==d.part);
            assert(length(simd_cross(b.p-a.p,d.p-a.p))>0);
            for (Vertex v : {a,b,d}) {
                assert(length(v.p)<c.length_m+2*c.width_m);
                assert(v.u>=0 && v.u<=1 && abs(v.v)<=1);
                Finish f = appearance(palette,v.part,v.u,v.v,.002f);
                assert(simd_reduce_min(f.albedo)>=0 && simd_reduce_max(f.albedo)<=1);
                assert(f.transmission>=0 && f.transmission<=palette.transmission);
            }
        }
    }
    int q = c.quality;
    int sheet = 32*q*q;
    int body = 12*q*(4*q-1);
    int expected = c.species==Daisy ? 160*q*q+body :
                   c.species==Samara ? sheet+body : sheet;
    assert(total==expected && total<=1836);
}

void checkPlant(Plant c, Palette palette, float3 root) {
    // Shoot through every diagonal of the close-up curled leaf, and just either side.
    if (c.species == Leaf && c.seed == 8 && c.quality == 3) {
        for (int row=0; row<rows(c,0); ++row) for (int col=0; col<columns(c,0); ++col) {
            int face = row*2*columns(c,0)+col;
            auto a = corner(c,calm,0,face,0).p;
            auto b = corner(c,calm,0,face,1).p;
            auto e = corner(c,calm,0,face,2).p;
            float3 n = normalize(cross(b-a,e-a));
            for (float shift : {-1.e-7f,0.f,1.e-7f}) {
                float3 o = .5f*(b+e) + .05f*n + shift*normalize(cross(n,b-e));
                assert(hit(c,calm,o,-n).t < .051f);
            }
        }
    }
    float3 w = sampleAt(root,1.25f);
    Frame start = axis(c,w,0);
    assert(length(start.p)==0 && start.y.y==1);
    for (int j=0; j<=columns(c,0); ++j)
        assert(length(point(c,w,0,0,j).p-point(c,calm,0,0,j).p)==0);
    auto tip = [&](float seconds){return axis(c,sampleAt(root,seconds),1).p;};
    float3 first = tip(1.25f);
    assert(length(tip(4)-first)>1e-5f);
    assert(length(tip(1.25f)-first)==0);
    Plant rigid = c;
    rigid.compliance = 0;
    assert(length(axis(rigid,w,1).p-axis(rigid,calm,1).p)==0);
    rigid.curl_rad = 0;
    assert(length(axis(rigid,w,1).p-float3(0,c.length_m,0))==0);
    // Single geometry probes, no image or lighting evaluation.
    float3 direction = {0,0,-1};
    float3 origin = {0,c.length_m*.51f,1};
    if (c.species==Samara) origin.y = 0;
    SurfaceHit h = hit(rigid,calm,origin,direction);
    assert(h.t>0 && h.t<2 && dot(h.n,direction)<0);
    assert(abs(length(h.tangent)-1)<1e-5f && abs(dot(h.n,h.tangent))<1e-5f);
    assert(h.uv.x>=0 && h.uv.x<=1 && abs(h.uv.y)<=1);
    assert(hit(rigid,calm,origin,-direction).t==1e6f);
    float arc = 0;
    for (int i=1; i<=64; ++i) {
        Frame f = axis(c,w,i/64.f);
        assert(abs(dot(f.x,f.y))<1e-5f && length(simd_cross(f.x,f.y)-f.z)<1e-5f);
        arc += length(f.p-axis(c,w,(i-1)/64.f).p);
    }
    assert(abs(arc/c.length_m-1)<.0001f);
    if (c.species==Daisy) {
        for (int p=2; p<10; ++p)
            assert(length(point(c,w,p,0,0).p-first)<.1f*c.width_m);
    } else if (c.species==Samara) {
        assert(length(point(c,w,0,0,0).p)<.1f*c.width_m);
        assert(length(point(c,w,1,1,1).p-point(c,calm,1,1,1).p)==0);
        assert(appearance(palette,Wing,.5f,-1,.001f).transmission <
               appearance(palette,Wing,.5f,0,.001f).transmission);
    } else if (c.species==Leaf) {
        int k = columns(c,0), r = rows(c,0);
        assert(point(c,w,0,r/4,0).part==Petiole);
        assert(length(point(c,w,0,r/2,0).p-point(c,w,0,r/2,k).p)>.6f*c.width_m);
    } else {
        Plant other = c;
        other.seed++;
        assert(length(point(c,w,0,4,0).p-point(other,w,0,4,0).p)>1e-7f);
    }
    for (c.quality=1; c.quality<=3; ++c.quality) {
        checkMesh(c,palette,calm);
        checkMesh(c,palette,w);
        checkMesh(c,palette,float3(-40,0,40));
        Plant extreme = c;
        extreme.seed = 2147483647;
        extreme.compliance = .5f;
        extreme.length_m = .01f;
        extreme.width_m = .0075f;
        extreme.curl_rad = -1.8f;
        checkMesh(extreme,palette,float3(0,0,-40));
    }
}

int main() {
    Plant c;
    Palette p;
    float3 root;
    int count = 0;
    auto read = [](float3 &v) {
        float x,y,z;
        cin >> x >> y >> z;
        v = float3(x,y,z);
    };
    while (cin >> c.species >> c.quality >> c.seed >> c.length_m >> c.width_m >> c.curl_rad >> c.compliance) {
        read(p.sheet); read(p.rib); read(p.core);
        cin >> p.roughness >> p.transmission;
        read(root);
        assert(cin);
        checkPlant(c,p,root);
        ++count;
    }
    assert(count==6);
}
