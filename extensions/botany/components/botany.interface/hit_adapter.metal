// Optional hit/0.1 adapter. Requires scene.interface and hit.interface.
// Reference path for individual subjects. An instancer can call triangle()
// directly on its candidate faces after spatial culling.
namespace botany {
inline float bound(Plant c) { return c.length_m + 2*c.width_m; }

// Project along the dominant ray axis. Both neighbours evaluate a shared
// edge in the same order, including when multiply-adds are contracted.
inline float edge_area(float2 a, float2 b) {
    if (a.x > b.x || (a.x == b.x && a.y > b.y))
        return -(b.x*a.y - b.y*a.x);
    return a.x*b.y - a.y*b.x;
}

inline SurfaceHit triangle(Vertex a, Vertex b, Vertex c, float3 o, float3 d, SurfaceHit best) {
    float3 e = b.p-a.p, f = c.p-a.p;
    float3 n = cross(e,f);
    float det = -dot(n,d);
    if (abs(det) <= 1.e-6f*length(n)) return best;
    int z = abs(d.x)>abs(d.y) ? 0 : 1;
    if (abs(d.z)>abs(d[z])) z = 2;
    int x = (z+1)%3, y = (z+2)%3;
    float2 shear = float2(d[x],d[y])/d[z];
    float3 A = a.p-o, B = b.p-o, C = c.p-o;
    float2 pa = float2(A[x],A[y])-shear*A[z];
    float2 pb = float2(B[x],B[y])-shear*B[z];
    float2 pc = float2(C[x],C[y])-shear*C[z];
    float wa = edge_area(pb,pc), wb = edge_area(pc,pa), wc = edge_area(pa,pb);
    if ((wa<0 || wb<0 || wc<0) && (wa>0 || wb>0 || wc>0)) return best;
    float area = wa+wb+wc;
    if (area == 0) return best;
    float u = wb/area, v = wc/area;
    float t = (wa*A[z]+wb*B[z]+wc*C[z])/(area*d[z]);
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
