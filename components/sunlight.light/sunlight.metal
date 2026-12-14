// A sun that moves between two elevations over a ramp, with day and night sky tints.
// The ramp generalises filmSun() and day() from Windward's light.metal.
SceneLight sunlight_light(constant SunlightControls& c, float t) {
    float k = ss(c.ramp_start_s, c.ramp_end_s, t);
    float el = mix(c.elevation_from_rad, c.elevation_to_rad, k);
    SceneLight L;
    L.sun = float3(sin(c.azimuth_rad) * cos(el), sin(el), cos(c.azimuth_rad) * cos(el));
    L.day = mix(c.day_from, c.day_to, k);
    L.sunColor = c.sun_color * mix(c.sun_from, 1., k);
    L.zenith = mix(c.zenith_night, c.zenith_day, L.day);
    L.horizon = mix(c.horizon_night, c.horizon_day, L.day);
    return L;
}
