"""Bevel profile builder and example for LinearExtrude.

Created on 27 Jan 2024

@author: gianni
"""

import anchorscad.core as core
from datatrees import datatree, dtfield
from anchorscad.extrude import LinearExtrude, Path, PathBuilder
import anchorscad_lib.linear as l

import numpy as np


class OffsetProfile:
    '''A Path builder for an offset profile.'''
    
    def build(self) -> Path:
        raise NotImplementedError("Override in subclass.")


@datatree
class BevelledProfile(OffsetProfile):
    '''Offset profile for bevelled extrusions.'''
    h: float = dtfield(1, doc='The overall height of extrusion.')
    r_base: float = dtfield(0, doc='The radius of the base bevel.')
    r_top: float = dtfield(0, doc='The radius of the top bevel.')
    slope_top: float = dtfield(0, doc='The slope of the top bevel in degrees.')
    slope_base: float = dtfield(30, doc='The base arc secant slope in degrees.')
    chamfer_top: float = dtfield(False, doc='The chamfer of the top bevel.')
    chamfer_base: float = dtfield(False, doc='The chamfer of the base bevel.')
    metadata: core.ModelAttributes = dtfield(None, doc='The metadata to use for the extrusions.')
    metadata_arcs: core.ModelAttributes = dtfield(None, doc='The metadata to use for the arcs.')
    
    def build(self) -> Path:
        if self.r_top < 0:
            raise ValueError(f'The top radius (r_top={self.r_top}) cannot be negative.')
        if self.r_base < 0:
            raise ValueError(f'The base radius (r_base={self.r_base}) cannot be negative.')
        straight_edge = self.h - self.r_base - self.r_top
        if straight_edge < 0:
            raise ValueError(f'The sum of the base and top (sum={self.r_top + self.r_base})'
                             + f'radius cannot be greater than the height (h={self.h}).')
        
        builder = PathBuilder()
        if self.r_base > 0:
            if self.chamfer_base:
                builder.move((-self.r_base, 0), name='base', direction=(-1, 1))
                builder.line((0, self.r_base), name='base_bevel', metadata=self.metadata)
            else:
                sinr = l.clean(np.sin(np.radians(self.slope_base)))
                cosr = l.clean(np.cos(np.radians(self.slope_base)))
                line_to = (-(1 - sinr) * self.r_base,
                           (1 - cosr) * self.r_base)
                if sinr == 0:
                    line_from = (-self.r_base, 0)
                    direction = (-1, 0)
                else:
                    line_from = (-(line_to[0] + line_to[1] * (cosr / sinr)), 0)
                    direction = (-(line_to[0] - line_from[0]), line_to[1] - line_from[1])
                direction = np.array(direction)
                builder.move(line_from, 'base', direction=direction)
                builder.line(line_to, 'base_bevel_line', metadata=self.metadata, 
                             direction_override=direction)
                builder.arc_tangent_point(
                    (0, self.r_base), name='base_bevel', direction=direction, metadata=self.metadata_arcs)
        
        builder.line((0, self.h - self.r_top), name='side', metadata=self.metadata)
        
        if self.r_top > 0:
            if self.chamfer_top:
                builder.line((-self.r_top, self.h), name='top_bevel', metadata=self.metadata)
            else:
                arc_to = (-(1 - np.sin(np.radians(self.slope_top))) * self.r_top,
                            self.h - (1 - np.cos(np.radians(self.slope_top))) * self.r_top)
                builder.arc_tangent_point(arc_to, name='top_bevel', metadata=self.metadata_arcs)
                builder.line((-self.r_top, self.h), 'top_bevel_line', metadata=self.metadata)
        
        return builder.build()


@core.shape
@datatree
class BevelProfileShapeTest(core.CompositeShape):
    path_builder_node: core.Node = dtfield(
        core.ShapeNode(BevelledProfile),
        doc='The path builder for the extrusion profile.')
    path: Path = dtfield(self_default=lambda s: s.path_builder_node().build(), 
                         doc='The path to extrude.')
    extrude_node: core.Node = dtfield(
        core.ShapeNode(LinearExtrude))
    
    EXAMPLE_SHAPE_ARGS=core.args(
        h=100,
        r_top=10,
        r_base=20,
        slope_base=25,
        chamfer_top=False,
        chamfer_base=True,
        use_polyhedrons=False
        )
    
    def build(self) -> core.Maker:
        shape = self.extrude_node()
        maker = shape.solid('test').at()
        return maker


# Uncomment the line below to default to writing OpenSCAD files
# when anchorscad_main is run with no --write or --no-write options.
MAIN_DEFAULT=core.ModuleDefault(all=True)

if __name__ == "__main__":
    core.anchorscad_main(False)
    
