// Aether World, examples/world/river.metal:68-104 @ 51162642fb0d347fa88fe9c2f3f57a9d2db9fc66.
// One candidate per signed cell. No camera, enumeration order or time in the key.
struct LandscapeTree {
    float3 foot;
    float height_m, radius_m, species;
    bool present;
};

float landscape_random(int2 cell, int seed, uint stream) {
    uint h = uint(cell.x) * 2654435761u + uint(cell.y) * 2246822519u;
    h ^= uint(seed) * 3266489917u + stream * 374761393u;
    h ^= h >> 16;
    h *= 2246822519u;
    h ^= h >> 13;
    return float(h >> 8) / 16777216.0f;
}

LandscapeTree landscape_tree(constant LandscapeControls& c, int2 cell) {
    LandscapeField field{c};
    float2 jitter = float2(landscape_random(cell, c.seed, 0u),
                           landscape_random(cell, c.seed, 1u)) - 0.5f;
    float2 p = (float2(cell.x, cell.y) + 0.5f + 0.3f * jitter) * c.spacing_m;
    float ground = field(p, 0.02f);
    float clearance = field.bank(p) - c.meadow_m;
    float size = smoothstep(0.0f, c.spacing_m, clearance) *
                 (1.0f - smoothstep(0.7f * c.treeline_m, c.treeline_m, ground - c.water_m));
    float species = landscape_random(cell, c.seed, 2u);
    float height = c.tree_m * size * (0.5f + 0.5f * landscape_random(cell, c.seed, 3u));
    float radius = c.spacing_m * (0.20f + 0.10f * species) * size;
    bool present = height > 0.05f && ground > c.water_m &&
                   landscape_random(cell, c.seed, 4u) < c.occupancy;
    return {float3(p.x, ground, p.y), height, radius, species, present};
}
