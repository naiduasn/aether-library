// Native diffuse shading for any SurfaceHit: wrapped sun, sky ambient from the world normal, a soft
// rim and darkened part boundaries. World frame, linear colour, no state.
float3 matte_shade(constant MatteControls& c, SurfaceHit h, float3 d, SceneLight L, float t) {
    float3 sun = normalize(L.sun);
    float lit = sat((dot(h.n, sun) + c.wrap) / (1. + c.wrap));
    float3 sky = mix(L.horizon, L.zenith, sat(.5 + .5 * h.n.y));
    float rim = pow(sat(1. - abs(dot(h.n, d))), 3.);
    float3 col = c.albedo * (sky * c.sky_gain + L.sunColor * L.day * lit * c.sun_gain);
    col += c.rim * rim * mix(L.horizon, L.sunColor, L.day);
    col *= 1. - c.edge_dark * (1. - smoothstep(0., max(c.edge_width_m, 1.e-5), h.edge));
    return col * mix(c.inside, 1., h.facing);
}
