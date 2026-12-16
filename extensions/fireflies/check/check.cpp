// CPU-only checks for aether.fireflies. No GPU, no rendering.
// Compiles the exact .metal sources as C++ through Apple's simd types. Run: check/run.zsh
#include <simd/simd.h>
#include <cmath>
#include <cstdio>
using namespace simd;
typedef unsigned int uint;
#define constant const
#define thread
#define float3(...) simd_make_float3(__VA_ARGS__)
#define float4(...) simd_make_float4(__VA_ARGS__)
#include "controls.h"
#include "../components/firefly.emitter/firefly.metal"
#include "../components/hover.motion/hover.metal"
#undef constant
#undef thread

static int failures = 0;
#define CHECK(c)                                                                                                       \
    do {                                                                                                               \
        if (!(c)) {                                                                                                    \
            std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c);                                                    \
            failures++;                                                                                                \
        }                                                                                                              \
    } while (0)
static float wrapd(float x) { return x - std::floor(x + .5f); }
static bool same(FireflyState a, FireflyState b) {
    return a.cycles == b.cycles && a.lock == b.lock && a.level == b.level && a.intensity == b.intensity;
}
static float dist(const HoverControls& h, int i) { return length(hover_home(h, i) - hover_home(h, 0)); }

// The hero is dark before its cue, then flashes once per period, peaking rise_fraction into the flash.
static void hero() {
    FireflyControls c = firefly_default();
    c.hero_start_s = 2.f;
    CHECK(firefly_pulse(c, 0, 1.99f, 0.f).level == 0.f);
    int flashes = 0;
    float prev = 0.f, best = 0.f, at = 0.f;
    for (int k = 0; k < int(10.f * c.period_s / .001f); k++) {
        float t = c.hero_start_s + k * .001f;
        float l = firefly_pulse(c, 0, t, 0.f).level;
        if (prev < .5f && l >= .5f)
            flashes++;
        if (k < int(c.period_s / .001f) && l > best) {
            best = l;
            at = t;
        }
        prev = l;
    }
    CHECK(flashes == 10);
    CHECK(std::fabs(at - (c.hero_start_s + c.rise_fraction * c.flash_s)) < .002f);
    CHECK(std::fabs(best - 1.f) < 1e-4f);
}

// Flies outside [0, count) are dark; every fly inside it shows light; intensity stays bounded.
static void count() {
    FireflyControls c = firefly_free_twinkle();
    c.count = 17;
    int lit = 0;
    float peak = 0.f;
    for (int i = -1; i <= 64; i++) {
        float most = 0.f;
        for (float t = 0.f; t < 3.f * c.period_s; t += .005f) {
            FireflyState s = firefly_pulse(c, i, t, 3.f);
            most = std::fmax(most, s.level);
            peak = std::fmax(peak, s.intensity);
        }
        if (i < 0 || i >= c.count)
            CHECK(most == 0.f);
        else if (most > .9f)
            lit++;
    }
    CHECK(lit == c.count);
    CHECK(peak <= c.peak_intensity * std::fmax(c.hero_gain, 1.f) * 1.0001f);
}

// Responders answer in a wave: a far fly locks later than a near one with the same identity.
static void delayed() {
    FireflyControls c = firefly_default();
    float t = c.lock_s + c.answer_spread_s + c.lock_ramp_s;
    CHECK(firefly_pulse(c, 5, t, 0.f).lock == 1.f);
    CHECK(firefly_pulse(c, 5, t, 20.f).lock == 0.f);
    CHECK(firefly_pulse(c, 5, t + 20.f / c.wave_mps, 20.f).lock == 1.f);
    // The release travels in the same wave.
    float r = c.release_s + c.answer_spread_s + c.release_ramp_s;
    CHECK(firefly_pulse(c, 5, r, 0.f).lock == 0.f);
    CHECK(firefly_pulse(c, 5, r, 20.f).lock == 1.f);
    // A dark meadow stays dark until the answer reaches each fly.
    FireflyControls d = firefly_last_firefly();
    CHECK(firefly_pulse(d, 9, d.lock_s - .01f, 4.f).level == 0.f);
}

