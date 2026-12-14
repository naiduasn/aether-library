int main() {
    float3 up = float3(0, 1, 0), white = float3(1, 1, 1);
    SceneLight light{up, 1, white, white, white};
    auto c = i_valley;
    c.bend_m = 0;
    float depth = 1.e5f;
    float3 eye = up * (c.water_m + 10);
    landscape_shade(c, eye, -up, 0, light, nullptr, 0, depth);
    assert(abs(depth - 10) < 0.01f);
    depth = 1.e5f;
    landscape_shade(c, eye, up, 0, light, nullptr, 0, depth);
    assert(depth == 1.e5f);

    bool found = false;
    for (int k = 0; k < 50; ++k) {
        auto tree = landscape_tree(c, int2{k, -2});
        if (!tree.present) continue;
        found = true;
        float3 above = tree.foot + (tree.height_m + 2) * up;
        landscape_shade(c, above, -up, 0, light, nullptr, 0, depth);
        assert(abs(depth - 2) < 0.01f);
        c.occupancy = 0;
        depth = 1.e5f;
        landscape_shade(c, above, -up, 0, light, nullptr, 0, depth);
        assert(abs(depth - 2 - tree.height_m) < 0.02f);
        break;
    }
    assert(found);
    float3 black{};
    assert(weather_apply(i_sky, black, eye, up, 10, 0, light).x == 0);
    bool cloudy = false;
    for (int i = 0; i < 32; ++i) {
        float3 ray = normalize(float3(0.03f * i, 0.35f, 1));
        cloudy |= weather_apply(i_sky, black, eye, ray, 1.e5f, 0, light).x > 0;
    }
    assert(cloudy);

    // The examples hold on the world origin. Probe oblique rays inside
    // the camera frustum to catch forest traversal or framing regressions.
    auto cam = i_camera;
    float3 origin = float3(sin(cam.yaw_rad)*cam.distance_m, cam.height_m,
                           -std::cos(cam.yaw_rad)*cam.distance_m);
    float3 look = normalize(cam.look_offset - origin);
    float3 right = normalize(float3(look.z, 0, -look.x));
    float3 vertical = float3(right.z*look.y, right.x*look.z-right.z*look.x, -right.x*look.y);
    bool grove = false, sky = false;
    for (float x : {-0.64f, -0.4f, -0.24f, 0.24f, 0.4f, 0.64f}) {
        for (float y : {-0.28f, -0.16f, -0.08f, 0.f, 0.24f, 0.32f}) {
            float3 ray = normalize(look * cam.focal + right * x + vertical * y);
            float far = 1.e5f, near = far;
            auto bare = i_valley;
            bare.occupancy = 0;
            landscape_shade(bare, origin, ray, 0, light, nullptr, 0, far);
            landscape_shade(i_valley, origin, ray, 0, light, nullptr, 0, near);
            grove |= near < far;
            sky |= near == 1.e5f && weather_apply(i_sky, black, origin, ray, near, 0, light).x > 0;
        }
    }
    assert(grove && sky);
}
