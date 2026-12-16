// The Windward glider: one folded sheet whose creases share vertices, so it stays watertight
// as the outer folds give a little in the wind. Geometry and markings from paper() in
// Windward's paper.metal. Appearance lives in paper.material.
float glider_star(float2 p, float aa) {
    // Eight point mariner's compass, with unequal arms and a punched centre.
    float r = length(p);
    float2 a = abs(p);
    float2 b = abs(float2(p.x + p.y, p.x - p.y) * .70710678);
    float card = min(a.x + .151 * a.y - .027, a.y + .21 * a.x - .027);
    float diag = min(b.x, b.y) + .245 * max(b.x, b.y) - .0215;
    float stamp = (1. - smoothstep(-aa, aa, min(card, diag))) * smoothstep(.012 - aa, .012 + aa, r);
    float ring = scene_line(r - .104, .003, aa) * smoothstep(.009, .015, min(a.x, a.y));
    return max(stamp, max(ring, scene_line(r, .006, aa)));
}
PaperSample glider_shape(constant GliderControls& c, float3 o, float3 d, float time) {
    PaperSample s = scene_paper_miss();
    float nearT = max(0., -dot(o, d));
    float3 delta = o + nearT * d;
    if (dot(delta, delta) > 3.16)
        return s;
    time += c.flutter_phase_s;
    float best = 1.e6;
    float3 n = float3(0, 1, 0), bary;
    int panel = -1;
    float side = 0.;
    float3 nose = float3(0, .024, 1.40);
    float3 keel = float3(0, -.426, -.972);
    float sail = c.flutter * (.023 * sin(5.1 * time) + .012 * sin(9.43 * time + .61) +
                              .008 * sin(14.77 * time));
    for (int i = 0; i < 2; i++) {
        float sd = i == 0 ? 1. : -1.;
        float bend = sail + sd * c.flutter * .013 * sin(6.81 * time + 1.21);
        float3 root = float3(.133 * sd, .012, -.776);
        float3 inner = float3(.049 * sd, -.321, -.903);
        float3 lip = float3(.190 * sd, .003, -.789);
        float3 back = float3(.833 * sd, .091 + bend * .46, -.946);
        float3 crease = float3(1.167 * sd, .164 + bend, -1.027);
        float3 tip = float3(1.300 * sd, .264 + bend * 1.3 + c.flutter * .008 * sin(time * 13. + sd), -1.059);
        // The return fold under the leading edge is visible from behind.
        float3 under = float3(.752 * sd, .048 + bend * .41, -.91);
        float3 v[7][3] = {{nose, keel, inner}, {nose, inner, root}, {nose, root, lip},
                          {nose, lip, back},   {nose, back, crease}, {nose, crease, tip},
                          {nose, under, crease}};
        for (int f = 0; f < 7; f++)
            if (scene_fold_tri(o, d, v[f][0], v[f][1], v[f][2], best, n, bary)) {
                panel = f;
                side = sd;
            }
    }
    if (panel < 0)
        return s;
    float3 pos = o + best * d;
    float2 p = float2(abs(pos.x), pos.z);
    s.t = best;
    s.n = n;
    s.aft = clamp((1.4 - p.y) / 2.46, 0., 1.);
    s.span = p.x / max(.001, s.aft);
    s.aa = clamp(.00052 * best, .0005, .032);
    s.uv = p + float2(.37 * pos.y, .14 * pos.y);
    s.underside = (n.y < 0. || panel == 6) ? 1. : 0.;
    s.part = (side > 0. ? 17. : 1.) + panel;
    if (panel < 2) {
        // The deep V under the wings.
        s.cavity = 1.;
        s.open = sat((pos.y + .42) / .43);
        s.tone = panel == 0 ? .56 : 1.;
        return s;
    }
    float shadow = exp(-max(0., p.x - .0611 * (1.4 - p.y)) * 19.);
    s.tone = (1. - .48 * shadow) * (panel == 2 ? 1.38 : panel == 4 ? .86 : panel == 5 ? 1.1 : 1.);
    s.fold = abs(p.x - .48084 * (1.4 - p.y));
    if (panel <= 5) {
        float tail = (p.y + .744 + .242 * p.x) * .971;
        float edge = ((1.4 - p.y) * .52867 - p.x) * .884;
        float rim = max(scene_line(edge - .039, .009, s.aa), scene_line(edge - .064, .0023, s.aa));
        float foil = max(rim, scene_line(tail - .028, .004, s.aa) * smoothstep(.055, .074, edge));
        float star = side > 0. ? glider_star(p - float2(.572, -.451), s.aa) : 0.;
        foil = max(foil, star);
        s.foil = c.markings * foil;
        float seam = max(scene_line(tail, .0031, s.aa), scene_line(edge, .0045, s.aa));
        s.seam = c.markings * seam;
        // Markings printed over a panel are their own parts.
        if (c.markings > .5)
            s.part = star > .5 ? 33. : rim > .5 ? 34. : seam > .5 ? 35. : s.part;
    }
    return s;
}
