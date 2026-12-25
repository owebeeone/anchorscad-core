'''
Snap fasteners made of a springy arm on one part and a slot or edge on the other.

All of these share a frame so one can be swapped for another: X runs along the
seam, +Y points out through the wall and +Z points towards the part carrying
the arm. The 'seam' anchor is on the inner face of the wall at the height where
the two parts meet.
'''

import math

import anchorscad as ad


# Takes a path drawn in (outward, up) coordinates to the snap frame.
PROFILE_TO_SNAP = ad.ROTZ_90 * ad.ROTX_90


def cantilever_strain(thickness, deflection, length):
    '''Peak strain at the root of a uniform cantilever deflected at its tip.'''
    return 1.5 * thickness * deflection / length ** 2


class SeamAnchor:
    '''Provides the shared frame. The first shape must be a cage named 'seam_cage'.'''

    @ad.anchor('The inner face of the wall at the seam.')
    def seam(self):
        return self.maker.at('seam_cage', 'centre')

    def seam_cage(self, width) -> ad.Maker:
        return ad.Box((width, 0.1, 0.1)).cage('seam_cage').at('centre')


@ad.shape
@ad.datatree
class CantileverSnapArm(SeamAnchor, ad.CompositeShape):
    '''
    An arm that hangs from a lid, just inside the wall of the base, and hooks
    into a CantileverSnapCatch.

    Use this as a composite. The arm is solid and the relief is a hole that
    thins the lid's wall so that the arm is free to bend along its length.
    '''
    width: float=ad.dtfield(10, 'Width of the arm (mm)')
    thickness: float=ad.dtfield(1.0, 'Thickness of the arm (mm)')
    engagement: float=ad.dtfield(0.5, 'How far the hook reaches into the wall (mm)')
    fit: float=ad.dtfield(0.2, 'Gap between the arm and the wall (mm)')
    catch_depth: float=ad.dtfield(
        2.5, 'Seam to where the catching face of the hook crosses the wall (mm)')
    catch_angle: float=ad.dtfield(
        60, 'Hook catch slope from vertical (degrees)')
    hook_height: float=ad.dtfield(2.2, 'Height of the hook including lead-in (mm)')
    roof_height: float=ad.dtfield(6, 'Seam to the underside of the lid roof (mm)')
    max_length: float=ad.dtfield(12, 'Limit on the length of arm that bends (mm)')
    relief: float=ad.dtfield(0.4, 'Depth cut from the lid wall behind the arm (mm)')
    relief_margin: float=ad.dtfield(0.4, 'Extra relief at each side of the arm (mm)')
    root_radius: float=ad.dtfield(0.8, 'Fillet where the arm meets the roof (mm)')
    epsilon: float=ad.dtfield(0.01, 'Overlap between joined shapes (mm)')
    fn: int=ad.dtfield(32, 'Number of facets in curves')

    length: float=ad.dtfield(
        self_default=lambda s: min(s.max_length, s.roof_height + s.catch_depth),
        doc='Length of arm that bends (mm)')
    root_height: float=ad.dtfield(
        self_default=lambda s: s.length - s.catch_depth,
        doc='Seam to the root of the arm (mm)')

    EXAMPLE_SHAPE_ARGS=ad.args()
    EXAMPLE_ANCHORS=(ad.surface_args('seam'),)

    @property
    def strain(self):
        '''Peak strain while the hook is passing the wall.'''
        return cantilever_strain(self.thickness, self.engagement, self.length)

    def arm_path(self) -> ad.Path:
        outer = -self.fit
        inner = outer - self.thickness
        slope = math.tan(math.radians(self.catch_angle))
        catch = self.fit / slope - self.catch_depth
        hook = -self.engagement / slope - self.catch_depth
        tip = -self.catch_depth - self.hook_height
        root = self.root_height
        top = self.roof_height + self.epsilon
        r = self.root_radius
        lead_in = hook - 0.1
        # Keep a flat tip even when the lead-in would reach the inner face.
        nose = max(inner + self.thickness / 3, self.engagement - (lead_in - tip) * slope)
        return (ad.PathBuilder()
            .move((inner, tip))
            .line((nose, tip), 'tip')
            .line((self.engagement, lead_in), 'lead_in')
            .line((self.engagement, hook), 'hook')
            .line((outer, catch), 'catch')
            .line((outer, root), 'outer')
            .line((self.epsilon, root), 'root')
            .line((self.epsilon, top), 'wall')
            .line((inner - r, top), 'roof')
            .line((inner - r, self.roof_height), 'fillet_edge')
            .arc_centre_sweep((inner - r, self.roof_height - r), -90, name='fillet')
            .line((inner, tip), 'inner')
            .build())

    def build(self) -> ad.Maker:
        maker = self.seam_cage(self.width)
        arm = ad.LinearExtrude(self.arm_path(), h=self.width, fn=self.fn)
        maker.add_at(
            arm.solid('arm').at(),
            'centre', post=ad.tranX(-self.width / 2) * PROFILE_TO_SNAP)

        depth = self.relief + self.fit / 2
        height = self.root_height + 1
        relief = ad.Box((self.width + 2 * self.relief_margin, depth, height))
        maker.add_at(
            relief.hole('relief').at('centre'),
            'centre',
            post=ad.translate((
                0, self.relief - depth / 2, self.root_height - height / 2)))
        return maker


