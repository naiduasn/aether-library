// Integrate only the visible segment. Relative optical thickness keeps
// comparable coverage when the artist changes the layer thickness.
float3 weather_apply(constant WeatherControls& c, float3 col, float3 o, float3 d,
                     float depth, float t, SceneLight L) {
    float2 span = weather_interval(c, o, d, min(depth, 30000.0f));
    if (span.y <= span.x || c.coverage == 0) return col;
    float step = (span.y - span.x) / 12.0f;
    float mass = 0;
    for (int i = 0; i < 12; ++i) {
        float dist = span.x + (i + 0.5f) * step;
        mass += weather_cloud(c, o + d * dist, t, c.wind_mps.xz, dist * 0.002f);
    }
    float tau = mass * step / c.thickness_m;
    float forward = pow(max(0.0f, dot(L.sun, d)), 8.0f);
    float3 tint = L.horizon * 0.65f + L.sunColor * L.day *
                  (0.23f + forward * 0.4f) / (1.0f + 0.3f * tau);
    return mix(col, tint, 1.0f - exp(-tau));
}
