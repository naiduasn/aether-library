// Host snippets compiled by check.py, excluded from component sources.
// The Last Firefly: accept an emitter anchor only on the open, dry shelf.
bool meadow_anchor(float2 xz, float lift_m, thread float3& anchor) {
    LandscapeField f{meadow_valley};
    float y = f(xz, 0.02f);
    if (y <= meadow_valley.water_m || f.bank(xz) > meadow_valley.meadow_m)
        return false;
    anchor = float3(xz.x, y + lift_m, xz.y);
    return true;
}

// One Wish: query the weather between an observer and a seed (or closer opaque hit).
// One sample demonstrates the interface only. The host chooses its integration rule.
float ridge_midpoint(float3 eye, float3 direction, float limit_m, float seconds,
                     float2 steady_mps, float footprint_m) {
    float2 span = landscape_interval(cloud_ridge, eye, direction, limit_m);
    if (span.y <= span.x) return 0.0f;
    float3 point = eye + direction * (0.5f * (span.x + span.y));
    return landscape_cloud(cloud_ridge, point, seconds, steady_mps, footprint_m);
}
