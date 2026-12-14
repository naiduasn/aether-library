// hover.motion: bounded wander of a small group around stable homes. Native to aether.fireflies.
// fmix32 is MurmurHash3's finalizer (Austin Appleby, public domain).
//
// Movement only: it knows nothing about light, so changing a light cue cannot move a fly.
// Member 0 lives at hero_home. carry_m is a displacement the host adds, for example from the
// wind sampler; pass zero without one. Pure function of its inputs; seeking is exact.

uint hover_fmix(uint h) {
    h ^= h >> 16;
    h *= 0x85ebca6bu;
    h ^= h >> 13;
    h *= 0xc2b2ae35u;
    h ^= h >> 16;
    return h;
}
float hover_unit(int seed, int i, uint salt) {
    uint h = hover_fmix(uint(seed) * 0x9e3779b9u ^ hover_fmix(uint(i) * 0x632be5abu + salt));
    return float(h >> 8) * (1.f / 16777216.f);
}
float3 hover_home(constant HoverControls& c, int i) {
    if (i == 0)
        return c.hero_home;
    float3 u = float3(hover_unit(c.seed, i, 1u), hover_unit(c.seed, i, 2u), hover_unit(c.seed, i, 3u));
    return c.center + (2.f * u - 1.f) * c.extent;
}
// Horizontal wander stays within wander_m of home, vertical within lift_m.
float3 hover_position(constant HoverControls& c, int i, float t, float3 carry_m) {
    float f = c.wander_hz * (.7f + .6f * hover_unit(c.seed, i, 4u));
    float a = 6.28318531f * hover_unit(c.seed, i, 5u);
    float w = 6.28318531f * f * t;
    float3 off = float3(c.wander_m * (.7f * sin(w + a) + .3f * sin(2.3f * w + 2.f * a)), c.lift_m * sin(1.7f * w + 3.f * a),
                        c.wander_m * (.7f * cos(.9f * w + a) + .3f * sin(1.9f * w + 4.f * a)));
    // .7 + .3 per axis can reach wander_m on both axes at once; scale the pair back into the disc.
    float r = sqrt(off.x * off.x + off.z * off.z);
    float k = r > c.wander_m && r > 0.f ? c.wander_m / r : 1.f;
    return hover_home(c, i) + float3(off.x * k, off.y, off.z * k) + carry_m;
}
