// Included after the actual composed scene by test_paper.py.
#include <cstdlib>

static void check(bool ok, const char* label, float t) {
    if (!ok) {
        fprintf(stderr, "%s at t=%g\n", label, t);
        std::exit(1);
    }
}

static void expect_color(F3 actual, F3 expected, const char* label, float t) {
    if (!(length(actual - expected) <= 2.e-5f)) {
        fprintf(stderr, "%s at t=%g: got (%g, %g, %g), expected (%g, %g, %g)\n",
                label, t, actual.x, actual.y, actual.z, expected.x, expected.y, expected.z);
        std::exit(1);
    }
}

// Aim the untracked camera at a world point using its centre ray and projection basis.
static F2 aim(CameraRay centre, F3 point) {
    F3 right = normalize(cross(float3(0, 1, 0), centre.d));
    F3 up = cross(centre.d, right);
    F3 direction = point - centre.o;
    return i_camera.focal * float2(dot(direction, right), dot(direction, up)) / dot(direction, centre.d);
}

struct ReferenceHit {
    F3 color;
    float depth;
};

static ReferenceHit paper_hit(CameraRay ray, Pose pose, const GliderControls& shape,
                              const PaperControls& material, SceneLight sun, float t) {
    F3 local_o = scene_local(ray.o - pose.pos, pose);
    F3 local_d = scene_local(ray.d, pose);
    const PaperSample hit = glider_shape(shape, local_o / shape.scale_m, local_d, t);
    check(hit.t > 0 && hit.t < 1.e6f, "reference ray missed the scaled paper", t);
    check(glider_shape(shape, local_o, local_d, t).t >= 1.e6f,
          "reference ray also hit at unit scale", t);
    F3 base = paper_shade(material, hit, local_d, scene_local(sun.sun, pose), sun.day, t);
    check(simd::reduce_min(base) > .002f, "reference paper color is too dark to measure", t);
    return {base, hit.t * shape.scale_m};
}

static F3 wing_point(F3 wing, Pose pose, float scale) {
    return pose.pos + scale * (wing.x * pose.right + wing.y * pose.up + wing.z * pose.fwd);
}

int main() {
    // Inside the fixed outer fold whose vertices are nose, crease and tip.
    const F3 wing = .03f * float3(0, .024f, 1.40f) +
                    .47f * float3(1.167f, .164f, -1.027f) +
                    .50f * float3(1.300f, .264f, -1.059f);
    const auto authored_fill = i_fill;
    const Pose origin = scene_pose(float3(0), float3(0, 0, 1), 0);
    const SceneData data{};
    struct Sample { float time, blend; };
    for (Sample sample : {Sample{0, 0}, Sample{2, 0}, Sample{3.5f, .15625f}, Sample{5, .5f},
                          Sample{6.5f, .84375f}, Sample{8, 1}, Sample{10, 1}}) {
        const float t = sample.time;
        const float blend = sample.blend;
        const Pose primary_pose = rest_motion(i_perch, t);
        const Pose mirror_pose = rest_motion(i_mirror_perch, t);
        const CameraRay centre = camera_rig_ray(i_camera, float2(0), t, origin, origin);
        const F3 primary_point = wing_point(wing, primary_pose, i_glider.scale_m);
        const F3 mirror_point = wing_point(wing, mirror_pose, i_mirror_glider.scale_m);
        const F2 primary_uv = aim(centre, primary_point);
        const F2 mirror_uv = aim(centre, float3(mirror_point.x, -mirror_point.y, mirror_point.z));
        const CameraRay primary_ray = camera_rig_ray(i_camera, primary_uv, t, origin, origin);
        const CameraRay water_ray = camera_rig_ray(i_camera, mirror_uv, t, origin, origin);
        check(primary_ray.d.y > 0 && water_ray.d.y < -.001f, "invalid camera ray geometry", t);
        const F3 water_point = water_ray.o - water_ray.d * (water_ray.o.y / water_ray.d.y);
        const CameraRay reflection = {water_point, float3(water_ray.d.x, -water_ray.d.y, water_ray.d.z)};
        const SceneLight sun = sunlight_light(i_sun, t);
        const ReferenceHit primary = paper_hit(primary_ray, primary_pose, i_glider, i_paper, sun, t);
        const ReferenceHit mirror = paper_hit(reflection, mirror_pose, i_mirror_glider, i_mirror_paper, sun, t);

        // Flat water, full reflection, and no glitter, foam, contact shadows or emitters.
        // The lake's own sky tint cannot contribute on this ray because the paper replaces it.
        const F3 body = mix(i_lake.deep_night, i_lake.deep_day, sun.day);
        const float fresnel = skyfill_fresnel(-water_ray.d.y);
        const auto check_rays = [&](F3 factor) {
            expect_color(shade(primary_uv, t, data), primary.color * factor, "primary paper", t);
            expect_color(shade(mirror_uv, t, data), mix(body, mirror.color * factor, fresnel), "reflected paper", t);
        };
        i_fill = authored_fill;
        i_fill.sky_from = i_fill.sky_to = float3(1);
        check_rays(float3(1));  // default environment
        i_fill.environment = 1;
        const auto authored_sun = i_sun;
        i_sun.zenith_day = i_sun.zenith_night = float3(0);
        i_sun.horizon_day = i_sun.horizon_night = float3(0);
        check_rays(float3(1));  // no division by sky radiance
        i_sun = authored_sun;

        const Pose poses[] = {primary_pose, mirror_pose};
        float primary_depth = 1.e5f, mirror_depth = 1.e5f;
        skyfill_subjects(primary_ray.o, primary_ray.d, t, sun, poses, primary_depth, float3(0));
        skyfill_subjects(reflection.o, reflection.d, t, sun, poses, mirror_depth, float3(0));
        check(abs(primary_depth - primary.depth) < 2.e-5f, "primary paper depth must be in metres", t);
        check(abs(mirror_depth - mirror.depth) < 2.e-5f, "reflected paper depth must be in metres", t);

        i_fill = authored_fill;
        i_fill.environment = 0;
        check_rays(float3(1));

        // Expected smoothstep weights are tabulated above. The authored endpoints
        // drive one channel to zero and another past two so both bounds are observable.
        const F3 tint = simd::clamp(float3(3.f * (1.f - blend), 3.f * blend, .5f + blend), float3(0), float3(2));
        for (float environment : {.35f, 1.f}) {
            i_fill.environment = environment;
            check_rays(mix(float3(1), tint, environment));
        }
    }
}
