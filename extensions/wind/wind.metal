// aether.wind 0.1.0 · environmental wind field (L0.5B). Original source for Aether Library.
//
// One independently sampleable field: steady flow + plane gust fronts that travel downwind
// + seeded turbulence carried with the flow. Pure functions of (controls, position, time):
// no state, no clock wrap, so seeking, repeating and shutter samples are exact.
//
// Units: metres, Y up, absolute film seconds, velocity in m/s. Knows nothing of geometry,
// camera, materials or audio. Consumers decide how to respond; wind_lagged() is a stateless
// first-order response they may use.
//
// Hash: lowbias32 by Chris Wellons, skeeto/hash-prospector @ ddb158c3ca12e00baf0fb25b719bf29f236a3c1d,
// README.md, released into the public domain (UNLICENSE). Everything else is original.
// API and contract: extensions/wind/README.md.
#ifdef __METAL_VERSION__
#include <metal_stdlib>
using namespace metal;
#endif

// Address space of the controls reference. The host may define `thread` or `device` instead.
#ifndef WIND_CONSTANT
#define WIND_CONSTANT constant
#endif

#define WIND_MAX_GUSTS 4
#define WIND_LAG_TAPS 16

// Field order matches extension.json "gust_fields".
struct WindGust {
    float arrival_s;        // front crosses `origin` (film seconds)
    float peak_mps;         // added downwind speed at the gust's peak; 0 disables the slot
    float front_speed_mps;  // how fast the front travels downwind
    float rise_s;           // time from front to peak at any point
    float decay_s;          // e-folding time after the peak
    float lateral_offset_m; // across-wind centre of the gust band, from `origin`
    float lateral_width_m;  // Gaussian half-width of the band; 0 = unbounded front
};

// Field order matches extension.json "controls", then the gust array.
struct WindControls {
    float heading_deg;        // wind blows toward (cos h, 0, sin h)
    float speed_mps;          // steady speed at ref_height_m above origin.y
    float3 origin;            // gust reference point; origin.y is the ground for shear
    float ref_height_m;
    float shear_exponent;     // power-law profile; 0 = uniform with height
    float turbulence;         // 0..1, fraction of the local mean speed
    float turbulence_scale_m; // size of the largest eddies
    float vertical_ratio;     // vertical turbulence relative to horizontal
    float seed;               // integer, 0..65535
    WindGust gusts[WIND_MAX_GUSTS];
};

inline uint wind_hash(uint x) {
    x ^= x >> 16;
    x *= 0x7feb352du;
    x ^= x >> 15;
    x *= 0x846ca68bu;
    x ^= x >> 16;
    return x;
}

// Lattice value in [-1, 1]. Integer hashing keeps CPU and GPU results identical.
inline float wind_lattice(int x, int y, int z, uint key) {
    uint h = wind_hash(uint(x) ^ wind_hash(uint(y) ^ wind_hash(uint(z) ^ key)));
    return float(h >> 8) * (2.f / 16777215.f) - 1.f;
}

inline float wind_value_noise(float3 p, uint key) {
    float3 f = floor(p);
    float3 u = p - f;
    u = u * u * (3.f - 2.f * u);
    int x = int(f.x), y = int(f.y), z = int(f.z);
    float a = mix(wind_lattice(x, y, z, key), wind_lattice(x + 1, y, z, key), u.x);
    float b = mix(wind_lattice(x, y + 1, z, key), wind_lattice(x + 1, y + 1, z, key), u.x);
    float c = mix(wind_lattice(x, y, z + 1, key), wind_lattice(x + 1, y, z + 1, key), u.x);
    float d = mix(wind_lattice(x, y + 1, z + 1, key), wind_lattice(x + 1, y + 1, z + 1, key), u.x);
    return mix(mix(a, b, u.y), mix(c, d, u.y), u.z);
}

// Two octaves, stays within [-1, 1].
inline float wind_eddies(float3 q, uint key) {
    return (wind_value_noise(q, key) + .5f * wind_value_noise(q * 2.03f + 17.f, key ^ 0x9e3779b9u)) * (1.f / 1.5f);
}

inline float3 wind_direction(WIND_CONSTANT WindControls& c) {
    float a = c.heading_deg * 0.017453292f;
    return float3(cos(a), 0.f, sin(a));
}

// Time the gust front reaches p. Only the downwind distance from origin matters.
inline float wind_gust_arrival(WIND_CONSTANT WindControls& c, int i, float3 p) {
    return c.gusts[i].arrival_s + dot(p - c.origin, wind_direction(c)) / max(c.gusts[i].front_speed_mps, .1f);
}

