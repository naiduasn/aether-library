// Optional. Include after wind_velocity(constant WindControls&, float3, float)
// and performance.metal. The two key samples are shared across a formation.
namespace meadow_motion {
inline Sample in_wind(Controls c, uint subject, int slot, float shutter,
                      WIND_CONSTANT WindControls& field) {
    float end = c.release_s + c.ramp_s + c.transition_s;
    float3 startWind = wind_velocity(field, c.origin_m, c.release_s);
    float3 endWind = wind_velocity(field, c.origin_m, end);
    return evaluate(c, subject, slot, shutter, startWind, endWind);
}
}