// Locked flies share the hero's phase, one answer_lag behind; before and after they do not.
static void lock() {
    for (FireflyControls c : {firefly_default(), firefly_last_firefly(), firefly_one_wish()}) {
        HoverControls h = hover_meadow();
        float hf = 1.f / c.period_s, lag = c.answer_lag_s * hf;
        float latest = c.lock_s + c.answer_spread_s + 10.f / c.wave_mps + c.lock_ramp_s;
        int before = 0, apart = 0, n = c.count - 1;
        for (int i = 1; i < c.count; i++) {
            float d = std::fmin(dist(h, i), 10.f);
            float hero = firefly_pulse(c, 0, latest + 1.f, 0.f).cycles;
            FireflyState s = firefly_pulse(c, i, latest + 1.f, d);
            CHECK(s.lock == 1.f);
            CHECK(std::fabs(wrapd(s.cycles - (hero - lag))) < 1e-3f);
            float early = c.lock_s - .5f;
            if (std::fabs(wrapd(firefly_pulse(c, i, early, d).cycles - firefly_pulse(c, 0, early, 0.f).cycles + lag)) < .05f)
                before++;
            float late = c.release_s + c.answer_spread_s + 10.f / c.wave_mps + c.release_ramp_s + 40.f;
            FireflyState z = firefly_pulse(c, i, late, d);
            CHECK(z.lock == 0.f);
            if (std::fabs(wrapd(z.cycles - firefly_pulse(c, 0, late, 0.f).cycles + lag)) > .05f)
                apart++;
        }
        CHECK(before < n / 3);
        CHECK(apart > n / 2);
    }
}

// Phase and level never jump, and phase never runs backward, through lock, release and an early release.
static void continuity() {
    FireflyControls early = firefly_default();
    early.release_s = early.lock_s + 1.f;
    for (FireflyControls c : {firefly_default(), firefly_last_firefly(), firefly_one_wish(), early}) {
        float dt = .001f, hf = 1.f / c.period_s;
        for (int i = 0; i < c.count; i += 3) {
            float d = .37f * i;
            FireflyState a = firefly_pulse(c, i, -2.f, d);
            float worst = 0.f, slowest = 1.f;
            for (float t = -2.f + dt; t < c.release_s + 40.f; t += dt) {
                FireflyState b = firefly_pulse(c, i, t, d);
                float step = b.cycles - a.cycles;
                slowest = std::fmin(slowest, step);
                worst = std::fmax(worst, std::fmax(step, std::fabs(b.level - a.level) / 30.f));
                a = b;
            }
            CHECK(slowest > 0.f);
            CHECK(worst < 3.f * hf * dt * 1.5f);
        }
    }
}

// Pure functions: seeking backward or repeating a time gives the same bits.
static void seek() {
    FireflyControls c = firefly_last_firefly();
    HoverControls h = hover_meadow();
    for (int i = 0; i < 8; i++) {
        FireflyState forward[200];
        simd_float3 pos[200];
        for (int k = 0; k < 200; k++) {
            forward[k] = firefly_pulse(c, i, c.lock_s - 2.f + k * .05f, dist(h, i));
            pos[k] = hover_position(h, i, k * .05f, float3(0.f, 0.f, 0.f));
        }
        for (int k = 199; k >= 0; k--) {
            CHECK(same(forward[k], firefly_pulse(c, i, c.lock_s - 2.f + k * .05f, dist(h, i))));
            CHECK(simd_equal(pos[k], hover_position(h, i, k * .05f, float3(0.f, 0.f, 0.f))));
        }
    }
}

// Movement ignores light: changing every light cue leaves positions alone; wander stays bounded.
static void motion() {
    HoverControls h = hover_meadow();
    FireflyControls a = firefly_last_firefly(), b = a;
    b.hero_start_s += 5.f;
    b.lock_s += 7.f;
    b.release_s += 9.f;
    simd_float3 carry = float3(.3f, -.1f, 2.f);
    int changed = 0;
    for (int i = 0; i < a.count; i++)
        for (float t = 0.f; t < 60.f; t += .37f) {
            simd_float3 p = hover_position(h, i, t, float3(0.f, 0.f, 0.f));
            simd_float3 off = p - hover_home(h, i);
            CHECK(std::sqrt(off.x * off.x + off.z * off.z) <= h.wander_m * 1.0001f);
            CHECK(std::fabs(off.y) <= h.lift_m * 1.0001f);
            CHECK(simd_equal(hover_position(h, i, t, carry), p + carry));
            changed += firefly_pulse(a, i, t, dist(h, i)).level != firefly_pulse(b, i, t, dist(h, i)).level;
        }
    // The cue edit did change the light, and hover_position takes no light input at all.
    CHECK(changed > 100);
    // Homes stay in the box; the hero lives at hero_home.
    CHECK(simd_equal(hover_home(h, 0), h.hero_home));
    for (int i = 1; i < 64; i++) {
        simd_float3 q = simd_abs(hover_home(h, i) - h.center);
        CHECK(q.x <= h.extent.x && q.y <= h.extent.y && q.z <= h.extent.z);
    }
}

