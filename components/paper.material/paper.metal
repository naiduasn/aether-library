// Folded paper appearance extracted from paper() in Windward's paper.metal: fibre grain, normal
// warp, moonlit night and warm day response, reverse-side bounce, cavities, creases, foil ink and
// luminous edges. Geometry fills PaperSample, so any folded subject can wear this paper.
// noise(p) - .5 equals the original pgNoise: pgHash has the same constants as base hash().
float3 paper_shade(constant PaperControls& c, PaperSample s, float3 d, float3 sunDir, float daylight,
                   float time) {
    float2 uv = s.uv * c.grain_scale;
    float grain = c.grain * ((noise(uv * 130.) - .5) * .082 + (noise(uv * 46.) - .5) * .048 +
                             (noise(uv * float2(199, 41)) - .5) * .045 + (noise(uv * 8.) - .5) * .05);
    float2 warp = float2(noise(uv * 4.8) - .5, noise(uv * 6.5 + 32.) - .5);
    float3 n = normalize(s.n + float3(warp.x + grain, 0, warp.y + grain) * c.warp);
    float3 sun = normalize(sunDir + float3(.0001, 0, 0));
    float3 moon = normalize(c.moon_dir);
    float rim = pow(max(0., 1. - abs(dot(n, d))), 3.);
    float3 night = c.night_base + c.night_key * sat(dot(n, moon)) + c.night_rim * rim;
    float scatter = pow(sat(dot(d, sun)), 5.);
    float3 day = c.day_base + c.day_key * sat(dot(n, sun)) +
                 c.day_rim * (rim + .47 * scatter + .42 * (1. - s.aft));
    float3 color = mix(night, day, daylight);
    if (s.underside > .5) {
        color *= .33;
        color += c.bounce * (.13 + .45 * daylight) * (.6 + .4 * s.span);
    }
    // Cavities only get sky light near the lip.
    color *= mix(1., .13 + .55 * s.open * s.open, s.cavity);
    color += s.cavity * c.bounce * (.082 + .19 * daylight) * (1. - s.open);
    color *= s.tone;
    color *= 1. - c.crease_shadow * exp(-s.fold * 100.);
    color += c.crease_glow * mix(c.crease_night, c.bounce, daylight) * exp(-s.fold * 315.);
    color *= (1. - .23 * s.aft + .12 * s.span) * (1. + grain);
    if (s.foil > 0.) {
        float3 l = normalize(mix(moon, sun, daylight) - d + float3(0, .00001, 0));
        float glint = pow(sat(dot(l, n)), c.glint_power);
        float shine = pow(sat(1. - abs(.75 * s.uv.x + .36 * s.uv.y + .62 * sin(time * 1.27))), 9.);
        float3 ink = c.ink * (.67 + daylight) + c.foil_glow * (.21 + 3.2 * glint + 2.55 * shine);
        color = mix(color, ink * (1. + grain * 2.), s.foil);
    }
    color += s.seam * mix(c.seam_night, c.seam_day, daylight);
    return color * c.tint * (1. - c.day_exposure * daylight);
}
