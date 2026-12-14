// Minimal Clang vector adapters for the two registered component sources.
using float4 = float __attribute__((ext_vector_type(4)));
using std::sqrt;
using std::exp;
using std::pow;
struct SceneLight { float3 sun; float day; float3 sunColor, zenith, horizon; };
float3 scene_sky(SceneLight l, float3) { return l.zenith; }
float3 mix(float3 a, float3 b, float t) { return a + t * (b - a); }
float dot(float3 a, float3 b) { return a.x*b.x + a.y*b.y + a.z*b.z; }
float3 normalize(float3 v) { return v / sqrt(dot(v, v)); }
float2 floor(float2 v) { return float2(std::floor(v.x), std::floor(v.y)); }
#define int2(v) __builtin_convertvector((v), int2)
