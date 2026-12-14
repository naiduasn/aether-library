// Optional hit/0.1 adapter. Requires scene.interface and hit.interface.
// Reference path for individual subjects. An instancer can call triangle()
// directly on its candidate faces after spatial culling.
namespace botany {
inline float bound(Plant c) { return c.length_m + 2*c.width_m; }

inline SurfaceHit triangle(Vertex a, Vertex b, Vertex c, float3 o, float3 d, SurfaceHit best) {
    float3 e = b.p-a.p, f = c.p-a.p;
    float3 n = cross(e,f);
    float det = -dot(n,d);
    if (abs(det) <= 1.e-6f*length(n)) return best;
    float3 offset = o-a.p;
    float u = dot(offset,cross(d,f))/det;
    float v = dot(d,cross(offset,e))/det;
    if (u < 0 || v < 0 || u+v > 1) return best;
    float t = dot(f,cross(offset,e))/det;
    if (t <= .0001f || t >= best.t) return best;
    SurfaceHit h = hit_miss();
    h.t = t;
    h.p = o + t*d;
    h.n = normalize(det > 0 ? n : -n);
    h.facing = det > 0 ? 1 : 0;
    // Both triangles have a longitudinal first edge, reversed on odd halves.
    h.tangent = normalize(b.u > a.u ? e : -e);
    h.uv = (1-u-v)*float2(a.u,a.v) + u*float2(b.u,b.v) + v*float2(c.u,c.v);
    h.part = float(a.part);
    return h;
}

inline SurfaceHit hit(Plant c, float3 wind, float3 o, float3 d) {
    SurfaceHit h = hit_miss();
    float3 nearest = o - min(dot(o,d),0.0f)*d;
    if (length(nearest) > bound(c)) return h;
    for (int p=0; p<patches(c); ++p) {
        for (int i=0; i<faces(c,p); ++i) {
            h = triangle(corner(c,wind,p,i,0), corner(c,wind,p,i,1),
                         corner(c,wind,p,i,2),o,d,h);
        }
    }
    return h;
}

// World-space lighting. Wrap diffuse with roughness and transmit through
// membranes toward the unlit side, conserving the direct-light weight.
inline float3 shade(Palette palette, SurfaceHit h, SceneLight light, float footprint) {
    Finish f = appearance(palette,int(h.part),h.uv.x,h.uv.y,footprint);
    float cosine = dot(h.n,light.sun);
    float wrap = .28f*f.roughness;
    float front = max(0.0f,(cosine+wrap)/(1+wrap));
    float direct = mix(front,max(0.0f,-cosine),f.transmission);
    float3 sky = mix(light.horizon,light.zenith,.5f+.5f*h.n.y);
    return f.albedo*(.32f*sky + direct*light.day*light.sunColor);
}
} // namespace botany
