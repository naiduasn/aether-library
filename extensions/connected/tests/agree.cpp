// CPU-only agreement probe: the composed Metal track_<motion>(t) functions, compiled as C++ through Apple's
// simd types, against aetherlib.sample_pose. No GPU. composed.h (extracted Metal, floating literals suffixed
// to float as Metal reads them) and samples.h are generated per example by run.zsh.
#include <simd/simd.h>
#include <cmath>
#include <cstdio>
using namespace simd;
using std::abs; using std::exp; using std::pow; using std::sin; using std::cos; using std::sqrt;
#define constant const
#define thread
#define float2(...) simd_make_float2(__VA_ARGS__)
#define float3(...) simd_make_float3(__VA_ARGS__)
#define float4(...) simd_make_float4(__VA_ARGS__)
// Metal's mixed scalar overloads, which simd's single-type templates do not deduce.
static inline float min(float a, float b) { return a < b ? a : b; }
static inline float max(float a, float b) { return a > b ? a : b; }
static inline float clamp(float x, float a, float b) { return min(max(x, a), b); }
static inline float mix(float a, float b, float t) { return a + (b - a) * t; }
static inline simd::float3 mix(simd::float3 a, simd::float3 b, float t) { return a + (b - a) * t; }
static inline float smoothstep(float a, float b, float x) { float t = clamp((x - a) / (b - a), 0.f, 1.f); return t * t * (3.f - 2.f * t); }
static inline float sign(float x) { return x > 0.f ? 1.f : x < 0.f ? -1.f : 0.f; }
static inline float saturate(float x) { return clamp(x, 0.f, 1.f); }
// Engine helpers, as in Aether's engine/base.metal.
static const float PI = 3.14159265f, TAU = 6.28318531f;
static inline float sq(float x) { return x * x; }
static inline float sat(float x) { return saturate(x); }
static inline float ss(float a, float b, float x) { float t = sat((x - a) / (b - a)); return t * t * (3.f - 2.f * t); }
static inline float hash(simd::float2 p) {
    simd::float3 p3 = simd::fract(simd_make_float3(p.x, p.y, p.x) * simd_make_float3(.1031f, .1030f, .0973f));
    p3 += simd::dot(p3, simd_make_float3(p3.y, p3.z, p3.x) + 33.33f);
    return simd::fract((p3.x + p3.y) * p3.z);
}
static inline float noise(simd::float2 p) {
    simd::float2 i = simd::floor(p), f = simd::fract(p);
    f = f * f * (3.f - 2.f * f);
    return mix(mix(hash(i), hash(i + float2(1, 0)), f.x),
               mix(hash(i + float2(0, 1)), hash(i + 1.f), f.x), f.y);
}
static inline float fb(simd::float2 p, int count = 5) {
    float r = 0.f, a = .5f;
    for (int i = 0; i < count; i++) {
        r += noise(p) * a;
        p = float2(p.x * 1.63f - p.y * 1.22f, p.y * 1.63f + p.x * 1.22f) + 7.82f;
        a *= .5f;
    }
    return r;
}
#include "composed.h"
struct Sample { const char* motion; Pose (*track)(float); double t; double v[12]; };
#include "samples.h"

int main() {
    double pos = 0, axis = 0;
    int posAt = 0, axisAt = 0, n = int(sizeof samples / sizeof samples[0]);
    for (int i = 0; i < n; i++) {
        const Sample& s = samples[i];
        Pose p = s.track(float(s.t));
        simd::float3 got[4] = {p.pos, p.right, p.up, p.fwd};
        for (int k = 0; k < 12; k++) {
            double e = std::fabs(double(got[k / 3][k % 3]) - s.v[k]);
            if (std::isnan(e)) e = INFINITY;
            if (k < 3 ? e > pos : e > axis) (k < 3 ? pos : axis) = e, (k < 3 ? posAt : axisAt) = i;
        }
    }
    bool ok = pos <= 1e-4 && axis <= 1e-4;
    std::printf("%s: %d samples, max pos error %.3g m (%s t=%.4f), max axis error %.3g (%s t=%.4f) %s\n", EXAMPLE, n,
                pos, samples[posAt].motion, samples[posAt].t, axis, samples[axisAt].motion, samples[axisAt].t,
                ok ? "PASS" : "FAIL");
    return ok ? 0 : 1;
}
