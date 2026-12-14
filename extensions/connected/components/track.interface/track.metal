// Action primitives for Director-scheduled tracks (aether.connected, world v1). Native.
// Absolute shutter seconds, metres, +y up, orthonormal Pose frames. tools/aetherlib.py mirrors every
// function here in its CPU reference (_Cpu); the composer emits each action with literal entry states.
Pose track_pose(float3 pos, float3 right, float3 up, float3 fwd) {
    Pose p;
    p.pos = pos;
    p.right = right;
    p.up = up;
    p.fwd = fwd;
    return p;
}
// Orthonormal frame at pos: fwd wins, up is the hint.
Pose track_frame(float3 pos, float3 fwd, float3 up) {
    Pose p;
    p.pos = pos;
    p.fwd = normalize(fwd);
    p.right = normalize(cross(up, p.fwd));
    p.up = cross(p.fwd, p.right);
    return p;
}
// Frames nlerp from a to b. ponytail: degenerate when the frames are opposed; slerp if a track needs a half turn.
Pose track_blend(Pose a, Pose b, float w, float3 pos) {
    return track_frame(pos, mix(a.fwd, b.fwd, w), mix(a.up, b.up, w));
}
Pose track_heading(float3 pos, float3 v) { return track_frame(pos, v, float3(0, 1, 0)); }
// A point fixed in p's frame, with p's orientation.
Pose track_at(Pose p, float3 local) {
    p.pos += p.right * local.x + p.up * local.y + p.fwd * local.z;
    return p;
}
float track_u(float s, float e, float t) { return clamp((t - s) / (e - s), 0., 1.); }
float track_smooth(float u) { return u * u * (3. - 2. * u); }
float3 track_hermite(float3 p0, float3 v0, float3 p1, float3 v1, float u, float D) {
    float u2 = u * u, u3 = u2 * u;
    return (2. * u3 - 3. * u2 + 1.) * p0 + (u3 - 2. * u2 + u) * D * v0 + (3. * u2 - 2. * u3) * p1 + (u3 - u2) * D * v1;
}
float3 track_hermite_velocity(float3 p0, float3 v0, float3 p1, float3 v1, float u, float D) {
    float u2 = u * u;
    return ((6. * u2 - 6. * u) * p0 + (3. * u2 - 4. * u + 1.) * D * v0 + (6. * u - 6. * u2) * p1 + (3. * u2 - 2. * u) * D * v1) / D;
}
// Leaves the entry pose with its velocity and meets the moving target exactly, matching its velocity, at u = 1.
Pose track_settle(Pose e, float3 ve, Pose target, float s, float end, float height, float t) {
    float u = track_u(s, end, t), D = end - s, u2 = u * u, u3 = u2 * u;
    float3 pos = (2. * u3 - 3. * u2 + 1.) * e.pos + (u3 - 2. * u2 + u) * D * ve + (3. * u2 - 2. * u3) * target.pos +
                 float3(0, height * sq(sin(PI * u)), 0);
    return track_blend(e, target, track_smooth(u), pos);
}
// Bends the entry path through target x, leaving along vx; then coasts.
Pose track_turn(Pose e, float3 ve, float3 x, float3 vx, float s, float end, float t) {
    if (t >= end)
        return track_heading(x + vx * (t - end), vx);
    float u = track_u(s, end, t), D = end - s;
    float3 pos = track_hermite(e.pos, ve, x, vx, u, D);
    float3 v = track_hermite_velocity(e.pos, ve, x, vx, u, D);
    if (dot(v, v) < 1.e-12)  // leaving rest: head for the exit direction
        v = vx;
    return track_blend(e, track_heading(pos, v), track_smooth(u), pos);
}
// A hop from the entry point that meets the surface point x at end.
Pose track_skip(Pose e, float3 x, float height, float s, float end, float t) {
    float u = track_u(s, end, t);
    e.pos = mix(e.pos, x, u) + float3(0, 4. * height * u * (1. - u), 0);
    return e;
}
// Straight motion at v from s, held after end.
Pose track_glide(Pose e, float3 v, float s, float end, float t) {
    e.pos += v * (clamp(t, s, end) - s);
    return e;
}
