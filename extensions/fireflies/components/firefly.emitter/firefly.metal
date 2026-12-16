// firefly.emitter: an emissive subject with a parameterized pulse and group phase lock on cue.
// Native to aether.fireflies. fmix32 is MurmurHash3's finalizer (Austin Appleby, public domain).
//
// Emission only. Positions come from any motion (hover.motion or another) and are passed in.
// Pure functions of their inputs: no state, no clock wrap, so seeking and repeats are exact.
// Units: metres, seconds, +y up, scene-linear colour. Fly 0 is the hero; 1..count-1 respond.
//
// Phase model, in cycles (fract() is the position inside one flash cycle):
//   free(t)   = free0 + f t                      each fly's own rhythm
//   target(t) = (t - hero_start_s) / period_s - answer_lag_s / period_s
//   lock      L = lock_s + delay, release R = release_s + delay,
//             delay = distance_m / wave_mps + answer_spread_s * unit(seed, i)
//   L..R      cycles = free + w(t) D(t), D = d0 + (1/period_s - f)(t - L), d0 the nearest wrap at L
//   after R   cycles = A + f (t - R) + g(t) (1/period_s - f)(t - R), A = cycles at R
// Every branch meets the previous one at its boundary, so the phase never jumps.

struct FireflyState {
    float cycles;    // flash phase in cycles
    float lock;      // 0 free running to 1 locked to the hero
    float level;     // flash envelope with gates and idle gain, 0..1
    float intensity; // scene-linear intensity: illuminance at 1 m on a facing surface
};

uint firefly_fmix(uint h) {
    h ^= h >> 16;
    h *= 0x85ebca6bu;
    h ^= h >> 13;
    h *= 0xc2b2ae35u;
    h ^= h >> 16;
    return h;
}
// Stable uniform in [0, 1) for fly i. salt picks an independent stream.
float firefly_unit(int seed, int i, uint salt) {
    uint h = firefly_fmix(uint(seed) * 0x9e3779b9u ^ firefly_fmix(uint(i) * 0x632be5abu + salt));
    return float(h >> 8) * (1.f / 16777216.f);
}
// Smoothstep that treats a == b as a step.
float firefly_ss(float a, float b, float x) {
    float u = b > a ? clamp((x - a) / (b - a), 0.f, 1.f) : (x < a ? 0.f : 1.f);
    return u * u * (3.f - 2.f * u);
}
float firefly_period(constant FireflyControls& c) { return max(c.period_s, .05f); }
// Free running rate of fly i in Hz. The hero runs at exactly 1 / period_s.
float firefly_rate(constant FireflyControls& c, int i) {
    float j = i == 0 ? 0.f : c.period_jitter * (2.f * firefly_unit(c.seed, i, 1u) - 1.f);
    return 1.f / (firefly_period(c) * (1.f + j));
}
// How long after the cue fly i answers: a wave out from the hero plus a per-fly spread.
float firefly_delay(constant FireflyControls& c, int i, float distance_m) {
    if (i == 0)
        return 0.f;
    return max(distance_m, 0.f) / max(c.wave_mps, .01f) + c.answer_spread_s * firefly_unit(c.seed, i, 2u);
}
// One flash per cycle: a sin^2 bump of length flash_s peaking at rise_fraction, then rest at rest_level.
float firefly_envelope(constant FireflyControls& c, float cycles) {
    float duty = clamp(c.flash_s / firefly_period(c), .01f, .95f);
    float u = (cycles - floor(cycles)) / duty;
    if (u >= 1.f)
        return c.rest_level;
    float r = clamp(c.rise_fraction, .05f, .95f);
    float v = u < r ? .5f * u / r : .5f + .5f * (u - r) / (1.f - r);
    float b = sin(3.14159265f * v);
    return c.rest_level + (1.f - c.rest_level) * b * b;
}

// distance_m: distance from the hero's home to this fly's home, from the motion the host uses.
FireflyState firefly_pulse(constant FireflyControls& c, int i, float t, float distance_m) {
    FireflyState s;
    s.cycles = 0.f;
    s.lock = 0.f;
    s.level = 0.f;
    s.intensity = 0.f;
    if (i < 0 || i >= c.count)
        return s;
    float hf = 1.f / firefly_period(c);
    float hero = (t - c.hero_start_s) * hf;
    if (i == 0) {
        s.cycles = hero;
        s.lock = 1.f;
        s.level = t < c.hero_start_s ? 0.f : firefly_envelope(c, hero);
        s.intensity = s.level * c.peak_intensity * c.hero_gain;
        return s;
    }
    float f = firefly_rate(c, i), df = hf - f;
    float delay = firefly_delay(c, i, distance_m);
    float L = c.lock_s + delay, R = max(c.release_s + delay, L);
    float free0 = firefly_unit(c.seed, i, 3u);
    float lag = c.answer_lag_s * hf;
    float d0 = (c.lock_s + delay - c.hero_start_s) * hf - lag - (free0 + f * L);
    d0 -= floor(d0 + .5f);
    if (t < R) {
        float w = firefly_ss(L, L + c.lock_ramp_s, t);
        s.cycles = free0 + f * t + w * (d0 + df * max(t - L, 0.f));
        s.lock = w;
    } else {
        float wr = firefly_ss(L, L + c.lock_ramp_s, R);
        float g = wr * (1.f - firefly_ss(R, R + c.release_ramp_s, t));
        s.cycles = free0 + f * R + wr * (d0 + df * (R - L)) + f * (t - R) + g * df * (t - R);
        s.lock = g;
    }
    // A fly wakes as it starts to answer and stays awake after release.
    float awake = firefly_ss(L, L + c.lock_ramp_s, t);
    s.level = (c.idle_gain + (1.f - c.idle_gain) * awake) * firefly_envelope(c, s.cycles);
    s.intensity = s.level * c.peak_intensity;
    return s;
}

