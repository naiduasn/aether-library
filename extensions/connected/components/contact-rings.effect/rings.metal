// Rings where Director contacts touch the attached water. The composer defines both hooks from the
// world's contacts on this surface as (x, z, time_s, strength). A ring starts strictly after its contact.
int scene_contact_count();
float4 scene_contact(int i);
float contact_rings_disturbance(constant ContactRingsControls& c, float2 p, float t) {
    float h = 0.;
    for (int i = 0; i < scene_contact_count(); i++) {
        float4 k = scene_contact(i);
        float age = t - k.z;
        if (age <= 0. || age > c.life_s)
            continue;
        float x = length(p - k.xy) - c.speed_mps * age;
        float env = exp(-age / (.35 * c.life_s)) * ss(c.life_s, .6 * c.life_s, age);
        h += c.strength_m * k.w * env * exp(-sq(x / (1.5 * c.wavelength_m))) * sin(TAU * x / c.wavelength_m);
    }
    return h;
}
