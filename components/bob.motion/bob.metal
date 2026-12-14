// Native floating motion: heave, pitch and roll follow the attached surface, including any
// disturbance such as rain rings, sampled around the anchor.
Pose bob_motion(constant BobControls& c, float t) {
    float3 a = c.anchor + c.drift_mps * t;
    float e = c.probe_m;
    float h = surface_height(a.xz, t);
    float hx = surface_height(a.xz + float2(e, 0), t) - surface_height(a.xz - float2(e, 0), t);
    float hz = surface_height(a.xz + float2(0, e), t) - surface_height(a.xz - float2(0, e), t);
    float3 up = normalize(float3(-hx * c.tilt / (2. * e), 1., -hz * c.tilt / (2. * e)));
    float yaw = c.heading_rad + c.yaw_wander_rad * sin(TAU * c.yaw_hz * t);
    Pose p;
    p.pos = float3(a.x, a.y + c.heave * h, a.z);
    p.up = up;
    p.right = normalize(cross(up, float3(sin(yaw), 0, cos(yaw))));
    p.fwd = cross(p.right, up);
    return p;
}