// Directed pulse: one authored flash at absolute film time pulse_s that travels from pulse_origin at
// pulse_mps, as a plane front along pulse_dir, or outward in every direction when pulse_dir is zero.
// home is the fly's fixed home, so the arrival time does not drift with wander. It lifts the level
// even of a dark idle fly and never touches the phase, so the lock is unchanged.
float firefly_directed_level(constant FireflyControls& c, int i, float t, float3 home) {
    if (c.pulse_gain <= 0.f || i < 0 || i >= c.count)
        return 0.f;
    float3 r = home - c.pulse_origin;
    float ld = length(c.pulse_dir);
    float dist = ld > 0.f ? max(dot(r, c.pulse_dir) / ld, 0.f) : length(r);
    float u = (t - c.pulse_s - dist / max(c.pulse_mps, .01f)) / max(c.pulse_width_s, .01f);
    if (u <= 0.f || u >= 1.f)
        return 0.f;
    float b = sin(3.14159265f * u);
    return c.pulse_gain * b * b;
}
// firefly_pulse with the directed pulse merged in: the brighter of the two sets the level.
FireflyState firefly_pulse_directed(constant FireflyControls& c, int i, float t, float distance_m, float3 home) {
    FireflyState s = firefly_pulse(c, i, t, distance_m);
    float d = firefly_directed_level(c, i, t, home);
    if (d > s.level) {
        s.level = d;
        s.intensity = d * c.peak_intensity * (i == 0 ? c.hero_gain : 1.f);
    }
    return s;
}

// Visible glow seen along a camera ray: a body core plus an optional halo. It adds radiance to the
// pixel and never lights anything. d is unit length. pixel_rad is the pixel's angular size, so an
// unresolved fly spreads over one pixel and keeps its energy. depth is the host's nearest hit.
float3 firefly_glow(constant FireflyControls& c, float3 o, float3 d, float3 pos, float intensity, float pixel_rad,
                    float depth) {
    float s = dot(pos - o, d);
    if (intensity <= 0.f || s <= 0.f || s >= depth)
        return float3(0.f, 0.f, 0.f);
    float3 q = pos - o - d * s;
    float r2 = dot(q, q);
    float core = max(c.body_radius_m, .5f * pixel_rad * s);
    float halo = max(c.halo_m, core);
    if (r2 > 16.f * halo * halo)
        return float3(0.f, 0.f, 0.f);
    // Each lobe integrates to its share of the intensity over the plane facing the camera.
    float k = exp(-r2 / (core * core)) / (core * core) + c.halo_gain * exp(-r2 / (halo * halo)) / (halo * halo);
    return c.color * min(intensity * k / 3.14159265f, c.glow_max);
}

// Which fly a camera ray sees: the index of the fly whose glow is strongest along it, or -1 when none
// adds a visible glow. pos[i] and intensity[i] are what the host passes firefly_glow for fly i at the
// frame's time, for i < count; count is at most 64, the number of part ids. Glow itself is not changed.
// The smallest glow that counts as visible is 1/512, about half a step of an 8 bit channel.
int firefly_part(constant FireflyControls& c, float3 o, float3 d, thread const float3* pos, thread const float* intensity,
                 float pixel_rad, float depth) {
    int best = -1;
    float top = 1.f / 512.f;
    int n = c.count < 64 ? c.count : 64;
    for (int i = 0; i < n; i++) {
        float3 g = firefly_glow(c, o, d, pos[i], intensity[i], pixel_rad, depth);
        float m = max(g.x, max(g.y, g.z));
        if (m > top) {
            top = m;
            best = i;
        }
    }
    return best;
}

// Actual illumination of a surface point p with unit normal n: inverse square, cosine, clamped
// below light_near_m and windowed to zero at light_range_m. The halo never contributes.
float3 firefly_illuminance(constant FireflyControls& c, float3 p, float3 n, float3 pos, float intensity) {
    float3 l = pos - p;
    float d2 = dot(l, l), range2 = c.light_range_m * c.light_range_m;
    if (intensity <= 0.f || d2 >= range2)
        return float3(0.f, 0.f, 0.f);
    float near = max(c.light_near_m, c.body_radius_m);
    float cosine = max(dot(n, l), 0.f) / sqrt(max(d2, 1.e-12f));
    float w = 1.f - (d2 / range2) * (d2 / range2);
    return c.color * (intensity * cosine * w * w / max(d2, near * near));
}
