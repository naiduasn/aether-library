// L0.2 study candidate: rain rings as a surface disturbance. Not part of the starter package.
//
// Adapted from gokayfem/glsl-studies @ 1dd7db63d48a661fd8d94471dfb5574ec6803c52,
// liquids/lib/14_rain_rings_on_a_pond.glsl. MIT License, Copyright (c) 2026 Gökay Aydoğan.
// Hash adapted from David Hoskins, "Hash without Sine". MIT License, Copyright (c) 2014 David Hoskins.
// Full notices: studies/LICENSES/. Provenance and exclusions: studies/PROVENANCE.md.
//
// Contract (see studies/README.md):
//   p, centre   position on the host water plane, metres (host x, z).
//   time, birth seconds on the film clock. Pass each shutter sample's own time. Pure function of
//               its inputs: no clock wrap, no state, so seeking backward is exact.
//   footprint   metres covered by one pixel at p. Rings fade out before they alias.
//   returns     surface slope (dh/dx, dh/dz). Host normal: normalize(float3(-s.x, 1, -s.y)).
// The host keeps camera, reflection, refraction, lighting and grade.
#ifdef __METAL_VERSION__
#include <metal_stdlib>
using namespace metal;
#endif

constant float RR_UNIT = 4.f;        // upstream units per metre (upstream: 0.25 m per unit)
constant float RR_LIFE = 1.32f;      // seconds until a ring has faded completely
constant float RR_CELL = .45f;       // metres; >= the radius a ring reaches in RR_LIFE plus its tail
constant int RR_MAX_PER_CELL = 4;    // candidate drops per cell per RR_LIFE slot (cost bound)

inline float rrBell(float x) { return exp(-x * x); }

// Hoskins hash13: float3 -> [0, 1).
inline float rrHash(float3 p) {
    p = fract(p * .1031f);
    p += dot(p, float3(p.z, p.y, p.x) + 31.32f);
    return fract((p.x + p.y) * p.z);
}

// One drop. strength ~1 matches the upstream study (it used .62-1.28).
inline float2 rrImpact(float2 p, float2 centre, float birth, float strength, float time, float footprint) {
    float age = time - birth;
    if (age <= 0.f || age >= RR_LIFE)
        return float2(0.f, 0.f);
    float2 d = (p - centre) * RR_UNIT;
    float r = length(d);
    // Broadening envelope, with shorter waves at the front.
    float x = r - .91f * age;
    float width = .056f + .144f * age;
    float wave = rrBell(x / width) * cos(49.f * x + 22.f * x * x + 2.8f * age);
    float splash = rrBell((r - .034f) / .024f) * exp(-age * 16.f);
    float fade = smoothstep(0.f, .048f, age) * (1.f - smoothstep(.55f, RR_LIFE, age));
    float band = rrBell(footprint * RR_UNIT * 30.f);
    return d / max(r, .01f) * (strength * fade * band * (.123f * wave / (1.f + 3.7f * age) + .43f * splash));
}

// Give each slot and candidate a distinct key without aliasing neighbouring cells.
inline float3 rrKey(float2 cell, float slot, int candidate, float seed) {
    return float3(cell.x, cell.y, slot * float(RR_MAX_PER_CELL) + float(candidate))
         + float3(7.13f, 3.71f, 1.37f) * seed;
}

// Scattered rain. Drop rate is decided at each drop's birth, so rings already on the water
// finish naturally when the rain stops.
struct RrRain {
    float rateFrom;   // drops per m^2 per second before rampFrom
    float rateTo;     // drops per m^2 per second after rampTo
    float rampFrom;   // seconds
    float rampTo;     // seconds
    float strength;
    float seed;
};

// ponytail: fixed 3x3 cells x 2 slots x RR_MAX_PER_CELL candidates. Rates above
// RR_MAX_PER_CELL / (RR_CELL^2 * RR_LIFE) (~15 drops/m^2/s) saturate; raise RR_MAX_PER_CELL if needed.
inline float2 rrRain(float2 p, RrRain rain, float time, float footprint) {
    float2 slope = float2(0.f, 0.f);
    if (footprint * RR_UNIT * 30.f > 3.f)
        return slope;  // bell < 1e-4: nothing visible, skip the loop
    float2 home = floor(p / RR_CELL);
    float now = floor(time / RR_LIFE);
    for (int slot = -1; slot <= 0; slot++)
        for (int j = -1; j <= 1; j++)
            for (int i = -1; i <= 1; i++)
                for (int k = 0; k < RR_MAX_PER_CELL; k++) {
                    float2 cell = home + float2(float(i), float(j));
                    float s = now + float(slot);
                    float3 key = rrKey(cell, s, k, rain.seed);
                    float birth = (s + rrHash(key)) * RR_LIFE;
                    float ramp = rain.rampTo > rain.rampFrom
                        ? smoothstep(rain.rampFrom, rain.rampTo, birth)
                        : (birth >= rain.rampFrom ? 1.f : 0.f);
                    float rate = rain.rateFrom + (rain.rateTo - rain.rateFrom) * ramp;
                    float expected = rate * RR_CELL * RR_CELL * RR_LIFE / float(RR_MAX_PER_CELL);
                    if (rrHash(key + float3(.37f, 5.1f, 2.9f)) >= expected)
                        continue;
                    float2 centre = (cell + float2(rrHash(key + float3(1.7f, 0.f, 0.f)),
                                                   rrHash(key + float3(0.f, 2.3f, 0.f)))) * RR_CELL;
                    float strength = rain.strength * (.62f + .66f * rrHash(key + float3(3.1f, 3.1f, 0.f)));
                    slope += rrImpact(p, centre, birth, strength, time, footprint);
                }
    return slope;
}
