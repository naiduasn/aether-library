// Native rain rings on a water surface. Each grid cell receives drops at a steady rate and
// keeps its two most recent. Everything is a function of time, so seeking backward is exact.
float rain_rings_rate(constant RainRingsControls& c, float t) {
    return ss(c.start_s - .5, c.start_s, t) * (1. - ss(c.fade_start_s, c.fade_end_s, t));
}
float rain_rings_disturbance(constant RainRingsControls& c, float2 p, float t) {
    if (dot(p - c.center.xz, p - c.center.xz) > sq(c.radius_m))
        return 0.;
    float period = 1. / max(1.e-4, c.rate_per_m2s * sq(c.cell_m));
    float2 cell = floor(p / c.cell_m);
    float h = 0.;
    for (int j = -1; j <= 1; j++)
        for (int i = -1; i <= 1; i++) {
            float2 g = cell + float2(i, j);
            float phase = hash(g + c.seed * 17.31) * period;
            float latest = floor((t - phase) / period);
            for (int k = 0; k < 2; k++) {
                float index = latest - float(k);
                float t0 = phase + index * period;
                float age = t - t0;
                if (age < 0. || age > c.ring_life_s)
                    continue;
                if (hash(g * 1.37 + index * .731 + c.seed) > rain_rings_rate(c, t0))
                    continue;
                float2 centre = (g + .1 + .8 * hash2(g + index * 3.13 + c.seed * 5.1)) * c.cell_m;
                float front = c.ring_speed_mps * age;
                float x = length(p - centre) - front;
                // Rings fade before they could cross into a cell that is not sampled.
                float env = exp(-age / (.35 * c.ring_life_s)) * ss(c.ring_life_s, .6 * c.ring_life_s, age) *
                            ss(c.cell_m, .8 * c.cell_m, front);
                h += c.strength_m * env * exp(-sq(x / (1.5 * c.wavelength_m))) * sin(TAU * x / c.wavelength_m);
            }
        }
    return h;
}
