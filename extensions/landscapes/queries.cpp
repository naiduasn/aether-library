// Compile the extension itself with Clang vector types and bounded test inputs.
// These stand-ins don't verify Aether noise, ray marching or air integration.
#include <algorithm>
#include <cassert>
#include <cmath>
#include <initializer_list>
using std::abs;
using std::max;
using std::min;
using std::sin;
using uint = unsigned int;
using float2 = float __attribute__((ext_vector_type(2)));
using float3 = float __attribute__((ext_vector_type(3)));
using int2 = int __attribute__((ext_vector_type(2)));
#define constant const
#define thread
#define float2(a,b) float2{float(a),float(b)}
#define float3(a,b,c) float3{float(a),float(b),float(c)}
float mix(float a, float b, float t) { return a + t * (b - a); }
float smoothstep(float a, float b, float x) {
    float t = std::clamp((x - a) / (b - a), 0.f, 1.f);
    return t * t * (3 - 2 * t);
}
float noise(float2 p) { return 0.5f + 0.5f * sin(p.x + p.y); }
float fb(float2 p, int) { return noise(p); }
template<class T> float3 heightNormal(T, float2, float) { std::abort(); }
template<class T> float traceHeight(T, float3, float3, float, float, int) { std::abort(); }
struct Air {};
constexpr float planet = 6371000;
Air integrateAir(float3, float3, float, float3) { std::abort(); }

// INSERT SOURCE

// PUBLIC TESTS
void terrain_and_trees(LandscapeControls c) {
    LandscapeField f{c};
    int count = 0;
    for (int i = -100; i <= 100; ++i) {
        float2 p = float2(i * 5, -19);
        float y = f(p, 0.02f);
        assert(y >= c.water_m - c.depth_m && y <= c.water_m + 1 + c.relief_m);
        assert(f.bank(p) < 0 ? y <= c.water_m : y >= c.water_m);
        int2 cell{i, -7};
        auto tree = landscape_tree(c, cell);
        auto other = c;
        ++other.seed;
        auto changed = landscape_tree(other, cell);
        auto again = landscape_tree(c, cell);
        assert(changed.foot.x != tree.foot.x || changed.foot.z != tree.foot.z);
        assert(again.present == tree.present && again.height_m == tree.height_m &&
               again.species == tree.species && again.radius_m == tree.radius_m &&
               again.foot.x == tree.foot.x && again.foot.z == tree.foot.z);
        assert(tree.foot.y == f(tree.foot.xz, 0.02f));
        assert(std::floor(tree.foot.x / c.spacing_m) == i);
        assert(std::floor(tree.foot.z / c.spacing_m) == -7);
        if (!tree.present) continue;
        ++count;
        assert(tree.foot.y > c.water_m && tree.foot.y < c.water_m + c.treeline_m);
        assert(f.bank(tree.foot.xz) > c.meadow_m);
        assert(tree.height_m <= c.tree_m && tree.radius_m <= c.spacing_m * 0.31f);
    }
    assert(count > 0 && count < 201);
    c.bend_m = 0;
    c.occupancy = 0;
    LandscapeField straight{c};
    assert(straight(float2(0, 16), 0) == c.water_m - c.depth_m);
    assert(straight(float2(-c.channel_m, 16), 0) == c.water_m);
    for (int i = -20; i < 20; ++i) assert(!landscape_tree(c, int2{i, 0}).present);
}

void clouds(LandscapeControls c) {
    float d = c.thickness_m;
    auto check = [&](float y, float dy, float limit, float a, float b) {
        auto span = landscape_interval(c, float3(0, c.base_m+y, 0),
                                       float3(dy == 0, dy, 0), limit);
        assert(span.x == a && span.y == b);
    };
    check(-10, 1, 500, 10, 10+d);
    check(-10, 1, 9, 0, 0);
    check(-10, 1, 12, 10, 12);
    check(d+5, -1, 500, 5, 5+d);
    check(d+5, 1, 500, 0, 0);
    check(5, -1, 500, 0, 5);
    check(5, 0, 20, 0, 20);
    check(0, 0, 20, 0, 0);
    check(0, 1, 0, 0, 0);
    check(d, -1, 500, 0, d);
    float2 velocity = float2(3, -2);
    float3 p = float3(4, c.base_m, 7);
    assert(landscape_cloud(c, p, 0, velocity, 1) == 0);
    p.y += d;
    assert(landscape_cloud(c, p, 0, velocity, 1) == 0);
    p.y -= d / 2;
    bool varied = false;
    for (int i = 0; i < 100; ++i) {
        p.x += 17;
        float a = landscape_cloud(c, p, 4, velocity, 1);
        float b = landscape_cloud(c, p, 90, velocity, 1);
        assert(a >= 0 && a <= 1 && b >= 0 && b <= 1);
        assert(landscape_cloud(c, p, 4, velocity, 1) == a);
        assert(landscape_cloud(c, p - float3(12, 0, -8), 0, velocity, 1) == a);
        varied |= a != b;
    }
    assert(varied);
    c.coverage = 0;
    assert(landscape_cloud(c, p, 4, velocity, 1) == 0);
}

int main() {
    float3 anchor{};
    assert(meadow_anchor(float2(10, 0), 0.3f, anchor));
    assert(anchor.x == 10 && anchor.y > 0.3f && anchor.z == 0);
    assert(!meadow_anchor(float2(0, 0), 0.3f, anchor));
    assert(!meadow_anchor(float2(90, 0), 0.3f, anchor));
    assert(ridge_midpoint(float3(0, 0, 0), float3(0, 1, 0), 50, 3, float2(1, 0), 1) == 0);
    for (auto c : {meadow_valley, cloud_ridge}) {
        terrain_and_trees(c);
        clouds(c);
    }
}
