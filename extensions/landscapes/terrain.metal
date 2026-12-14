// Aether World, examples/world/river.metal:1-33 @ 51162642fb0d347fa88fe9c2f3f57a9d2db9fc66.
// Local XZ metres. Negative bank distance is submerged. See README for changes.
struct LandscapeField {
    LandscapeControls c;

    float bank(float2 p) const {
        float phase = float(c.seed % 997) * 0.0063f;
        float bend = c.bend_m * sin(p.y * 0.035f + phase);
        return abs(p.x - bend) - c.channel_m;
    }

    float operator()(float2 p, float footprint) const {
        float b = bank(p);
        if (b < 0.0f)
            return c.water_m - c.depth_m * smoothstep(0.0f, c.channel_m, -b);
        float2 q = p + float2(c.seed % 137, c.seed % 389);
        float rise = smoothstep(c.meadow_m, c.meadow_m + c.run_m, b);
        float hills = fb(q * 0.0028f, 4);
        float rough = mix(noise(q * 0.18f), 0.5f, smoothstep(0.4f, 2.0f, footprint));
        float shelf = smoothstep(0.0f, 4.0f, b) * (0.6f + 0.4f * rough);
        return c.water_m + shelf + c.relief_m * rise * (0.35f + 0.65f * hills);
    }

    float stepSize(float gap, float3, float distance_m) const {
        return max(0.01f + 0.001f * distance_m, 0.25f * gap);
    }
};

float3 landscape_normal(constant LandscapeControls& c, float2 xz, float footprint_m) {
    return heightNormal(LandscapeField{c}, xz, max(0.001f, footprint_m));
}

float landscape_trace(constant LandscapeControls& c, float3 origin, float3 direction,
                      float limit_m, float cone, int steps) {
    return traceHeight(LandscapeField{c}, origin, direction, limit_m, cone, steps);
}
