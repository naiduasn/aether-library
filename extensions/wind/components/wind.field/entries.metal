// Materialize the public control value without aliasing unrelated structs.
#ifdef __METAL_VERSION__
inline WindControls wind_field_view(constant WindFieldControls& c) {
#else
inline WindControls wind_field_view(const WindFieldControls& c) {
#endif
    return WindControls{c.heading_deg, c.speed_mps, c.origin, c.ref_height_m, c.shear_exponent, c.turbulence, c.turbulence_scale_m, c.vertical_ratio, c.seed, {
        WindGust{c.gust0_arrival_s, c.gust0_peak_mps, c.gust0_front_speed_mps, c.gust0_rise_s, c.gust0_decay_s, c.gust0_lateral_offset_m, c.gust0_lateral_width_m},
        WindGust{c.gust1_arrival_s, c.gust1_peak_mps, c.gust1_front_speed_mps, c.gust1_rise_s, c.gust1_decay_s, c.gust1_lateral_offset_m, c.gust1_lateral_width_m},
        WindGust{c.gust2_arrival_s, c.gust2_peak_mps, c.gust2_front_speed_mps, c.gust2_rise_s, c.gust2_decay_s, c.gust2_lateral_offset_m, c.gust2_lateral_width_m},
        WindGust{c.gust3_arrival_s, c.gust3_peak_mps, c.gust3_front_speed_mps, c.gust3_rise_s, c.gust3_decay_s, c.gust3_lateral_offset_m, c.gust3_lateral_width_m}
    }};
}
