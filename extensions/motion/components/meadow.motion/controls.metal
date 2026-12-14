namespace meadow_motion {
struct Controls {
    float3 origin_m;
    int seed;
    float release_s;
    float ramp_s;
    float transition_s;
    float wind_gain;
    float heading_rad;
    float speed_mps;
    float sink_mps;
    float radius_m;
    float spin_hz;
    float sway_m;
    float sway_hz;
    float flutter_rad;
    float flutter_hz;
    float pitch_follow;
    float gather_s;
    float join_s;
    float spread_m;
    float spacing_m;
};
}
