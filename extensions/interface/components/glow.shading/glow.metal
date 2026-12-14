// Native self-lit shading for any closed SurfaceHit: a dim shell lit by the sky and sun, plus
// emission that grows with the path length through the body and peaks face-on. Each part gets a
// stable brightness from the seed, and a flicker driven by absolute film seconds, so seek and repeat
// return the same value. Radiance is linear and may exceed 1.
float3 glow_shade(constant GlowControls& c, SurfaceHit h, float3 d, SceneLight L, float t) {
    float3 sun = normalize(L.sun);
    float3 sky = mix(L.horizon, L.zenith, sat(.5 + .5 * h.n.y));
    float3 shell = c.shell * (sky + L.sunColor * L.day * sat(dot(h.n, sun)));
    float body = 1. - exp(-c.density_per_m * h.thickness);
    float face = pow(sat(abs(dot(h.n, d))), c.core_power);
    float seed = float(c.seed);
    float vary = 1. + c.part_variation * (2. * hash(float2(h.part + 1., seed)) - 1.);
    float phase = TAU * hash(float2(seed, 17.31));
    float pulse = 1. - c.flicker * (.5 + .5 * sin(TAU * c.flicker_hz * t + phase));
    return shell + c.emission * c.intensity * body * face * vary * pulse;
}
