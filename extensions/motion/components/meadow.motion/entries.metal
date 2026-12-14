// Loader entries for meadow.motion. The composer's MeadowFlightControls (component.json) starts with
// the meadow_motion::Controls fields in the same order and types, then subject, slot and the two
// fixed wind samples that the standalone evaluate() takes.
inline meadow_motion::Controls meadow_flight_controls(constant MeadowFlightControls& c) {
    return meadow_motion::Controls{c.origin_m, c.seed, c.release_s, c.ramp_s, c.transition_s, c.wind_gain, c.heading_rad, c.speed_mps, c.sink_mps, c.radius_m, c.spin_hz, c.sway_m, c.sway_hz, c.flutter_rad, c.flutter_hz, c.pitch_follow, c.gather_s, c.join_s, c.spread_m, c.spacing_m};
}

inline Pose meadow_flight_pose(meadow_motion::Sample s) {
    Pose p;
    p.pos = s.position;
    p.right = s.right;
    p.up = s.up;
    p.fwd = s.forward;
    return p;
}

// Starter motion entry: the two fixed wind samples from the controls.
Pose meadow_flight_motion(constant MeadowFlightControls& c, float t) {
    return meadow_flight_pose(meadow_motion::evaluate(meadow_flight_controls(c), uint(c.subject), c.slot, t,
                                                      c.wind_start_mps, c.wind_end_mps));
}

// Bound to a composed wind.field instance: samples it at origin_m at release and after the transition.
Pose meadow_flight_in_wind(constant MeadowFlightControls& c, float t, constant WindFieldControls& w) {
    return meadow_flight_pose(meadow_motion::in_wind(meadow_flight_controls(c), uint(c.subject), c.slot, t,
                                                     wind_field_view(w)));
}
