// A subject at rest: fixed position and heading. The usual base pose before a Director track.
Pose rest_motion(constant RestControls& c, float t) {
    return scene_pose(c.position_m, float3(sin(c.heading_rad), 0, cos(c.heading_rad)), c.roll_rad);
}
