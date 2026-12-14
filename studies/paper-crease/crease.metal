// L0.2 study candidate: a rounded paper crease with sheet thickness. Not part of the starter package.
//
// Adapted from gokayfem/glsl-studies @ 1dd7db63d48a661fd8d94471dfb5574ec6803c52,
// print/lib/01_folded_paper_crease_with_sheet_thickness.glsl. MIT License, Copyright (c) 2026 Gökay Aydoğan.
// Upstream's integer hash is replaced (unattributed constants) by David Hoskins, "Hash without Sine".
// MIT License, Copyright (c) 2014 David Hoskins. Noise therefore differs from upstream.
// Full notices: studies/LICENSES/. Provenance and exclusions: studies/PROVENANCE.md.
//
// Contract (see studies/README.md):
//   Geometry: a bent strip of the sheet is an extruded annular sector in the host's fold frame
//   (x, y cross-section, z along the crease line). Ray o, d in that frame, metres.
//   Material: masks and scalars only. The host owns paper colours, lighting, shadows, camera and grade.
//   No clock: the host animates turn and passes it in.
#ifdef __METAL_VERSION__
#include <metal_stdlib>
using namespace metal;
#endif

constant float PC_INF = 1e30f;
constant float PC_UNIT = 10.f;  // upstream units per metre: its 1.84-unit sheet becomes 18.4 cm

// A crease keeps its paper length: turning further tightens the radius.
inline float pcHingeRadius(float arcLength, float turn) { return arcLength / max(turn, 1e-4f); }

struct PcHit {
    float t;      // ray distance; PC_INF if missed
    float s;      // distance along the neutral axis, metres, from sStart
    float depth;  // signed offset through the thickness: +h outer (tension) face, -h inner face
    float3 n;     // outward surface normal in the fold frame
    bool cut;     // true on the exposed end of the sheet (|z| = halfWidth)
};

inline PcHit pcMiss() {
    PcHit h;
    h.t = PC_INF; h.s = 0.f; h.depth = 0.f; h.n = float3(0.f, 1.f, 0.f); h.cut = false;
    return h;
}

// Sector starts at origin heading along axis and curves towards -perp (perp = (-axis.y, axis.x),
// so to the right of axis) through span radians at neutral radius R, as upstream.
// halfThick is half the sheet thickness, halfWidth half the extent along z.
// Split bends greater than pi radians into multiple sectors.
// Returns the nearer of best and this sector.
inline PcHit pcSector(float3 o, float3 d, float2 origin, float2 axis, float R, float span,
                      float sStart, float halfThick, float halfWidth, PcHit best) {
    float2 v = float2(-axis.y, axis.x);
    float2 rel = float2(o.x, o.y) - origin;
    float2 p = float2(dot(rel, axis), dot(rel, v) + R);  // relative to the bend centre
    float2 r = float2(dot(float2(d.x, d.y), axis), dot(float2(d.x, d.y), v));
    // Exposed cut at the end facing the ray.
    if (abs(d.z) > 0.f) {
        float zFace = d.z < 0.f ? halfWidth : -halfWidth;
        float zt = (zFace - o.z) / d.z;
        float2 q = p + zt * r;
        float a = atan2(q.x, q.y);
        float depth = length(q) - R;
        if (zt > 0.f && zt < best.t && abs(depth) <= halfThick && a >= 0.f && a <= span) {
            best.t = zt; best.s = sStart + R * a; best.depth = depth;
            best.n = float3(0.f, 0.f, sign(zFace)); best.cut = true;
        }
    }
    float b = dot(p, r), k = dot(r, r);
    for (int i = 0; i < 2; i++) {
        float side = i == 0 ? 1.f : -1.f;
        float rad = R + halfThick * side;
        float det = b * b - k * (dot(p, p) - rad * rad);
        if (det < 0.f || k <= 0.f)
            continue;
        for (int j = 0; j < 2; j++) {
            float t = (-b + (j == 0 ? -1.f : 1.f) * sqrt(det)) / k;
            if (t <= 0.f || t >= best.t || abs(o.z + t * d.z) > halfWidth)
                continue;
            float2 q = p + t * r;
            float a = atan2(q.x, q.y);
            if (a < 0.f || a > span)
                continue;
            float2 radial = (axis * q.x + v * q.y) * (side / rad);
            best.t = t; best.s = sStart + R * a; best.depth = halfThick * side;
            best.n = float3(radial.x, radial.y, 0.f); best.cut = false;
            break;  // nearer root first
        }
    }
    return best;
}

