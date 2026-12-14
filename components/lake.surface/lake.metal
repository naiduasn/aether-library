// Open water extracted from sea() and wave() in Windward's world.metal.
// Towers, rings, moon and the gate glow stay in Windward. Distance haze moved to mist.atmosphere.
float lake_wave(constant LakeControls& c, float2 p, float t, int n) {
    float2 dir = float2(cos(c.direction_rad), sin(c.direction_rad));
    float k = TAU / c.wavelength_m, a = c.wave_height_m, y = 0.;
    for (int i = 0; i < n; i++) {
        float arg = k * dot(dir, p) + t * (c.phase_rate + c.phase_rate_step * i);
        float s = sin(arg);
        y += a * (s + c.crest * s * s);
        p += dir * (a * cos(arg) * c.drift);
        dir = float2(.32 * dir.x - .947 * dir.y, .947 * dir.x + .32 * dir.y);
        a *= .51;
        k *= 1.86;
    }
    return y;
}
float lake_height(constant LakeControls& c, float2 p, float t) {
    return c.level_m + lake_wave(c, p, t, c.trace_octaves);
}
float lake_detail(constant LakeControls& c, float2 p, float t) {
    return lake_wave(c, p, t, c.shade_octaves) + surface_disturbance(p, t);
}
// casters hold (position, radius) for each subject that darkens the water below it.
float3 lake_shade(constant LakeControls& c, float3 o, float3 d, float t, SceneLight L,
                  thread const float4* casters, int count, thread float& depth) {
    if (d.y > -.0001) {
        depth = 1.e5;
        return scene_sky(L, d);
    }
    float u = (c.level_m - o.y) / d.y;
    for (int i = 0; i < 4; i++)
        u = (lake_height(c, o.xz + u * d.xz, t) - o.y) / d.y;
    u = max(u, 0.);
    depth = u;
    float3 p = o + u * d;
    float e = .008 + min(u * .00063, .25);
    float y = lake_detail(c, p.xz, t);
    // The 1.65 vertical scale softens normals as in the original.
    float3 n = normalize(float3(y - lake_detail(c, p.xz + float2(e, 0), t), e * 1.65,
                                y - lake_detail(c, p.xz + float2(0, e), t)));
    float3 r = reflect(d, n);
    float fres = .044 + .956 * pow(sat(1. + dot(n, d)), 4.);
    float l = L.day;
    float a = length(r - L.sun);
    float3 col = mix(mix(c.deep_night, c.deep_day, l),
                     mix(c.reflect_night, c.reflect_day, l) * (.2 + .8 * exp(-max(0., r.y) * 4.)),
                     fres);
    col += c.glitter * l * (.08 + .92 * fres) * L.sunColor *
           (.17 / (.015 + sq(a) * 7.) + 7. * exp(-sq(a) * 265.));
    float2 pos = p.xz * .93 + float2(0, t * .29);
    float foam = fb(pos * 1.9, 3) + y * .68;
    float points = pow(sat(noise(pos * 9.)), 14.);
    col += c.foam * c.foam_color *
           (.035 * ss(.39, .79, foam) + (.29 + 2. * points) * ss(.69, .96, foam)) * (1. - .88 * l) *
           ss(84., 18., u);
    float shadow = 0.;
    for (int i = 0; i < count; i++)
        shadow = max(shadow, exp(-length((p.xz - casters[i].xz) * float2(.72, .99)) * 1.45 /
                                 max(.05, casters[i].w)));
    return col * (1. - shadow * c.shadow);
}
