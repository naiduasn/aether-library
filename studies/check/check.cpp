// CPU-only logic checks for the L0.2 studies. No GPU, no rendering.
// Compiles the exact .metal sources as C++ through Apple's simd types.
// Run: studies/check/run.zsh
#include <simd/simd.h>
#include <cmath>
#include <cstdio>
#include <cstdlib>
using namespace simd;
#define constant static const
#define float2(...) simd_make_float2(__VA_ARGS__)
#define float3(...) simd_make_float3(__VA_ARGS__)
static inline float saturate(float x) { return simd::clamp(x, 0.f, 1.f); }
#include "../rain-rings/rings.metal"
#include "../paper-crease/crease.metal"
#undef float2
#undef float3

static int failures = 0;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c); failures++; } } while (0)
static bool same(simd::float2 a, simd::float2 b) { return a.x == b.x && a.y == b.y; }
static bool near(float a, float b, float e) { return std::fabs(a - b) <= e; }

static void rings() {
    simd::float2 c = {0.f, 0.f};
    // Silent before birth and after the lifetime.
    CHECK(length(rrImpact(simd::float2{.05f, 0}, c, 2.f, 1.f, 1.99f, 0.f)) == 0.f);
    CHECK(length(rrImpact(simd::float2{.05f, 0}, c, 2.f, 1.f, 2.f + RR_LIFE, 0.f)) == 0.f);
    // The front travels at .91 upstream units/s = .2275 m/s. Find the strongest slope at age .5 s.
    float best = 0.f, at = 0.f;
    for (int i = 1; i < 400; i++) {
        float r = i * .0005f;
        float m = length(rrImpact(simd::float2{r, 0}, c, 0.f, 1.f, .5f, 0.f));
        if (m > best) { best = m; at = r; }
    }
    CHECK(best > 0.f);
    CHECK(near(at, .91f * .5f / RR_UNIT, .015f));
    // Slope points along the radius, so rings stay round.
    simd::float2 s = rrImpact(simd::float2{0, at}, c, 0.f, 1.f, .5f, 0.f);
    CHECK(near(std::fabs(s.y), best, best * 1e-3f) && near(s.x, 0.f, best * 1e-3f));
    // Ring wavelength is ~3.2 cm. At 2 cm pixels it would alias, so it must be gone (<1%).
    CHECK(length(rrImpact(simd::float2{at, 0}, c, 0.f, 1.f, .5f, .02f)) < .01f * best);

    RrRain rain = {12.f, 0.f, 4.f, 6.f, 1.f, 3.f};
    // Pure in time: seeking backward and returning gives identical results.
    simd::float2 p = {.31f, -.47f};
    simd::float2 a = rrRain(p, rain, 3.3f, .0005f);
    rrRain(p, rain, .7f, .0005f);
    CHECK(same(a, rrRain(p, rain, 3.3f, .0005f)));
    // Continuous across the time-slot boundary, and over a grid of positions.
    float jump = 0.f, step = 0.f;
    int alive = 0;
    for (int i = 0; i < 40; i++)
        for (int j = 0; j < 40; j++) {
            simd::float2 q = {i * .023f - .4f, j * .023f - .4f};
            float t = 2.f * RR_LIFE;
            // Compare equal intervals immediately before, across and after the boundary.
            // A different storm 300 ms later has an unrelated number of active drops.
            auto sample = [&](float dt) { return rrRain(q, rain, t + dt, .0005f); };
            auto left = sample(-1e-4f), right = sample(1e-4f);
            float crossing = length(left - right);
            float adjacent = std::fmax(length(left - sample(-3e-4f)), length(right - sample(3e-4f)));
            CHECK(crossing <= 1.1f * adjacent + 1e-6f);
            jump = std::fmax(jump, crossing);
            step = std::fmax(step, adjacent);
            float m = length(rrRain(q, rain, 2.5f, .0005f));
            alive += m > 0.f;
            // Rain stops at 6 s; every ring is gone one lifetime later.
            CHECK(length(rrRain(q, rain, 6.f + RR_LIFE + .01f, .0005f)) == 0.f);
        }
    CHECK(jump < 2.f * step);  // no pop at the slot boundary beyond ordinary motion
    CHECK(alive > 200);  // rings actually cover the water while it rains
    // No 3 s loop as upstream had: the field differs one upstream period later.
    float diff = 0.f;
    for (int i = 0; i < 40; i++) {
        simd::float2 q = {i * .023f - .4f, .1f};
        diff += length(rrRain(q, rain, 2.5f, .0005f) - rrRain(q, rain, 5.5f, .0005f));
    }
    CHECK(diff > 0.f);
    CHECK(length(rrKey(c, 1, 1, 3) - rrKey(simd::float2{17, 0}, 1, 0, 3)) > 0.f);
    CHECK(length(rrKey(c, 1, 0, 4) - rrKey(simd::float2{0, 1}, 1, 0, 3)) > 0.f);
    RrRain abrupt = {12.f, 0.f, 3.f, 3.f, 1.f, 2.f};
    CHECK(length(rrRain(c, abrupt, 2.5f, .0005f)) > 0.f);
    CHECK(length(rrRain(c, abrupt, 3.f + RR_LIFE, .0005f)) == 0.f);
    std::printf("rings: front %.4f m at 0.5 s, peak slope %.3f, boundary jump %.2e vs interior step %.2e, %d/1600 pixels disturbed\n",
                at, best, jump, step, alive);
}

