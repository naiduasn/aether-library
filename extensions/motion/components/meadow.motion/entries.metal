// Loader entries for meadow.motion. The composer's MeadowFlightControls (component.json) starts with
// the meadow_motion::Controls fields in the same order and types, then subject, slot and the two
// fixed wind samples that the standalone evaluate() takes.
static_assert(__builtin_offsetof(MeadowFlightControls, spacing_m) == __builtin_offsetof(meadow_motion::Controls, spacing_m),
              "meadow.motion: loader controls must start with meadow_motion::Controls");
static_assert(sizeof(MeadowFlightControls) >= sizeof(meadow_motion::Controls), "meadow.motion: controls prefix");

inline meadow_motion::Controls meadow_flight_controls(constant MeadowFlightControls& c) {
    return *reinterpret_cast<constant meadow_motion::Controls*>(&c);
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
