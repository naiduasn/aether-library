// Original L0.5 firefly draft at t=0. Parameterize rays by world slope
// within the camera frustum so a probe is independent of pixel jitter.
float shade(LandscapeControls c, float3 o, float3 d, float limit = 1.e5f) {
    float depth = limit;
    landscape_shade(c, o, d, 0, SceneLight{}, nullptr, 0, depth);
    return depth;
}

// Independent dense first crossing. Integer indexing avoids accumulated drift.
float reference(LandscapeControls c, float3 o, float3 d, float limit) {
    for (int i = 1; i * 0.005f <= limit; ++i) {
        float3 p = o + (i * 0.005f) * d;
        if (p.y <= landscape_height(c, p.xz, 0)) return i * 0.005f;
    }
    return limit;
}

int main() {
    LandscapeControls c = {37, 0, 1.2f, 1, 0, 5, 75, 27, 4, .55f, 9, 100};
    auto bare = c;
    bare.occupancy = 0;
    float3 eye = float3(0, .265, -.92);
    float3 d = normalize(float3(.03, .003, 1));
    float tree = 1.e5f, species = 0;
    float3 n{};
    assert(landscape_grove(c, eye, d, tree, n, species));
    float ref = reference(c, eye, d, 350);
    printf("bank %.3f m, grove alone %.3f m, composed %.3f m\n", ref, tree, shade(c, eye, d));
    assert(tree > 290 && tree < 320 && ref > 120 && ref < 135);
    assert(shade(c, eye, d, 100) == 100);

    for (float y : {.255f, .265f, .275f}) {
        for (float x : {.0295f, .03f, .0305f, .04f, .12f, .65f}) {
            float3 o = float3(0, y, -.92);
            float3 ray = normalize(float3(x, .003, 1));
            float ground = reference(c, o, ray, 200);
            assert(ground < 200);
            assert(abs(shade(bare, o, ray) - ground) < .007f);
            assert(abs(shade(c, o, ray) - ground) < .007f);
        }
    }

    // The same stand really is visible along a higher line of sight.
    float3 high = normalize(float3(.03, .009, 1));
    float visible = shade(c, eye, high);
    assert(visible > 290 && visible < 310);
    assert(reference(c, eye, high, visible) == visible);
    assert(shade(bare, eye, high) > visible);

    // Shallow water, straight open channel, sky and finite foreground.
    float3 water = normalize(float3(0, -.0001, 1));
    assert(abs(shade(c, eye, water) - 2650) < .002f);
    assert(shade(c, eye, water, 2000) == 2000);
    assert(shade(c, eye, float3(0, 0, 1)) == 1.e5f);
    assert(shade(c, eye, float3(0, 1, 0)) == 1.e5f);
    // Force the minimum stride all the way out on a level shelf.
    bare.relief_m = 0;
    bare.bend_m = 1;
    float3 farEye = float3(20, 1.01, 0);
    assert(shade(bare, farEye, normalize(float3(0, -1.e-6, 1))) == 1.e5f);
    assert(maxSteps == 286);  // Initial sample plus 285 advances to 4 km.
    assert(maxSteps <= 288 && maxCells <= 96);
    printf("maximum march %d, maximum grove %d\n", maxSteps, maxCells);
}
