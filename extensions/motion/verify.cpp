// Compile the actual emitted equations as C++ with Apple's CPU SIMD vectors.
#include <simd/simd.h>
#include <algorithm>
#include <cassert>
#include <cmath>
using simd::float3;
using uint = unsigned int;
#define float3(...) simd::make_float3(__VA_ARGS__)
using simd::cross;
using simd::length;
using std::max;
using std::min;
using std::sin;
using std::cos;
using std::atan2;
using std::sqrt;
#include "examples.inc"
using namespace meadow_motion;

// Synthetic wind records both sampling arguments in the velocity.
struct WindControls {};
inline float3 wind_velocity(const WindControls&, float3 p, float t) {
    return float3(p.y, t, 0);
}
#define constant const
#define WIND_CONSTANT constant
#include "wind_adapter.metal"
#undef constant

void frame(Sample s) {
    assert(std::isfinite(length(s.position)) && std::isfinite(length(s.velocity)));
    for (auto axis : {s.right, s.up, s.forward})
        assert(std::abs(length(axis) - 1) < 2e-5f);
    assert(length(cross(s.right, s.up) - s.forward) < 2e-5f);
}

void same(Sample a, Sample b) {
    assert(length(a.position-b.position) == 0 && length(a.velocity-b.velocity) == 0);
    assert(length(a.right-b.right) == 0 && length(a.up-b.up) == 0 &&
           length(a.forward-b.forward) == 0);
}

template<class Path>
void check(Path path, float t) {
    auto s = path(t);
    frame(s);
    auto l = path(t - .001f), r = path(t + .001f);
    assert(length((r.position - l.position) / .002f - s.velocity) < .009f);
    assert(length(r.velocity - l.velocity) < .03f);
    assert(length(r.right - l.right) < .06f);
    assert(length(r.forward - l.forward) < .06f);
}

int main() {
    float3 zero = {0,0,0};
    for (float y : {-10.f, 0.f, 10.f})
        frame(orient(zero, float3(0,y,0), 0, .8f, 1));
    auto held = seed_release_91(1.25f);
    same(held, seed_release_91(-1));
    assert(length(held.position - float3(-2,12,0)) == 0 && length(held.velocity) == 0);
    for (auto t : {1.25f, 1.57f, 2.f, 5.57f, 9.f}) check(seed_release_91, t);
    for (auto t : {.5f, 1.f, 3.5f, 4.f, 5.f, 6.5f, 10.f}) check(firefly_gathering_11, t);
    // One full revolution after spin-up cancels the orbital displacement.
    auto a = seed_release_91(6), b = seed_release_91(6 + 1.f/2.3f);
    assert(length(b.position - a.position - float3(1.6f,-.5f,-.3f)/2.3f) < 1e-5f);

    auto c = gathering();
    auto expected = evaluate(c, 11, 6, 5.f, float3(1.2f,.5f,0), float3(1.2f,4,0));
    same(expected, in_wind(c, 11, 6, 5.f, WindControls{}));
    auto member = [&](int i, float t) {
        return evaluate(c, 700u+i, i, t, zero, float3(.25f,0,.08f));
    };
    auto saved = member(7, 4.17f);
    for (int k=100; k>=0; --k) {
        float t = k * .1f;
        for (int i=24; i>=0; --i) {
            auto s = member(i,t);
            frame(s);
            for (int j=0; j<i; ++j)
                assert(length(s.position-member(j,t).position) >= .15999f);
        }
    }
    same(saved, member(7,4.17f));
    assert(length(member(0,1).position-member(24,1).position) > 7);
    assert(length(member(0,8).position-member(24,8).position) < 2.1f);
    assert(length(firefly_gathering_11(4).position - firefly_gathering_32(4).position) > .16f);
    assert(phase(729, 11) != phase(729, 32));
    ++c.seed;
    assert(length(saved.position-member(7,4.17f).position) > .001f);
    --c.seed;
    same(saved, member(7,4.17f));
    // Pure drift with an exactly integrable change of wind.
    c.speed_mps = c.sway_m = c.flutter_rad = 0;
    c.wind_gain = 1;
    auto drift = [&](float t) { return evaluate(c, 1, -1, t, zero, float3(2,0,0)); };
    assert(length(drift(4).position - c.origin_m - float3(3,0,0)) < 1e-6f);
    assert(length(drift(5).velocity - float3(2,0,0)) < 1e-6f);
    auto still = drift(1);
    c.flutter_rad = 1;
    auto flutter = drift(1);
    assert(length(still.right-flutter.right) > .001f);
    assert(length(still.position-flutter.position) == 0);
}
