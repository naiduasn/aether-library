// Base-only scene adapter. Keep the public engine-dependent trace and air
// helpers out of scenes assembled with just engine/base.metal.
float landscape_height(constant LandscapeControls& c, float2 p, float t) {
    return max(c.water_m, LandscapeField{c}(p, 0.02f));
}

// A crown fits entirely inside its cell. Visit cells in ray order and
// intersect each occupied ellipsoid in unit-sphere coordinates.
bool landscape_grove(constant LandscapeControls& c, float3 o, float3 d,
                     thread float& depth, thread float3& normal, thread float& species) {
    if (c.occupancy == 0.0f) return false;
    int2 cell = int2(floor(o.xz / c.spacing_m));
    int sx = d.x < 0 ? -1 : 1, sz = d.z < 0 ? -1 : 1;
    float dx = c.spacing_m / max(abs(d.x), 1.e-8f);
    float dz = c.spacing_m / max(abs(d.z), 1.e-8f);
    float tx = d.x == 0 ? 1.e8f : ((cell.x + (sx > 0)) * c.spacing_m - o.x) / d.x;
    float tz = d.z == 0 ? 1.e8f : ((cell.y + (sz > 0)) * c.spacing_m - o.z) / d.z;
    for (int i = 0; i < 96; ++i) {
        LandscapeTree tree = landscape_tree(c, cell);
        if (tree.present) {
            float h = 0.5f * tree.height_m;
            float3 axes = float3(tree.radius_m, h, tree.radius_m);
            float3 p = (o - tree.foot - float3(0, h, 0)) / axes;
            float3 v = d / axes;
            float center = -dot(p, v) / dot(v, v);
            float3 nearest = p + center * v;
            float chord = 1.0f - dot(nearest, nearest);
            if (chord > 0) {
                float halfChord = sqrt(chord / dot(v, v));
                float hit = center - halfChord;
                if (hit <= 0) hit = center + halfChord;
                if (hit > 0 && hit < depth) {
                    depth = hit;
                    normal = normalize((p + v * hit) / axes);
                    species = tree.species;
                    return true;
                }
            }
        }
        if (min(tx, tz) >= depth) break;
        if (tx < tz) { cell.x += sx; tx += dx; }
        else { cell.y += sz; tz += dz; }
    }
    return false;
}

// The water plane is a lower bound everywhere. Sample the endpoint too:
// a ray can reach water or a nearer bank on the last partial interval.
float landscape_ground_depth(constant LandscapeControls& c, float3 o, float3 d, float limit) {
    LandscapeField field{c};
    float end = limit;
    if (d.y < 0 && o.y > c.water_m)
        end = min(end, (c.water_m - o.y) / d.y);
    float lo = 0.0f, dist = min(0.001f, end);
    float bankRate = abs(d.x) + 0.035f * c.bend_m * abs(d.z);
    for (int i = 0; i < 288; ++i) {
        float3 p = o + dist * d;
        float b = field.bank(p.xz);
        // Noise and fb are bounded by one. Skip expensive noise evaluation
        // above the envelope, including the entire submerged channel.
        float ceiling = c.water_m + smoothstep(0.0f, 4.0f, b)
                      + c.relief_m * smoothstep(c.meadow_m, c.meadow_m + c.run_m, b);
        if (p.y <= ceiling && p.y <= landscape_height(c, p.xz, 0)) {
            for (int j = 0; j < 16 && dist - lo > 0.001f; ++j) {
                float mid = (lo + dist) * 0.5f;
                float3 q = o + mid * d;
                if (q.y > landscape_height(c, q.xz, 0)) lo = mid;
                else dist = mid;
            }
            return dist;
        }
        if (dist >= end) break;
        if (d.y >= 0 && p.y > c.water_m + 1.0f + c.relief_m) return limit;
        // Minimum progress reaches 4 km in 285 advances even at zero
        // clearance. Inside the channel no ground can precede the bank.
        float stride = max(0.2f + 0.015f * dist, 0.06f * (dist - 250.0f));
        if (b < 0) stride = max(stride, -b / max(bankRate, 1.e-8f));
        lo = dist;
        dist = min(end, dist + stride);
    }
    return end;
}

float3 landscape_shade(constant LandscapeControls& c, float3 o, float3 d, float t, SceneLight L,
                       thread const float4* casters, int count, thread float& depth) {
    LandscapeField field{c};
    float limit = min(depth, 4000.0f);
    float dist = landscape_ground_depth(c, o, d, limit);
    float3 n = float3(0, 1, 0);
    float3 albedo = float3(0.26f, 0.39f, 0.12f);
    bool water = false;
    if (dist < limit) {
        float2 xz = o.xz + d.xz * dist;
        water = field.bank(xz) < 0;
        if (!water) {
            float w = max(0.04f, dist * 0.002f);
            float2 e = float2(w, 0);
            n = normalize(float3(field(xz-e, w) - field(xz+e, w), 2*w,
                                 field(xz-e.yx, w) - field(xz+e.yx, w)));
            albedo = mix(albedo, float3(0.39f, 0.33f, 0.28f),
                         smoothstep(0.12f, 0.5f, 1.0f - n.y));
            albedo *= 0.7f + 0.6f * noise(xz * 0.25f);
        }
    }
    float species = 0;
    if (landscape_grove(c, o, d, dist, n, species)) {
        water = false;
        albedo = mix(float3(0.025f, 0.105f, 0.075f), float3(0.12f, 0.27f, 0.08f), species);
    } else if (dist >= limit) {
        return scene_sky(L, d);
    }
    depth = dist;
    float3 light = L.zenith * 0.55f + L.sunColor * L.day * max(0.0f, dot(n, L.sun));
    float3 col = albedo * light;
    if (water) {
        float3 reflected = scene_sky(L, float3(d.x, -d.y, d.z));
        col = mix(float3(0.035f, 0.17f, 0.19f) * light, reflected,
                  0.12f + 0.8f * pow(max(0.0f, 1.0f + d.y), 5.0f));
    }
    return mix(col, L.horizon, 1.0f - exp(-0.002f * depth));
}

// Part of the nearest opaque thing the ray meets within the 4 km limit, as landscape_shade
// decides it: crown, else river, else valley floor. -1 for sky. Ids are in component.json.
int landscape_part(constant LandscapeControls& c, float3 o, float3 d, float t) {
    float limit = 4000.0f;
    float dist = landscape_ground_depth(c, o, d, limit);
    float3 n;
    float species;
    if (landscape_grove(c, o, d, dist, n, species)) return 2;
    if (dist >= limit) return -1;
    return LandscapeField{c}.bank(o.xz + d.xz * dist) < 0 ? 1 : 0;
}
