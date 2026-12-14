// Interpolate u and v barycentrically; part is constant across each face.
namespace botany {
struct Finish { float3 albedo; float roughness, transmission; };

inline float lineMask(float d, float halfWidth, float filterWidth) {
    return (1.0f - smoothstep(halfWidth, halfWidth+filterWidth,abs(d)))
        * halfWidth/(halfWidth + .5f*filterWidth);
}

inline Finish appearance(Palette p, int part, float u, float v, float footprint) {
    float filterWidth = max(.001f,footprint);
    if (part == Petiole || part == Stalk) return Finish{p.rib,p.roughness,0};
    if (part == Nut || part == Pollen)
        return Finish{p.core*(.75f+.25f*u),p.roughness,0};
    float rib = 0;
    if (part == Wing) {
        float lane = (v+1)*.5f;
        float fan = lane*(9-4*u);
        rib = max(lineMask(lane,.055f,filterWidth),
                  .55f*lineMask(fan-floor(fan+.5f),.045f,6*filterWidth));
    } else if (part == GrassBlade) {
        rib = lineMask(v,.085f,filterWidth);
    } else if (part == Blade) {
        float branch = 10*u - 1.15f*abs(v);
        rib = max(lineMask(v,.045f,filterWidth),
                  .38f*lineMask(branch-floor(branch+.5f),.05f,11*filterWidth));
    } else {
        rib = .45f*(1-u)*lineMask(v,.15f,filterWidth);
    }
    return Finish{mix(p.sheet*(.79f+.21f*u),p.rib,rib),p.roughness,
                  p.transmission*(1-.8f*rib)};
}
} // namespace botany