// Visible glow and actual illumination are separate: the halo never lights, light obeys 1/d^2.
static void glow_vs_light() {
    FireflyControls c = firefly_default();
    simd_float3 pos = float3(0.f, 1.f, 0.f), up = float3(0.f, 1.f, 0.f), ground = float3(0.f, 0.f, 0.f);
    simd_float3 o = float3(.05f, 1.f, -3.f), d = float3(0.f, 0.f, 1.f);
    float I = c.peak_intensity;
    FireflyControls bright = c;
    bright.halo_gain = 4.f;
    CHECK(simd_equal(firefly_illuminance(c, ground, up, pos, I), firefly_illuminance(bright, ground, up, pos, I)));
    CHECK(firefly_glow(bright, o, d, pos, I, .001f, 1e5f).y > firefly_glow(c, o, d, pos, I, .001f, 1e5f).y);
    // Inverse square well inside the range; nothing behind the surface or beyond range.
    float e1 = firefly_illuminance(c, float3(0.f, .9f, 0.f), up, pos, I).y;
    float e2 = firefly_illuminance(c, float3(0.f, .8f, 0.f), up, pos, I).y;
    CHECK(std::fabs(e1 / e2 - 4.f) < .05f);
    CHECK(firefly_illuminance(c, ground, -up, pos, I).y == 0.f);
    CHECK(firefly_illuminance(c, float3(0.f, 1.f - c.light_range_m, 0.f), up, pos, I).y == 0.f);
    // Closer than light_near_m it stops rising.
    float n1 = firefly_illuminance(c, float3(0.f, 1.f - .02f, 0.f), up, pos, I).y;
    float n2 = firefly_illuminance(c, float3(0.f, 1.f - .04f, 0.f), up, pos, I).y;
    CHECK(n1 < n2 * 1.0001f);
    // Glow is capped, hidden behind the host's depth and behind the camera, and zero when dark.
    simd_float3 core = firefly_glow(c, float3(0.f, 1.f, -.2f), d, pos, 10.f, .001f, 1e5f);
    CHECK(core.y <= c.glow_max * c.color.y * 1.0001f);
    CHECK(simd_reduce_max(firefly_glow(c, float3(0.f, 1.f, -3.f), d, pos, I, .001f, 2.f)) == 0.f);
    CHECK(simd_reduce_max(firefly_glow(c, float3(0.f, 1.f, 3.f), d, pos, I, .001f, 1e5f)) == 0.f);
    CHECK(simd_reduce_max(firefly_glow(c, float3(0.f, 1.f, -3.f), d, pos, 0.f, .001f, 1e5f)) == 0.f);
    // An unresolved fly keeps its energy: the core dims with the square of distance.
    FireflyControls point = c;
    point.halo_gain = 0.f;
    float g40 = firefly_glow(point, float3(0.f, 1.f, -40.f), d, pos, I, .001f, 1e5f).y;
    float g80 = firefly_glow(point, float3(0.f, 1.f, -80.f), d, pos, I, .001f, 1e5f).y;
    CHECK(std::fabs(g40 / g80 - 4.f) < .01f);
}

// The part under a ray is the fly with the strongest glow, ties go to the lower index, and -1 means none is visible.
static void part() {
    FireflyControls c = firefly_default();
    simd_float3 o = float3(0.f, 1.f, -3.f), d = float3(0.f, 0.f, 1.f), pos[64];
    float I[64];
    for (int i = 0; i < 64; i++) {
        pos[i] = float3(2.f + .5f * i, 1.f, 0.f); // well off the ray
        I[i] = c.peak_intensity;
    }
    CHECK(firefly_part(c, o, d, pos, I, .001f, 1e5f) == -1);
    c.count = 64;
    pos[63] = float3(.05f, 1.f, 0.f);
    pos[9] = float3(0.f, 1.f, 0.f);
    CHECK(firefly_part(c, o, d, pos, I, .001f, 1e5f) == 9); // on the ray beats near it
    I[9] = 0.f;
    CHECK(firefly_part(c, o, d, pos, I, .001f, 1e5f) == 63); // a dark fly is never the part, and 63 is reachable
    pos[3] = pos[9] = pos[63];
    I[3] = I[9] = I[63];
    CHECK(firefly_part(c, o, d, pos, I, .001f, 1e5f) == 3); // equal glow: the lower index
    CHECK(firefly_part(c, o, d, pos, I, .001f, 2.f) == -1);  // hidden behind the host's depth
    c.count = 3;
    CHECK(firefly_part(c, o, d, pos, I, .001f, 1e5f) == -1); // flies at or past count are not looked at
    c.count = 4;
    CHECK(firefly_part(c, o, d, pos, I, .001f, 1e5f) == 3);
}

