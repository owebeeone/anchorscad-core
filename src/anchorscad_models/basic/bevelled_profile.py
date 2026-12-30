"""Reusable offset profile for extrusion ends.

Created on 27 Jan 2024
@author: gianni
"""

import math

import anchorscad as ad


@ad.datatree
class BevelledProfile:
    """Build an open (offset, height) path with independent end treatments.

    A zero radius leaves the end square. A chamfer uses a straight 45-degree
    cut. Otherwise the end rounds into the side, with an optional tangent
    straight segment at the specified angle from the end face.
    """

    h: float = ad.dtfield(1, doc='Overall height.')
    r_base: float = ad.dtfield(0, doc='Bottom radius or chamfer size.')
    r_top: float = ad.dtfield(0, doc='Top radius or chamfer size.')
    slope_top: float = ad.dtfield(0, doc='Top tangent angle in degrees.')
    slope_base: float = ad.dtfield(30, doc='Bottom tangent angle in degrees.')
    chamfer_top: bool = ad.dtfield(False, doc='Use a straight top chamfer.')
    chamfer_base: bool = ad.dtfield(False, doc='Use a straight bottom chamfer.')
    metadata: ad.ModelAttributes = ad.dtfield(None, doc='Line sampling settings.')
    metadata_arcs: ad.ModelAttributes = ad.dtfield(None, doc='Arc sampling settings.')

    def build(self) -> ad.Path:
        bottom, top = self.r_base, self.r_top
        if not math.isfinite(self.h) or self.h <= 0:
            raise ValueError('Height must be finite and positive')
        if not (bottom >= 0 and top >= 0 and bottom + top <= self.h):
            raise ValueError('Radii must be nonnegative and fit within the height')

        builder = ad.PathBuilder()
        if not bottom:
            builder.move((0, 0), name='base')
        elif self.chamfer_base:
            builder.move((-bottom, 0), name='base')
            builder.line((0, bottom), name='base_bevel', metadata=self.metadata)
        else:
            slope = self.slope_base
            builder.move((_end_offset(bottom, slope), 0), name='base')
            if slope:
                angle = math.radians(slope)
                builder.line((bottom * (math.sin(angle) - 1), bottom * (1 - math.cos(angle))),
                             name='base_bevel_line', metadata=self.metadata)
            builder.arc_centre_sweep((-bottom, bottom), 90 - slope,
                                     name='base_bevel', metadata=self.metadata_arcs)

        if bottom + top < self.h:
            builder.line((0, self.h - top), name='side', metadata=self.metadata)

        if top and self.chamfer_top:
            builder.line((-top, self.h), name='top_bevel', metadata=self.metadata)
        elif top:
            offset = _end_offset(top, self.slope_top)
            builder.arc_centre_sweep((-top, self.h - top), 90 - self.slope_top,
                                     name='top_bevel', metadata=self.metadata_arcs)
            if self.slope_top:
                builder.line((offset, self.h), name='top_bevel_line', metadata=self.metadata)
        return builder.build()


def _end_offset(radius, slope):
    """Intersect the arc tangent with the end face."""
    if not 0 <= slope < 90:
        raise ValueError('Rounded bevel slope must be in [0, 90) degrees')
    return radius * (math.tan(math.radians(slope) / 2) - 1)
