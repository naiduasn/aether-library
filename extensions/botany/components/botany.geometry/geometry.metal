inline botany::Plant botany_plant_value(constant BotanyPlantControls& c) {
    return botany::Plant{c.species,c.quality,c.seed,c.length_m,min(c.width_m,.75f*c.length_m),c.curl_rad,c.compliance};
}

inline float botany_plant_bound(constant BotanyPlantControls& c) {
    return botany::bound(botany_plant_value(c));
}

inline SurfaceHit botany_plant_hit(constant BotanyPlantControls& c, float3 o, float3 d, float t) {
#ifdef BOTANY_LOCAL_WIND
    float3 wind = BOTANY_LOCAL_WIND(c,t);
#else
    float3 wind = c.wind_mps;
#endif
    return botany::hit(botany_plant_value(c),wind,o,d);
}
