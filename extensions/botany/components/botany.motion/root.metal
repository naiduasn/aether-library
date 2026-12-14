Pose botany_root_motion(constant BotanyRootControls& c, float t) {
    return scene_pose(c.root_m, float3(0, 0, 1), 0);
}
