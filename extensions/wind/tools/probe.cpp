// CPU reference for extensions/wind/wind.metal: compiles the exact Metal source as C++ through
// Apple's simd types. No GPU, no rendering. Driven by tools/wind.py.
//
// stdin, first line: the flattened controls (extension.json order, then 4 gusts x 7 fields).
// Then one query per line, one answer line each ("%.9g" values):
//   v x y z t        -> velocity vx vy vz
//   l x y z t lag    -> lagged velocity vx vy vz
//   a i x y z        -> arrival time of gust i at p
//   e i x y z t      -> envelope of gust i
//   b                -> speed bound
#include <simd/simd.h>
#include <cmath>
#include <cstdio>
#include <cstring>
using namespace simd;
typedef unsigned int uint;
#define WIND_CONSTANT const
#define float3(...) simd_make_float3(__VA_ARGS__)
#include "../wind.metal"
#undef float3

int main() {
    WindControls c;
    float o[3];
    float *f[] = {&c.heading_deg, &c.speed_mps, &o[0], &o[1], &o[2], &c.ref_height_m,
                  &c.shear_exponent, &c.turbulence, &c.turbulence_scale_m, &c.vertical_ratio, &c.seed};
    for (float *x : f)
        if (std::scanf("%f", x) != 1)
            return 2;
    c.origin = simd_make_float3(o[0], o[1], o[2]);
    for (auto &g : c.gusts) {
        float *gf[] = {&g.arrival_s, &g.peak_mps, &g.front_speed_mps, &g.rise_s, &g.decay_s, &g.lateral_offset_m,
                       &g.lateral_width_m};
        for (float *x : gf)
            if (std::scanf("%f", x) != 1)
                return 2;
    }
    char op[4];
    while (std::scanf("%3s", op) == 1) {
        float x, y, z, t, lag;
        int i;
        if (!std::strcmp(op, "v") && std::scanf("%f %f %f %f", &x, &y, &z, &t) == 4) {
            simd::float3 v = wind_velocity(c, simd_make_float3(x, y, z), t);
            std::printf("%.9g %.9g %.9g\n", v.x, v.y, v.z);
        } else if (!std::strcmp(op, "l") && std::scanf("%f %f %f %f %f", &x, &y, &z, &t, &lag) == 5) {
            simd::float3 v = wind_lagged(c, simd_make_float3(x, y, z), t, lag);
            std::printf("%.9g %.9g %.9g\n", v.x, v.y, v.z);
        } else if (!std::strcmp(op, "a") && std::scanf("%d %f %f %f", &i, &x, &y, &z) == 4 && i >= 0 &&
                   i < WIND_MAX_GUSTS) {
            std::printf("%.9g\n", wind_gust_arrival(c, i, simd_make_float3(x, y, z)));
        } else if (!std::strcmp(op, "e") && std::scanf("%d %f %f %f %f", &i, &x, &y, &z, &t) == 5 && i >= 0 &&
                   i < WIND_MAX_GUSTS) {
            std::printf("%.9g\n", wind_gust_envelope(c, i, simd_make_float3(x, y, z), t));
        } else if (!std::strcmp(op, "b")) {
            std::printf("%.9g\n", wind_speed_bound(c));
        } else {
            std::fprintf(stderr, "bad query: %s\n", op);
            return 3;
        }
    }
    return 0;
}