// Hoskins hash12: float2 -> [0, 1).
inline float pcHash(float2 p) {
    float3 q = fract(float3(p.x, p.y, p.x) * .1031f);
    q += dot(q, float3(q.y, q.z, q.x) + 33.33f);
    return fract((q.x + q.y) * q.z);
}

// Value noise, band-limited: fades to its mean (.5) once a cell is smaller than ~2 pixels.
inline float pcNoise(float2 p, float pixel) {
    float2 c = floor(p), f = fract(p);
    f = f * f * (3.f - 2.f * f);
    float n = mix(mix(pcHash(c), pcHash(c + float2(1.f, 0.f)), f.x),
                  mix(pcHash(c + float2(0.f, 1.f)), pcHash(c + float2(1.f, 1.f)), f.x), f.y);
    return mix(n, .5f, saturate(2.f * pixel - .5f));
}

inline float2 pcRot(float2 p, float a) {
    float c = cos(a), s = sin(a);
    return float2(c * p.x - s * p.y, s * p.x + c * p.y);
}

struct PcSurface {
    float coat;    // 1 = intact coating, 0 = crazed through to the core fibres
    float albedo;  // multiplier for the host's paper colour (~1)
    float2 bump;   // normal tilt along (s, z); host adds bump.x * tangent + bump.y * crease axis
    float ply;     // 0..1 dark line through the middle of an exposed cut
};

// uv = (s, z) from PcHit, metres. creaseS and creaseWidth place the stressed band on the
// outer face. footprint = metres per pixel at the hit.
inline PcSurface pcCrease(float2 uv, float depth, bool cut, float creaseS, float creaseWidth,
                          float halfThick, float footprint) {
    float2 m = (cut ? float2(uv.x, depth) : uv) * PC_UNIT;
    float px = footprint * PC_UNIT;
    float2 a = pcRot(m, .38f), b = pcRot(m, -.85f);
    float fibre = .42f * pcNoise(a * float2(92.f, 490.f), px * 490.f) +
                  .32f * pcNoise(b * float2(130.f, 520.f), px * 520.f) +
                  .26f * pcNoise(m * 420.f, px * 420.f) - .5f;
    float tooth = pcNoise(m * float2(349.f, 432.f), px * 432.f) - .5f;
    float lint = smoothstep(.68f, .90f, pcNoise(pcRot(m, .29f) * float2(71.f, 720.f) + tooth * .28f, px * 720.f));
    float f = fibre + .39f * tooth + .42f * lint;
    float2 mc = m * 12.f;
    float stain = .52f * pcNoise(mc, px * 12.f) + .27f * pcNoise(mc * 2.13f + 5.f, px * 25.6f) +
                  .14f * pcNoise(mc * 4.37f - 9.f, px * 52.4f) + .07f * pcNoise(mc * 9.17f, px * 110.f) - .5f;
    float e = (uv.x - creaseS) / creaseWidth;
    float stress = exp(-e * e);
    float2 fissure = m + float2(.006f * pcNoise(m * 34.f, px * 34.f) + .0016f * pcNoise(m * 132.f, px * 132.f), 0.f);
    // Cracks run along the crease line: fine across s, long along z.
    float craze = .55f * pcNoise(fissure * float2(415.f, 23.f), px * 415.f) +
                  .29f * pcNoise(m * 345.f, px * 345.f) + .16f * pcNoise(m * 17.f, px * 17.f);
    bool coated = depth > 0.f && !cut;  // the outer face is in tension
    PcSurface o;
    o.coat = coated ? 1.f - stress * smoothstep(.60f, .81f, craze) : 1.f;
    o.albedo = 1.f + (coated ? .28f : .12f) * stain + (coated ? .46f : .21f) * f;
    float tilt = .28f + .18f * stress;
    o.bump = tilt * float2(f, pcNoise(m * 290.f, px * 290.f) - .5f);
    float w = .35f * halfThick;
    float c = (depth + tooth * w) / w;
    o.ply = cut ? exp(-c * c) : 0.f;
    return o;
}