// Peak time of the directed flash for a fly at home, scanned in 1 ms steps from t0.
static float peak_at(const FireflyControls& c, int i, float3 home, float t0) {
    float best = -1.f, at = 0.f;
    for (int k = 0; k < 20000; k++) {
        float t = t0 + k * .001f, l = firefly_directed_level(c, i, t, home);
        if (l > best) {
            best = l;
            at = t;
        }
    }
    return at;
}

// Directed pulse: off by default and then bit-identical to firefly_pulse; on, one flash per fly that
// arrives along the front at pulse_mps, lights a dark idle fly, never changes phase or lock, and works
// at large absolute times without wrapping.
static void directed() {
    HoverControls h = hover_meadow();
    for (FireflyControls c : {firefly_default(), firefly_last_firefly(), firefly_one_wish()})
        for (int i = 0; i < 64; i++)
            for (float t = -1.f; t < 40.f; t += .37f)
                CHECK(same(firefly_pulse_directed(c, i, t, dist(h, i), hover_home(h, i)), firefly_pulse(c, i, t, dist(h, i))));
    FireflyControls c = firefly_last_firefly();
    c.pulse_gain = 1.f;
    c.pulse_s = 500.f;
    c.pulse_mps = 2.f;
    c.pulse_width_s = .5f;
    c.lock_s = 590.f;
    c.release_s = 595.f;
    c.pulse_origin = float3(0.f, 0.f, 0.f);
    c.pulse_dir = float3(1.f, 0.f, 0.f);
    float3 near = float3(0.f, 1.f, 3.f), far = float3(4.f, 0.f, -3.f);
    float tn = peak_at(c, 5, near, 499.f), tf = peak_at(c, 5, far, 499.f);
    CHECK(std::fabs(tn - (500.f + .25f)) < .01f);
    CHECK(std::fabs(tf - tn - 2.f) < .01f); // 4 m further along the front at 2 m/s
    c.pulse_dir = float3(0.f, 0.f, 0.f);    // radial: 5 m from the origin
    CHECK(std::fabs(peak_at(c, 5, far, 499.f) - (500.f + 2.5f + .25f)) < .01f);
    // A dark idle fly (idle_gain 0, long before lock) flashes once as the front passes, and only then.
    FireflyState s = firefly_pulse_directed(c, 5, 502.75f, 0.f, far), base = firefly_pulse(c, 5, 502.75f, 0.f);
    CHECK(base.level == 0.f && s.level > .99f);
    CHECK(s.cycles == base.cycles && s.lock == base.lock);
    CHECK(s.intensity <= c.peak_intensity * 1.0001f);
    CHECK(firefly_pulse_directed(c, 5, 502.49f, 0.f, far).level == 0.f);
    CHECK(firefly_pulse_directed(c, 5, 503.01f, 0.f, far).level == 0.f);
    CHECK(firefly_pulse_directed(c, c.count, 502.75f, 0.f, far).level == 0.f);
    // Seeking backward reproduces the same bits.
    FireflyState fwd[64];
    for (int k = 0; k < 64; k++)
        fwd[k] = firefly_pulse_directed(c, 7, 502.f + k * .03f, 1.f, far);
    for (int k = 63; k >= 0; k--)
        CHECK(same(fwd[k], firefly_pulse_directed(c, 7, 502.f + k * .03f, 1.f, far)));
}

int main() {
    hero();
    count();
    delayed();
    lock();
    continuity();
    seek();
    motion();
    glow_vs_light();
    directed();
    part();
    if (failures) {
        std::printf("%d check(s) failed\n", failures);
        return 1;
    }
    std::printf("fireflies checks ok\n");
    return 0;
}
