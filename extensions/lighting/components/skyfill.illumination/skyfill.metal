// Absolute shutter time. Paper and incident sky use the same authored
// multiplier even at night, when the sky itself may be black.
float3 skyfill_tint(constant SkyfillControls& c, float t) {
    float u = sat((t - c.ramp_start_s) / max(1.e-6f, c.ramp_end_s - c.ramp_start_s));
    return mix(c.sky_from, c.sky_to, u*u*(3.f - 2.f*u));
}

SceneLight skyfill_light(constant SkyfillControls& c, SceneLight L, float t) {
    float3 tint = skyfill_tint(c, t);
    L.zenith *= tint;
    L.horizon *= tint;
    return L;
}

// Paper already includes its day/night palette. Blend only the relative
// change into that response. Local emitter irradiance is added separately.
float3 skyfill_paper(constant SkyfillControls& c, float t, float3 base) {
    float3 tint = clamp(skyfill_tint(c, t), 0.f, 2.f);
    return base * mix(float3(1.f), tint, c.environment);
}

float skyfill_radius(float3 axes) {
    return max(axes.x, max(axes.y, axes.z));
}