// 0 before the front, smooth rise to 1 over rise_s, exponential decay after. Times the
// across-wind band when lateral_width_m > 0.
inline float wind_rise_area(float x) {
    return x*x*x*(1.f-.5f*x);
}
inline float wind_gust_sample(WIND_CONSTANT WindControls& c, int i, float3 p, float t, float width) {
    float tau = t - wind_gust_arrival(c, i, p);
    if (!(tau + .5f*width > 0.f) || !(c.gusts[i].peak_mps > 0.f))
        return 0.f;
    float rise = max(c.gusts[i].rise_s, 1.e-3f);
    float e;
    float decay = max(c.gusts[i].decay_s, 1.e-3f);
    // Integrate narrow gusts over the tap instead of sampling a spike at its centre.
    if (width > min(rise, decay)) {
        float lo = tau - .5f*width, hi = tau + .5f*width;
        float a = clamp(lo/rise, 0.f, 1.f), b = clamp(hi/rise, 0.f, 1.f);
        float area = rise * (wind_rise_area(b) - wind_rise_area(a));
        float start = max(lo, rise);
        if (hi > start) {
            float span = (hi-start)/decay;
            float mass = span < .001f ? span*(1.f-.5f*span) : 1.f-exp(-span);
            area += decay * exp(-(start-rise)/decay) * mass;
        }
        e = clamp(area/width, 0.f, 1.f);
    } else if (tau <= 0.f) {
        return 0.f;
    } else if (tau < rise) {
        float x = tau / rise;
        e = x * x * (3.f - 2.f * x);
    } else {
        e = exp(-(tau - rise) / max(c.gusts[i].decay_s, 1.e-3f));
    }
    if (c.gusts[i].lateral_width_m > 0.f) {
        float3 d = wind_direction(c);
        float lat = dot(p - c.origin, float3(-d.z, 0.f, d.x)) - c.gusts[i].lateral_offset_m;
        float w = lat / c.gusts[i].lateral_width_m;
        e *= exp(-w * w);
    }
    return e;
}

inline float wind_gust_envelope(WIND_CONSTANT WindControls& c, int i, float3 p, float t) {
    return wind_gust_sample(c, i, p, t, 0.f);
}

// Power-law profile, height clamped to [5 cm, 1 km] above origin.y, factor clamped to 2.
inline float wind_shear(WIND_CONSTANT WindControls& c, float3 p) {
    float a = clamp(c.shear_exponent, 0.f, .6f);
    if (a == 0.f)
        return 1.f;
    float h = clamp(p.y - c.origin.y, .05f, 1000.f);
    return min(pow(h / max(c.ref_height_m, .1f), a), 2.f);
}

// Velocity in m/s at world position p (metres) and absolute time t (seconds).
inline float3 wind_sample(WIND_CONSTANT WindControls& c, float3 p, float t, float width) {
    float3 d = wind_direction(c);
    float steady = max(c.speed_mps, 0.f);
    float along = steady;
    for (int i = 0; i < WIND_MAX_GUSTS; i++)
        along += c.gusts[i].peak_mps * wind_gust_sample(c, i, p, t, width);
    float3 v = d * along;
    float turb = clamp(c.turbulence, 0.f, 1.f);
    if (turb > 0.f && along > 0.f) {
        // Eddies ride the steady flow (frozen turbulence), so their pattern moves downwind.
        float3 q = (p - d * (steady * t)) / max(c.turbulence_scale_m, .1f);
        uint key = wind_hash(uint(clamp(c.seed, 0.f, 65535.f)) * 3u);
        float3 n = float3(wind_eddies(q, key), wind_eddies(q, key + 1u), wind_eddies(q, key + 2u));
        v += (d * n.x + float3(-d.z, 0.f, d.x) * n.z + float3(0.f, clamp(c.vertical_ratio, 0.f, 1.f) * n.y, 0.f)) *
             (along * turb);
    }
    return v * wind_shear(c, p);
}

inline float3 wind_velocity(WIND_CONSTANT WindControls& c, float3 p, float t) {
    return wind_sample(c, p, t, 0.f);
}

// Stateless first-order lag: the wind convolved with exp(-s/lag_s)/lag_s over the last
// 5 lag_s (16 taps, weights normalised so steady wind passes unchanged). lag_s <= 0 is direct.
inline float3 wind_lagged(WIND_CONSTANT WindControls& c, float3 p, float t, float lag_s) {
    if (!(lag_s > 0.f))
        return wind_velocity(c, p, t);
    float h = 5.f * lag_s / float(WIND_LAG_TAPS);
    float3 acc = float3(0.f, 0.f, 0.f);
    float sum = 0.f;
    for (int k = 0; k < WIND_LAG_TAPS; k++) {
        float s = (float(k) + .5f) * h;
        float w = exp(-s / lag_s);
        acc += w * wind_sample(c, p, t - s, h);
        sum += w;
    }
    return acc / sum;
}

// Upper bound on |wind_velocity| for these controls, for culling and tests.
inline float wind_speed_bound(WIND_CONSTANT WindControls& c) {
    float along = max(c.speed_mps, 0.f);
    for (int i = 0; i < WIND_MAX_GUSTS; i++)
        along += max(c.gusts[i].peak_mps, 0.f);
    float vr = clamp(c.vertical_ratio, 0.f, 1.f);
    return 2.f * along * (1.f + clamp(c.turbulence, 0.f, 1.f) * sqrt(2.f + vr * vr));
}
