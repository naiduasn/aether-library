inline float3 botany_finish_shade(constant BotanyFinishControls& c, SurfaceHit h,
                                  float3 d, SceneLight L, float t) {
    botany::Palette p = {c.sheet,c.rib,c.core,c.roughness,c.transmission};
    return botany::shade(p,h,L,c.footprint);
}
