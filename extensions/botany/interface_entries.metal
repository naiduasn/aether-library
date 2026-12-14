// Optional hit/0.1 entry signatures. A host may define BOTANY_LOCAL_WIND(c,t)
// to sample a field at absolute shutter time. Default is a fixed local sample.
// Supply generated control structs instead by defining BOTANY_GENERATED_CONTROLS.
#ifndef BOTANY_GENERATED_CONTROLS
struct BotanyPlantControls {
    int species, quality, seed;
    float length_m, width_m, curl_rad, compliance;
    float3 wind_mps;
};
struct BotanyFinishControls {
    float3 sheet, rib, core;
    float roughness, transmission, footprint;
};
#endif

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

inline float3 botany_finish_shade(constant BotanyFinishControls& c, SurfaceHit h,
                                  float3 d, SceneLight L, float t) {
    botany::Palette p = {c.sheet,c.rib,c.core,c.roughness,c.transmission};
    return botany::shade(p,h,L,c.footprint);
}
