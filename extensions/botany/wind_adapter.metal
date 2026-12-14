// Optional. Append after wind.metal and botany.metal. Rotation columns
// are the world-space local axes of the instance, with no scale or shear.
namespace botany {
inline float3 localWind(constant WindControls& field, float3 pivot_m,
                        float3x3 localToWorld, float shutter_s) {
    return transpose(localToWorld) * wind_velocity(field,pivot_m,shutter_s);
}
} // namespace botany
