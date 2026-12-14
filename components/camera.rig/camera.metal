// A camera placed behind and beside its target. follow = 1 chases the target as in Windward's
// flight.metal. follow = 0 holds the position taken at anchor_time_s and only turns to aim.
CameraRay camera_rig_ray(constant CameraRigControls& c, float2 uv, float t, Pose now, Pose anchor) {
    float3 base = mix(anchor.pos, now.pos, c.follow);
    float3 heading = mix(anchor.fwd, now.fwd, c.follow);
    heading = normalize(float3(heading.x, 0, heading.z) + float3(0, 0, 1.e-5));
    float3 back = -float3(heading.x * cos(c.yaw_rad) - heading.z * sin(c.yaw_rad), 0,
                          heading.z * cos(c.yaw_rad) + heading.x * sin(c.yaw_rad));
    CameraRay r;
    r.o = base + back * c.distance_m;
    r.o.y = c.height_m + c.height_follow * base.y;
    float3 look = normalize(now.pos + c.look_offset - r.o);
    float3 cr = normalize(cross(float3(0, 1, 0), look)), cu = cross(look, cr);
    float roll = c.roll_follow * asin(clamp(now.right.y, -1., 1.)) + c.sway_rad * sin(.67 * t);
    cr = cr * cos(roll) + cu * sin(roll);
    cu = cross(look, cr);
    r.d = normalize(look * c.focal + cr * (uv.x - c.frame_x) + cu * (uv.y - c.frame_y));
    return r;
}
