// Loader entry for wind.field. The composer emits WindFieldControls from component.json: the wind
// controls, then gust0..gust3 fields, in wind.py pack order. That is the same memory as WindControls,
// so the public API (wind_velocity, wind_lagged, wind_gust_arrival, wind_gust_envelope,
// wind_speed_bound) runs on a composed instance through this view: wind_velocity(wind_field_view(i_wind), p, t).
static_assert(sizeof(WindFieldControls) == sizeof(WindControls), "wind.field: flat controls must match WindControls");
static_assert(__builtin_offsetof(WindFieldControls, gust0_arrival_s) == __builtin_offsetof(WindControls, gusts),
              "wind.field: gust slots must start where WindControls.gusts does");
static_assert(__builtin_offsetof(WindFieldControls, gust3_lateral_width_m) ==
                  __builtin_offsetof(WindControls, gusts) + (4 * 7 - 1) * sizeof(float),
              "wind.field: gust slots must be 4 x 7 floats");

inline WIND_CONSTANT WindControls& wind_field_view(WIND_CONSTANT WindFieldControls& c) {
    return *reinterpret_cast<WIND_CONSTANT WindControls*>(&c);
}
