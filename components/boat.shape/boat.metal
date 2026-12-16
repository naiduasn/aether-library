// Native folded paper boat: two hull flaps on a keel crease, closed ends and a two-layer sail.
// Faces per side: 0-1 hull flap, 2 bow end, 3 stern end, 4 sail layer.
// The origin sits on the design waterline. Shared vertices keep the sheet watertight.
PaperSample boat_shape(constant BoatControls& c, float3 o, float3 d, float time) {
    PaperSample s = scene_paper_miss();
    float L = .5 * c.length_m, w = .5 * c.beam_m;
    float y0 = -c.draft_m, y1 = c.freeboard_m, top = y1 + c.sail_height_m;
    float reach = sqrt(L * L + top * top) + .05;
    float nearT = max(0., -dot(o, d));
    float3 delta = o + nearT * d;
    if (dot(delta, delta) > reach * reach)
        return s;
    float best = 1.e6;
    float3 n = float3(0, 1, 0), bary, ha = 0., hb = 0., hc = 0.;
    int part = -1;
    float side = 0.;
    float kL = c.keel_ratio * L;
    float3 k0 = float3(0, y0, -kL), k1 = float3(0, y0, kL);
    float3 bow = float3(0, y1, L), stern = float3(0, y1, -L);
    float3 peak = float3(0, top, 0);
    for (int i = 0; i < 2; i++) {
        float sd = i == 0 ? 1. : -1.;
        float3 r0 = float3(sd * w, y1, -.8 * L), r1 = float3(sd * w, y1, .8 * L);
        float3 s0 = float3(sd * c.sail_gap_m, y1, -.55 * L), s1 = float3(sd * c.sail_gap_m, y1, .55 * L);
        float3 v[5][3] = {{k0, k1, r1}, {k0, r1, r0}, {k1, bow, r1}, {k0, r0, stern}, {s0, s1, peak}};
        for (int f = 0; f < 5; f++)
            if (scene_fold_tri(o, d, v[f][0], v[f][1], v[f][2], best, n, bary)) {
                part = f;
                side = sd;
                ha = v[f][0];
                hb = v[f][1];
                hc = v[f][2];
            }
    }
    if (part < 0)
        return s;
    float3 pos = o + best * d;
    // Distance to the nearest edge of the hit triangle: barycentric weight times its altitude.
    float area2 = length(cross(hb - ha, hc - ha));
    float3 alt = area2 / max(float3(length(hc - hb), length(hc - ha), length(hb - ha)), float3(1.e-5));
    float3 edge = bary * alt;
    s.t = best;
    s.n = n;
    s.aa = clamp(.00052 * best, .0005, .032);
    s.uv = float2(abs(pos.x) + .37 * pos.y, pos.z + .14 * pos.y);
    s.aft = sat(.5 - .5 * pos.z / L);
    s.span = sat(abs(pos.x) / max(w, .001));
    s.fold = min(edge.x, min(edge.y, edge.z));
    // Part ids: 1 + piece on the left, 17 + piece on the right; pieces are hull, bow, stern, sail.
    s.part = (side > 0. ? 17. : 1.) + (part < 2 ? 0 : part - 1);
    bool hull = part < 4;
    // From inside the hull the facing normal points back toward the centre line.
    bool inside = hull && dot(n, pos - float3(0, y1 + .6 * (y1 - y0), 0)) < 0.;
    if (inside) {
        s.cavity = 1.;
        s.open = sat((pos.y - y0) / max(.001, y1 - y0));
        s.fold = 1.e3;
        return s;
    }
    s.underside = hull ? 0. : (dot(n, float3(sign(pos.x), 0, 0)) < 0. ? 1. : 0.);
    s.tone = hull ? (part < 2 ? .92 : 1.04) : 1.12;
    if (hull) {
        float rimDist = y1 - pos.y;
        float seam = scene_line(rimDist, .0045, s.aa);
        float stripe = scene_line(rimDist - c.stripe_m, .009, s.aa);
        s.seam = c.markings * seam;
        s.foil = c.markings * stripe;
        if (c.markings > .5)
            s.part = seam > .5 ? 33. : stripe > .5 ? 34. : s.part;
    }
    return s;
}
