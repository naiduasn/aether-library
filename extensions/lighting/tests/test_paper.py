"""CPU regression for folded paper through the generated camera and lake mirror."""
import sys
import unittest

if __package__:
    from .test_rays import HERE, run_probe
else:
    from test_rays import HERE, run_probe


def paper_scene():
    def instance(name, component, *, attach=None, **controls):
        result = dict(id=name, component=f"{component}@0.1.0", controls=controls)
        if attach is not None:
            result["attach"] = attach
        return result

    return dict(
        format="aether.project/0.1",
        title="Folded paper rays",
        duration_s=12,
        extensions=["aether.connected@0.1.0", "aether.lighting@0.1.0"],
        instances=[
            instance("sun", "sunlight.light"),
            instance("lake", "lake.surface", wave_height_m=0, glitter=0, foam=0, level_m=0),
            instance("camera", "camera.rig", distance_m=3, height_m=.9, yaw_rad=0, frame_y=0, sway_rad=0),
            instance("perch", "rest.motion", position_m=[-3, 1.2, 2.7], heading_rad=-.17),
            instance("mirror_perch", "rest.motion", position_m=[1.8, 1.1, 2.4], heading_rad=.13, roll_rad=.11),
            instance("paper", "paper.material"),
            instance("mirror_paper", "paper.material", tint=[.4, .8, .6]),
            # Keep the chosen outer-fold samples clear of time-varying foil and seams.
            instance("glider", "glider.shape", attach=dict(motion="perch", material="paper"),
                     scale_m=1.6, flutter=0, markings=0),
            instance("mirror_glider", "glider.shape", attach=dict(motion="mirror_perch", material="mirror_paper"),
                     scale_m=1.8, flutter=0, markings=0),
            instance("fill", "skyfill.illumination", contact=0, local_gain=0, reflection=1,
                     ramp_start_s=2, ramp_end_s=8, sky_from=[3, 0, .5], sky_to=[0, 3, 1.5]),
        ],
    )


class Paper(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "darwin", "Apple SIMD headers required")
    def test_camera_and_mirror_paper(self):
        run_probe((HERE / "paper_probe.cpp").read_text(), paper_scene())