@ad.shape
@ad.datatree
class CantileverSnapCatch(SeamAnchor, ad.CompositeShape):
    '''
    The slot a CantileverSnapArm hooks into. Use this as a hole in the base.
    It goes right through the wall so pressing on the hook releases the lid.
    '''
    width: float=ad.dtfield(10, 'Width of the arm (mm)')
    side_fit: float=ad.dtfield(0.25, 'Gap at each side of the hook (mm)')
    catch_depth: float=ad.dtfield(2.5, 'Seam to the catching face of the hook (mm)')
    catch_play: float=ad.dtfield(0.1, 'Gap above the hook (mm)')
    hook_height: float=ad.dtfield(2.2, 'Height of the hook including lead-in (mm)')
    wall: float=ad.dtfield(2, 'Thickness of the wall (mm)')
    epsilon: float=ad.dtfield(0.01, 'Overlap between joined shapes (mm)')

    EXAMPLE_SHAPE_ARGS=ad.args()
    EXAMPLE_ANCHORS=(ad.surface_args('seam'),)

    def build(self) -> ad.Maker:
        maker = self.seam_cage(self.width)
        height = self.hook_height
        slot = ad.Box((
            self.width + 2 * self.side_fit,
            self.wall + 2 * self.epsilon,
            height))
        maker.add_at(
            slot.solid('slot').at('centre'),
            'centre',
            post=ad.translate((
                0, self.wall / 2, self.catch_play - self.catch_depth - height / 2)))
        return maker


@ad.shape
@ad.datatree
class BoardClip(ad.CompositeShape):
    '''
    An arm that rises from a floor and hooks over the edge of a circuit board.

    Use this as a composite. The arm is solid and the slots at each side of it
    are holes that start the arm below the floor to make it longer.
    The frame has X along the edge of the board, +Y away from the board and
    the origin on the board's top edge.
    '''
    width: float=ad.dtfield(6, 'Width of the clip (mm)')
    thickness: float=ad.dtfield(0.9, 'Thickness of the arm (mm)')
    overlap: float=ad.dtfield(0.25, 'How far the hook reaches over the board (mm)')
    catch_angle: float=ad.dtfield(
        60, 'Slope under the hook from vertical (degrees)')
    fit: float=ad.dtfield(0.1, 'Gap between the board edge and the arm (mm)')
    play: float=ad.dtfield(0.05, 'Gap between the edge of the board and the hook (mm)')
    floor_depth: float=ad.dtfield(5, 'Top of the board to the floor (mm)')
    slot_depth: float=ad.dtfield(1.0, 'How far the slots go into the floor (mm)')
    slot_width: float=ad.dtfield(0.9, 'Width of the slot at each side of the arm (mm)')
    hook_height: float=ad.dtfield(1.8, 'Height of the hook (mm)')
    epsilon: float=ad.dtfield(0.01, 'Overlap between joined shapes (mm)')

    length: float=ad.dtfield(
        self_default=lambda s: s.floor_depth + s.slot_depth,
        doc='Length of arm that bends (mm)')

    EXAMPLE_SHAPE_ARGS=ad.args()
    EXAMPLE_ANCHORS=(ad.surface_args('board_edge'),)

    @property
    def strain(self):
        '''Peak strain while the board is passing the hook.'''
        return cantilever_strain(self.thickness, self.overlap, self.length)

    def arm_path(self) -> ad.Path:
        inner = self.fit
        outer = inner + self.thickness
        foot = -self.length - self.epsilon
        # The slope passes just above the edge of the board.
        slope = math.tan(math.radians(self.catch_angle))
        catch = self.play - inner / slope
        tip = self.play + self.overlap / slope
        return (ad.PathBuilder()
            .move((inner, foot))
            .line((outer, foot), 'foot')
            .line((outer, self.play + self.hook_height), 'outer')
            .line((inner + self.thickness / 3, self.play + self.hook_height), 'top')
            .line((-self.overlap, tip + 0.2), 'lead_in')
            .line((-self.overlap, tip), 'hook')
            .line((inner, catch), 'catch')
            .line((inner, foot), 'inner')
            .build())

    def build(self) -> ad.Maker:
        maker = ad.Box((self.width, 0.1, 0.1)).cage('edge_cage').at('centre')
        arm = ad.LinearExtrude(self.arm_path(), h=self.width)
        maker.add_at(
            arm.solid('arm').at(),
            'centre', post=ad.tranX(-self.width / 2) * PROFILE_TO_SNAP)

        slot = ad.Box((self.width, self.slot_width, self.slot_depth + self.epsilon))
        z = -self.length + (self.slot_depth + self.epsilon) / 2
        inner = self.fit - self.slot_width / 2
        outer = self.fit + self.thickness + self.slot_width / 2
        for name, y in (('inner', inner), ('outer', outer)):
            maker.add_at(
                slot.hole(('slot', name)).at('centre'),
                'centre', post=ad.translate((0, y, z)))
        return maker

    @ad.anchor('The top edge of the board.')
    def board_edge(self):
        return self.maker.at('edge_cage', 'centre')


MAIN_DEFAULT=ad.ModuleDefault(all=True)

if __name__ == '__main__':
    ad.anchorscad_main()
