// Aether Atmosphere, examples/atmosphere/flight.metal:5-56 @ 51162642fb0d347fa88fe9c2f3f57a9d2db9fc66.
// Finite local slab, clipped to the caller's first opaque hit. Empty = (0,0).
float2 landscape_interval(constant LandscapeControls& c, float3 origin, float3 ray, float limit_m) {
    float bottom = c.base_m - origin.y;
    float top = c.base_m + c.thickness_m - origin.y;
    if (limit_m <= 0.0f) return float2(0, 0);
    if (ray.y == 0.0f)
        return bottom < 0.0f && top > 0.0f ? float2(0, limit_m) : float2(0, 0);
    float a = bottom / ray.y, b = top / ray.y;
    float start = max(0.0f, min(a, b)), stop = min(limit_m, max(a, b));
    return stop > start ? float2(start, stop) : float2(0, 0);
}

// For time-varying winds the caller supplies integrated XZ travel at shutter time.
float landscape_weather(constant LandscapeControls& c, float3 p, float2 travel_m, float footprint_m) {
    float h = (p.y - c.base_m) / c.thickness_m;
    if (h <= 0.0f || h >= 1.0f || c.coverage == 0.0f) return 0.0f;
    float2 q = (p.xz - travel_m) / c.scale_m +
               float2(c.seed % 293, c.seed % 619);
    float weather = fb(q + h * 0.25f, 4);
    float detail = mix(noise(q * 7.0f + h), 0.5f,
                       smoothstep(0.04f, 0.2f, footprint_m / c.scale_m));
    float shape = 0.8f * weather + 0.2f * detail - 0.16f * h * h;
    return smoothstep(0.9f - c.coverage, 1.1f - c.coverage, shape) *
           smoothstep(0.0f, 0.13f, h) * (1.0f - smoothstep(0.62f, 1.0f, h));
}

// Constant wind convenience for an absolute shutter time.
float landscape_cloud(constant LandscapeControls& c, float3 p, float seconds,
                      float2 velocity_mps, float footprint_m) {
    return landscape_weather(c, p, seconds * velocity_mps, footprint_m);
}

// Optional clear-air segment only. Caller supplies the external light direction.
Air landscape_air(float3 origin, float3 ray, float length_m, float3 sun_axis) {
    return integrateAir(origin + float3(0, planet, 0), ray, length_m, sun_axis);
}
