// Original Aether Library motion. Append after metal_stdlib and the generated Controls.
namespace meadow_motion {
struct Sample {
    float3 position, velocity, right, up, forward;
};

// Integral of a linear speed ramp from rest, then unit speed.
inline float travel(float age, float ramp) {
    return age < ramp ? 0.5f * age * age / ramp : age - 0.5f * ramp;
}

// Integer mixing keeps phase independent of the draw list and slot count.
inline float phase(uint seed, uint subject) {
    uint h = subject * 2654435761u + seed;
    h ^= h >> 16;
    h *= 2246822519u;
    h ^= h >> 13;
    return float(h >> 8) * (6.283185307f / 16777216.0f);
}

// Authored yaw stays defined even when stopped, reversing or travelling vertically.
inline Sample orient(float3 p, float3 v, float yaw, float bank, float follow) {
    float3 side = float3(cos(yaw), 0, -sin(yaw));
    float3 ahead = float3(sin(yaw), 0, cos(yaw));
    float pitch = follow * atan2(v.y, sqrt(v.x*v.x + v.z*v.z + 0.04f));
    float3 forward = cos(pitch) * ahead + float3(0, sin(pitch), 0);
    float3 normal = cross(forward, side);
    float3 right = cos(bank) * side + sin(bank) * normal;
    return Sample{p, v, right, cross(forward, right), forward};
}

// Supply two fixed world velocities per path. Wind changes linearly after spin-up.
// slot = -1 for a solo performance, otherwise a persistent cell in a 5x5 formation.
inline Sample evaluate(Controls c, uint subject, int slot, float shutter,
                       float3 windStart, float3 windEnd) {
    float age = max(0.0f, shutter - c.release_s);
    float rate = min(age / c.ramp_s, 1.0f);
    float u = travel(age, c.ramp_s);
    float gust = max(0.0f, age - c.ramp_s);
    float3 delta = c.wind_gain * (windEnd - windStart);
    float3 cruise = c.wind_gain * windStart - float3(0, c.sink_mps, 0)
                  + c.speed_mps * float3(sin(c.heading_rad), 0, cos(c.heading_rad));
    float3 p = c.origin_m + cruise * u + delta * travel(gust, c.transition_s);
    float3 v = cruise * rate + delta * min(gust / c.transition_s, 1.0f);

    float phi = phase(uint(c.seed), subject);
    float tau = 6.283185307f;
    float spin = tau * c.spin_hz;
    float yaw = c.heading_rad + spin * u;
    // Start exactly on the release point regardless of rotor phase.
    float a = phi + spin * u;
    p += c.radius_m * float3(sin(a) - sin(phi), 0, cos(a) - cos(phi));
    v += c.radius_m * spin * rate * float3(cos(a), 0, -sin(a));

    if (slot >= 0) {
        float x = min(max((shutter - c.gather_s) / c.join_s, 0.0f), 1.0f);
        float blend = x*x*(3.0f - 2.0f*x);
        float3 cell = float3(slot % 5 - 2, 0, slot / 5 - 2);
        p += cell * (c.spread_m + (c.spacing_m - c.spread_m) * blend);
        v += cell * ((c.spacing_m - c.spread_m) * 6.0f*x*(1.0f-x) / c.join_s);
    }

    // Independent sway around the common path, faded in over the release ramp.
    float w = tau * c.sway_hz;
    float b = phi + w*u;
    float d = 2.0f*phi + 0.73f*w*u;
    float3 wave = float3(sin(b), sin(d), cos(b));
    float3 slope = w * rate * float3(cos(b), 0.73f*cos(d), -sin(b));
    float fade = rate*rate*(3.0f - 2.0f*rate);
    float fadeRate = 6.0f*rate*(1.0f-rate) / c.ramp_s;
    p += c.sway_m * fade * wave;
    v += c.sway_m * (fadeRate * wave + fade * slope);
    float bank = c.flutter_rad * fade * sin(phi + tau * c.flutter_hz * u);
    return orient(p, v, yaw, bank, c.pitch_follow);
}
} // namespace meadow_motion
