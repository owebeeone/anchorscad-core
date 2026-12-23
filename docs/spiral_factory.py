"""A ribbed torus with a 24-turn spiral and two moving creases."""

from dataclasses import dataclass
from functools import lru_cache
from math import hypot, tau
import numpy as np

import anchorscad as ad


@dataclass(frozen=True)
class RoundSpiralFactory(ad.PathFactory):
    major: float = 300
    tube: float = 50
    bump: float = 10
    rib: float = 5
    turns: int = 24
    ribs: int = 12
    steps: int = 144
    facets: int = 33

    def samples(self, attrs, *, twist=0, scale=(1, 1), slices=1):
        n = self.steps * self.turns
        return (i / n for i in range(n + 1))

    def cut(self, theta, u, radius):
        # Point of the normal circle at angle u, expressed in the cylindrical
        # frame of the bead centre. Solve the azimuth for the requested slice.
        d = hypot(radius, self.bump)
        k = self.turns
        a, b = d + self.bump * np.cos(u), self.bump * np.sin(u)
        phi = theta
        for _ in range(20):
            c, s = np.cos(k * phi), np.sin(k * phi)
            rho = self.major + d * c
            length = np.hypot(rho, k * d)
            radial = self.major + a * c - b * s * rho / length
            along = -b * k * d / length
            error = phi + np.arctan2(along, radial) - theta
            if np.max(np.abs(error)) < 1e-13:
                break
            phi = phi - error
        if np.max(np.abs(error)) > 1e-10:
            raise ValueError("Azimuth inversion failed")
        return np.stack(
            [np.hypot(radial, along), a * s + b * c * rho / length], axis=-1
        )

    @lru_cache(maxsize=512)
    def section(self, phase, rib_phase):
        # Intersect the swept bead with the torus on both sides, then keep the outside arc.
        theta = phase / self.turns
        # Approximate the normal bead section at the
        # local tube radius and keep a roughly constant arc edge length.
        radius = self.tube + self.rib * np.sin(rib_phase)
        count = round(72 * radius / self.tube)
        lo = np.zeros(2)
        hi = np.full(2, np.pi)
        signs = np.array([-1, 1])
        centre = np.array([self.major, 0])
        for _ in range(36):
            mid = (lo + hi) / 2
            p = self.cut(theta, signs * mid, radius)
            outside = np.linalg.norm(p - centre, axis=1) > radius
            lo, hi = np.where(outside, mid, lo), np.where(outside, hi, mid)
        u = np.linspace(-lo[0], lo[1], self.facets + 1)
        bead = self.cut(theta, u, radius)
        ends = bead[[0, -1]] - centre
        angles = np.arctan2(ends[:, 1], ends[:, 0])
        sweep = np.degrees((angles[0] - angles[1]) % tau)
        path = (
            ad.PathBuilder()
            .move(bead[-1])
            .arc_centre_sweep(
                centre, sweep, name="tube", metadata=ad.EMPTY_ATTRS.with_fn(count)
            )
        )
        for j, point in enumerate(bead[1:]):
            path.line(point, name="crest" if j == self.facets // 2 else ("bead", j))
        return path.build()

    def layer(self, r):
        phase = tau * (round(self.turns * r, 12) % 1)
        rib_phase = tau * (round(self.ribs * r, 12) % 1)
        return 360 * r, self.section(phase, rib_phase)

    def boundaries(self, r):
        return {"left": ("tube", 0), "right": ("tube", 1)}

    def derivative(self, r, name, t):
        # Differentiate the actual slice curves, periodic across the seam.
        step = 1e-7

        def point(u):
            return self.layer(u % 1)[1].get_node(name).base_position(t)

        dx, dy = (point(r + step) - point(r - step)) / (2 * step)
        return dx, dy, 360


class RibbedSpiral(ad.RotateExtrude):
    EXAMPLE_SHAPE_ARGS = ad.args(RoundSpiralFactory())
    EXAMPLE_ANCHORS = tuple(
        ad.surface_args("crest", 0.5, r=r) for r in (0.83, 0.836, 0.842, 0.848)
    )
    EXAMPLES_EXTENDED = {}
