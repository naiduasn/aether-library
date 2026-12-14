// Keep the authored sunlight ramp. Independently animate incident sky colour
// before evaluating the lake, geometry materials and mist at the same shutter.
SceneLight skyfill_light(constant SkyfillControls& c, SceneLight L, float t) {
    float u = sat((t - c.ramp_start_s) / max(1.e-6f, c.ramp_end_s - c.ramp_start_s));
    float3 tint = mix(c.sky_from, c.sky_to, u*u*(3.f - 2.f*u));
    L.zenith *= tint;
    L.horizon *= tint;
    return L;
}

// The paper interface already bakes in its own warm/cool palette. Modulate
// that response instead of adding a second ambient or directional light.
float3 skyfill_paper(constant SkyfillControls& c, SceneLight L, float3 n, float3 base) {
    float3 sky = mix(L.horizon, L.zenith, sat(.5f + .5f*n.y));
    return base * mix(float3(1.f), clamp(sky, 0.f, 2.f), c.environment);
}

float skyfill_radius(float3 axes) {
    return max(axes.x, max(axes.y, axes.z));
}