static void crease() {
    // Bending further keeps the paper's length.
    for (float turn = .3f; turn < 3.1f; turn += .4f)
        CHECK(near(pcHingeRadius(.0225f, turn) * turn, .0225f, 1e-6f));
    // Half cylinder centred at (0, -R): starts at the origin heading +x, curves down.
    float R = .01f, H = .001f, W = .05f;
    simd::float2 o2 = {0, 0}, ax = {1, 0};
    auto hit = [&](simd::float3 o, simd::float3 d) { return pcSector(o, d, o2, ax, R, 3.14159265f, .2f, H, W, pcMiss()); };
    PcHit h = hit(simd::float3{0, .1f, 0}, simd::float3{0, -1, 0});
    CHECK(near(h.t, .1f - H, 1e-6f) && near(h.s, .2f, 1e-6f) && near(h.depth, H, 1e-9f) && !h.cut);
    CHECK(near(h.n.y, 1.f, 1e-5f));
    PcHit parallel = hit(simd::float3{0, .1f, -W}, simd::float3{0, -1, 0});
    CHECK(!parallel.cut && near(parallel.t, h.t, 1e-6f));
    // Off-centre ray: arc position grows with the angle.
    float x = .005f, y = -R + std::sqrt((R + H) * (R + H) - x * x);
    h = hit(simd::float3{x, .1f, 0}, simd::float3{0, -1, 0});
    CHECK(near(h.t, .1f - y, 1e-6f) && near(h.s, .2f + R * std::atan2(x, y + R), 1e-6f));
    // Ray from inside the bend sees the inner face, normal pointing back to the centre.
    h = hit(simd::float3{0, -R, 0}, simd::float3{0, 1, 0});
    CHECK(near(h.t, R - H, 1e-6f) && near(h.depth, -H, 1e-9f) && near(h.n.y, -1.f, 1e-5f));
    // Looking down the crease line at the end: the exposed cut, through the thickness.
    h = hit(simd::float3{0, H * .5f, 1}, simd::float3{0, 0, -1});
    CHECK(h.cut && near(h.t, 1.f - W, 1e-6f) && near(h.depth, H * .5f, 1e-6f) && h.n.z == 1.f);
    h = hit(simd::float3{0, H * .5f, -1}, simd::float3{0, 0, 1});
    CHECK(h.cut && h.n.z == -1.f);
    // Outside the span or beyond the width: miss. Behind the ray: miss.
    CHECK(hit(simd::float3{-.005f, .1f, 0}, simd::float3{0, -1, 0}).t == PC_INF);
    CHECK(hit(simd::float3{0, .1f, W * 1.1f}, simd::float3{0, -1, 0}).t == PC_INF);
    CHECK(hit(simd::float3{0, .1f, 0}, simd::float3{0, 1, 0}).t == PC_INF);
    // A nearer earlier hit wins.
    PcHit near0 = pcMiss();
    near0.t = .01f;
    CHECK(pcSector(simd::float3{0, .1f, 0}, simd::float3{0, -1, 0}, o2, ax, R, 3.14159265f, 0.f, H, W, near0).t == .01f);

    // Coating crazes only on the outer face, near the crease.
    int crazed = 0, innerCrazed = 0, farCrazed = 0;
    float plyMax = 0.f;
    for (int i = 0; i < 200; i++)
        for (int j = 0; j < 20; j++) {
            simd::float2 uv = {.2f + i * .0001f, j * .002f};
            crazed += pcCrease(uv, H, false, .21f, .0084f, H, 1e-5f).coat < .5f;
            innerCrazed += pcCrease(uv, -H, false, .21f, .0084f, H, 1e-5f).coat < 1.f;
            farCrazed += pcCrease(uv + simd::float2{.1f, 0}, H, false, .21f, .0084f, H, 1e-5f).coat < .99f;
            plyMax = std::fmax(plyMax, pcCrease(uv, 0.f, true, .21f, .0084f, H, 1e-5f).ply);
        }
    CHECK(crazed > 50 && innerCrazed == 0 && farCrazed == 0);
    CHECK(plyMax > .5f);
    // Seen from far away the fibre relief averages out instead of shimmering.
    PcSurface farS = pcCrease(simd::float2{.21f, .01f}, H, false, .21f, .0084f, H, .01f);
    CHECK(near(farS.bump.x, 0.f, 1e-5f) && near(farS.bump.y, 0.f, 1e-5f) && near(farS.albedo, 1.f, 1e-5f));
    std::printf("crease: %d/4000 outer samples crazed near the crease, 0 inner, 0 far; ply peak %.2f\n", crazed, plyMax);
}

int main() {
    rings();
    crease();
    std::printf(failures ? "%d FAILED\n" : "all checks passed\n", failures);
    return failures ? 1 : 0;
}
