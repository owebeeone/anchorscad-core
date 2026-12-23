"""A factory controlling both layer geometry and sampling."""
from dataclasses import dataclass
from math import cos, pi, sin, tau

import anchorscad as ad


@dataclass
class RibbedTube(ad.PathFactory):
    extent: float
    ribs: int = 6

    def samples(self, attrs, *, twist=0, scale=(1, 1), slices=1):
        count = max(16 * self.ribs, attrs.fn or 0, slices)
        return (i / count for i in range(count + 1))

    def layer(self, r):
        radius = 10 + sin(tau * self.ribs * r)
        path = (ad.PathBuilder().move((36 + radius, 0))
                .arc_centre_sweep((36, 0), 180, name='top')
                .arc_centre_sweep((36, 0), 180, name='bottom').build())
        return self.extent * r, path

    def derivative(self, r, name, t):
        angle = (0 if name == 'top' else pi) + t * pi
        dradius = tau * self.ribs * cos(tau * self.ribs * r)
        return dradius * cos(angle), dradius * sin(angle), self.extent


part = ad.LinearExtrude(RibbedTube(80), twist=90, scale=(1.2, .8), slices=120)
torus = ad.RotateExtrude(RibbedTube(360, ribs=24), path_fn=32)
