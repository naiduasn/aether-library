// Low gliding flight. The weave, bob, climb and sag generalise track() and rollAt() in Windward's
// world.metal. A follower blends from an approach offset to a formation offset after enter_s.
float3 flight_turn(constant FlightControls& c, float3 v) {
    return float3(v.x * cos(c.heading_rad) + v.z * sin(c.heading_rad), v.y,
                  v.z * cos(c.heading_rad) - v.x * sin(c.heading_rad));
}
float3 flight_position(constant FlightControls& c, float t) {
    float x = c.weave_m * sin(TAU * c.weave_hz * t + c.phase_rad);
    float along = c.speed_mps * t - c.lose_m * ss(c.climb_start_s, c.sag_end_s, t);
    float y = c.height_m + c.bob_m * sin(TAU * c.bob_hz * t + c.phase_rad) +
              c.climb_m * ss(c.climb_start_s, c.climb_end_s, t) - c.sag_m * ss(c.sag_start_s, c.sag_end_s, t);
    float join = ss(c.enter_s, c.enter_s + c.approach_s, t);
    return c.start + flight_turn(c, float3(x, y, along) + mix(c.approach_offset, c.join_offset, join));
}
Pose flight_motion(constant FlightControls& c, float t) {
    float3 p = flight_position(c, t);
    float3 fwd = flight_position(c, t + .02) - flight_position(c, t - .02);
    // Nose drops while the glider sags. Roll leans into the weave, as rollAt() does.
    fwd.y -= c.nose_drop * length(fwd.xz) * ss(c.sag_start_s, c.sag_end_s, t) *
             (1. - ss(c.sag_end_s, c.sag_end_s + 1.5, t));
    float roll = c.sway_rad * (sin(1.84 * t) + .31 * sin(3.1 * t)) +
                 c.bank_rad * sin(TAU * c.weave_hz * t + c.phase_rad);
    return scene_pose(p, fwd, roll);
}
