// Distance haze from Windward's sea() plus a low layer that thins with height above the water.
// The drifting breakup reuses the fbm idea of mistDensity() in vapor.metal, evaluated once per ray.
float3 mist_apply(constant MistControls& c, float3 col, float3 o, float3 d, float depth, float t,
                  SceneLight L) {
    float u = min(depth, c.max_distance_m);
    float far = 1. - exp(-c.distance_density * u);
    float base = c.layer_density * exp(-(o.y - c.level_m) / c.layer_height_m);
    float k = -d.y / c.layer_height_m;
    float layer = abs(k * u) > 1.e-4 ? base * (exp(k * u) - 1.) / k : base * u;
    float3 m = o + d * min(u, c.breakup_distance_m) * .5;
    float drift = fb(m.xz * c.breakup_scale + c.drift_mps.xz * c.breakup_scale * t, 4);
    layer *= mix(1., 2. * drift, c.breakup);
    float amount = 1. - (1. - far) * exp(-max(0., layer));
    float3 tint = mix(c.color_night, c.color_day, L.day) +
                  c.sun_glow * L.day * L.sunColor * pow(sat(dot(d, L.sun)), 8.);
    return mix(col, tint, sat(amount));
}
