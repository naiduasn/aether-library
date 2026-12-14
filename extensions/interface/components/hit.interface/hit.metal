// Hit contract hit/0.1 for non-paper geometry and interchangeable shading. Requires scene.interface.
// Metres, seconds, +y up, linear colour. Geometry answers in its subject frame (Pose right, up, fwd,
// origin at Pose pos). The composer moves the hit to the world frame before shading, so shading sees
// the world sun, sky and ray. Frame-free attributes (t, uv, part, facing, thickness, edge) are unchanged.
struct SurfaceHit {
    float t;          // metres along the unit ray; 1e6 on a miss. Depth compares directly with t.
    float3 p;         // hit position, metres
    float3 n;         // unit shading normal, facing the ray
    float3 tangent;   // unit tangent along increasing uv.x, perpendicular to n
    float2 uv;        // surface coordinate in metres of arc unless the geometry says otherwise
    float part;       // stable integer part id; 0 for a single part
    float facing;     // 1 where the ray meets the outside, 0 on the inside or reverse
    float thickness;  // metres the ray travels inside the material after the hit; 0 for an open sheet
    float edge;       // metres to the nearest part boundary or crease; 1e3 when there is none
};

SurfaceHit hit_miss() {
    SurfaceHit h;
    h.t = 1.e6;
    h.p = 0.;
    h.n = float3(0, 1, 0);
    h.tangent = float3(1, 0, 0);
    h.uv = 0.;
    h.part = 0.;
    h.facing = 1.;
    h.thickness = 0.;
    h.edge = 1.e3;
    return h;
}
// Subject frame to world frame. scene_local's inverse: the Pose basis is orthonormal.
float3 hit_world_dir(float3 v, Pose p) { return v.x * p.right + v.y * p.up + v.z * p.fwd; }
SurfaceHit hit_to_world(SurfaceHit h, Pose p) {
    h.p = p.pos + hit_world_dir(h.p, p);
    h.n = hit_world_dir(h.n, p);
    h.tangent = hit_world_dir(h.tangent, p);
    return h;
}
