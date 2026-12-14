// Native analytic ellipsoid with optional ribs. The long axis runs along the subject's forward (+z),
// so a motion's heading points it. Ribs split it into `ribs` stable parts around that axis.
// Pure in t: the swell is a function of absolute film seconds, so seeking returns the same frame.
float3 ellipsoid_radii(constant EllipsoidControls& c, float t) {
    return c.radii_m * (1. + c.swell * sin(TAU * c.swell_hz * t + c.swell_phase_rad));
}
// Bounding sphere radius in metres for culling and shadow casters, covering the largest swell.
float ellipsoid_bound(constant EllipsoidControls& c) {
    return length(c.offset_m) + max(c.radii_m.x, max(c.radii_m.y, c.radii_m.z)) * (1. + abs(c.swell));
}
SurfaceHit ellipsoid_hit(constant EllipsoidControls& c, float3 o, float3 d, float t) {
    SurfaceHit h = hit_miss();
    float3 r = ellipsoid_radii(c, t);
    float3 q = (o - c.offset_m) / r, k = d / r;
    float a = dot(k, k), b = dot(q, k), e = dot(q, q) - 1.;
    float disc = b * b - a * e;
    if (disc < 0.)
        return h;
    float root = sqrt(disc);
    float t0 = (-b - root) / a, t1 = (-b + root) / a;
    if (t1 <= .0001)
        return h;
    bool outside = t0 > .0001;
    float s = outside ? t0 : t1;
    float3 u = q + s * k;  // on the unit sphere
    float3 n = normalize(u / r);
    if (dot(n, d) > 0.)
        n = -n;
    float lon = atan2(u.x, u.y), lat = asin(clamp(u.z, -1., 1.));
    float ring = .5 * (r.x + r.y);
    float3 tg = float3(r.x * cos(lon), -r.y * sin(lon), 0.);
    tg -= n * dot(tg, n);
    h.t = s;
    h.p = o + s * d;
    h.n = n;
    h.tangent = dot(tg, tg) > 1.e-12 ? normalize(tg) : normalize(cross(n, float3(0, 0, 1)) + float3(1.e-6, 0, 0));
    h.uv = float2(lon * ring, lat * r.z);
    h.facing = outside ? 1. : 0.;
    h.thickness = outside ? t1 - t0 : 0.;
    int ribs = max(c.ribs, 1);
    float f = (lon / TAU + .5) * float(ribs);
    h.part = float(min(int(floor(f)), ribs - 1));
    float gap = min(fract(f), 1. - fract(f));
    h.edge = ribs > 1 ? gap / float(ribs) * TAU * ring * cos(lat) : 1.e3;
    return h;
}
