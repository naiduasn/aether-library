// Shared types for aether.starter components. Requires Aether's engine/base.metal.
// Units are metres, seconds and radians. +y is up and the water rests at y = 0 by default.
struct Pose {
    float3 pos, right, up, fwd;
};
struct SceneLight {
    float3 sun;      // unit vector toward the sun
    float day;       // 0 night to 1 full day
    float3 sunColor; // linear radiance scale
    float3 zenith, horizon;
};
// What a folded subject reports to a paper material, in the subject's local frame.
struct PaperSample {
    float t;         // ray distance in local units, 1e6 on a miss
    float3 n;        // local normal facing the ray
    float2 uv;       // position on the sheet, for fibre grain
    float fold;      // distance to the nearest lit crease, large when none
    float cavity;    // 1 inside an enclosed fold, 0 in the open
    float open;      // inside a cavity: 0 deep to 1 at the lip
    float tone;      // exposure from the fold geometry and self shadow
    float underside; // 1 on the reverse of the sheet
    float aft;       // 0 at the leading point to 1 at the trailing edge
    float span;      // 0 on the centre line to 1 at the outer edge
    float foil;      // printed marking mask
    float seam;      // luminous edge mask
    float aa;        // filter width for printed lines
    float part;      // stable part id named in the component's manifest
};
struct CameraRay {
    float3 o, d;
};

PaperSample scene_paper_miss() {
    PaperSample s;
    s.t = 1.e6;
    s.n = float3(0, 1, 0);
    s.uv = 0.;
    s.fold = 1.e3;
    s.cavity = 0.;
    s.open = 1.;
    s.tone = 1.;
    s.underside = 0.;
    s.aft = 0.;
    s.span = 0.;
    s.foil = 0.;
    s.seam = 0.;
    s.aa = .0005;
    s.part = 0.;
    return s;
}
float3 scene_local(float3 v, Pose p) { return float3(dot(v, p.right), dot(v, p.up), dot(v, p.fwd)); }
// Build a frame from a heading, rolled about it, as in Windward's flight.metal.
Pose scene_pose(float3 pos, float3 fwd, float roll) {
    Pose p;
    p.pos = pos;
    p.fwd = normalize(fwd);
    float3 right = normalize(cross(float3(0, 1, 0), p.fwd));
    float3 up = cross(p.fwd, right);
    p.right = right * cos(roll) + up * sin(roll);
    p.up = cross(p.fwd, p.right);
    return p;
}
float3 scene_sky(SceneLight L, float3 d) {
    float a = length(d - L.sun);
    float3 c = mix(L.horizon, L.zenith, sqrt(sat(d.y)));
    return c + L.sunColor * L.day * (.012 / (.012 + a * a * 6.) + 2.5 * exp(-a * a * 900.));
}
// Antialiased stroke, from Windward's pgLine.
float scene_line(float x, float width, float aa) {
    return (1. - smoothstep(width - aa, width + aa, abs(x))) * min(1., width / max(aa, .0001));
}
// Double-sided triangle test shared by every folded subject, from Windward's pgFace.
// Shared vertices keep a folded sheet watertight. n faces the ray. bary is (w, u, v).
bool scene_fold_tri(float3 o, float3 d, float3 a, float3 b, float3 c, thread float& best,
                    thread float3& n, thread float3& bary) {
    float3 e = b - a, f = c - a, q = o - a, s = cross(d, f), r = cross(q, e);
    float det = dot(e, s);
    if (abs(det) < 1.e-8)
        return false;
    float3 uvt = float3(dot(q, s), dot(d, r), dot(f, r)) / det;
    if (min(uvt.x, uvt.y) < -.000003 || uvt.x + uvt.y > 1.000003 || uvt.z >= best ||
        uvt.z <= .0001)
        return false;
    best = uvt.z;
    n = normalize(cross(e, f)) * sign(det);
    bary = float3(1. - uvt.x - uvt.y, uvt.x, uvt.y);
    return true;
}
// Hooks the composed scene defines from the project's attachments.
float surface_disturbance(float2 p, float t);
float surface_height(float2 p, float t);
