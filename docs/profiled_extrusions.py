"""Two examples of offset profiles for linear and rotational extrusion."""
from math import radians, sin

import anchorscad as ad


def rounded_box():
    """The 44-point outline contracts to four corners at each end."""
    outline = (ad.PathBuilder().move((36, 14))
               .arc_centre_sweep((25, 14), 90).line((-25, 25))
               .arc_centre_sweep((-25, 14), 90).line((-36, -14))
               .arc_centre_sweep((-25, -14), 90).line((25, -25))
               .arc_centre_sweep((25, -14), 90).line((36, 14)).build())
    profile = (ad.PathBuilder().move((-11, 0))
               .arc_centre_sweep((-11, 11), 90).line((0, 29))
               .arc_centre_sweep((-11, 29), 90).build())
    return ad.LinearExtrude(outline, profile=profile, path_fn=10, profile_fn=9)


def ribbed_torus():
    """Sample each of 24 ribs 24 times around a 36 mm major radius."""
    circle = (ad.PathBuilder().move((46, 0))
              .arc_centre_sweep((36, 0), 180)
              .arc_centre_sweep((36, 0), 180).build())
    profile = ad.PathBuilder().move((0, 0))
    ribs = 24
    samples = ribs * 24
    for i in range(1, samples + 1):
        angle = i * 360 / samples
        profile.line((sin(ribs * radians(angle)), angle))
    return ad.RotateExtrude(circle, path_fn=32, profile=profile.build())
