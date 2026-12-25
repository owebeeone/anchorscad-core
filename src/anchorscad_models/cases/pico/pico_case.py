'''
A snap together case for the Raspberry Pi Pico, Pico 2 and their W variants.

The board clips into the base and the lid snaps onto the base, so no screws are
needed. Set headroom to make the lid taller when something is to be fitted above
the board. The base and everything that holds the board stay the same.

The parts are separate shapes. To try another snap or board clip, subclass
PicoCaseBase or PicoCaseLid and replace the node that provides it.

Coordinates follow the board. The origin is the centre of its top face, which is
also the height where the lid meets the base. USB is at +X.
'''

import math

import anchorscad as ad

from anchorscad_models.basic.box_side_bevels import BoxSideBevels
from anchorscad_models.cases.pico.pico_outline import (
    PicoBoard, PicoHeaders, PicoOutline)
from anchorscad_models.fastners.cantilever_snap import (
    BoardClip, CantileverSnapArm, CantileverSnapCatch)


SIDES = (('left', ad.IDENTITY), ('right', ad.ROTZ_180))


@ad.datatree
class PicoCaseFrame(ad.CompositeShape):
    '''The sizes that the base and the lid have to agree on.'''
    outline_node: ad.Node=ad.ShapeNode(PicoOutline, prefix='outline_')

    headroom: float=ad.dtfield(
        6, 'Clear height above the board. Increase it for a taller lid (mm)')
    underside: float=ad.dtfield(4, 'Clear height below the board (mm)')
    wall: float=ad.dtfield(2, 'Thickness of the walls (mm)')
    floor: float=ad.dtfield(2, 'Thickness of the floor and the roof (mm)')
    end_gap: float=ad.dtfield(0.3, 'Gap at each end of the board (mm)')
    side_gap: float=ad.dtfield(
        2.0, 'Gap at each side of the board, room for the snaps (mm)')
    corner_radius: float=ad.dtfield(3, 'Radius of the vertical edges (mm)')
    edge_chamfer: float=ad.dtfield(0.8, 'Width of the chamfer on the outer rims (mm)')
    edge_angle: float=ad.dtfield(
        30, 'Slope of the chamfer from vertical, low enough to print without support (degrees)')
    epsilon: float=ad.dtfield(0.01, 'Overlap between joined shapes (mm)')
    fn: int=ad.dtfield(48, 'Number of facets in curves')

    snap_positions: tuple=ad.dtfield(
        (0,), 'Where the lid snaps are along each side, from the middle (mm)')

    outline: ad.Shape=ad.dtfield(
        self_default=lambda s: s.outline_node(), init=False, doc='The board and its access holes')

    def inner_size(self, height) -> tuple:
        x, y, _ = self.outline.board_size
        return (x + 2 * self.end_gap, y + 2 * self.side_gap, height)

    def outer_size(self, height) -> tuple:
        x, y, _ = self.inner_size(0)
        return (x + 2 * self.wall, y + 2 * self.wall, height)

    def edge_height(self) -> float:
        '''Height of the chamfer on the outer rims.'''
        return self.edge_chamfer / math.tan(math.radians(self.edge_angle))

    def inner_wall(self, side, x):
        '''The seam on the inner face of a long wall, +Y facing out.'''
        return side * ad.translate((x, self.inner_size(0)[1] / 2, 0))


@ad.shape
@ad.datatree
class PicoCaseBase(PicoCaseFrame):
    '''The lower half of the case. The Pico clips into this.'''
    clip_positions: tuple=ad.dtfield(
        (-15, 15), 'Where the board clips are along each side, from the middle (mm)')
    post_r: float=ad.dtfield(1.8, 'Radius of the posts under the mounting holes (mm)')
    pin_r: float=ad.dtfield(0.9, 'Radius of the pins in the mounting holes (mm)')

    clip_floor_depth: float=ad.dtfield(
        self_default=lambda s: s.underside + s.outline_board_size[2])
    clip_node: ad.Node=ad.ShapeNode(BoardClip, prefix='clip_')

    snap_wall: float=ad.dtfield(self_default=lambda s: s.wall)
    snap_catch_node: ad.Node=ad.ShapeNode(CantileverSnapCatch, prefix='snap_')

    EXAMPLE_SHAPE_ARGS=ad.args()
    EXAMPLE_ANCHORS=()

    def build(self) -> ad.Maker:
        _, board_y, board_z = self.outline.board_size
        depth = self.underside + board_z
        height = depth + self.floor
        c = self.edge_chamfer
        profile = (ad.PathBuilder().move((-c, 0)).line((0, self.edge_height()), 'chamfer')
                   .line((0, height), 'side').build())

        # Cuts the opening and the plug recess for the USB socket.
        maker = self.outline.hole('outline').at()
        shell = BoxSideBevels(
            self.outer_size(height), self.corner_radius, fn=self.fn, profile=profile)
        maker.add_at(shell.solid('shell').at('face_centre', 'top'))
        cavity = BoxSideBevels(
            self.inner_size(depth + self.epsilon),
            max(self.corner_radius - self.wall, 0), fn=self.fn)
        maker.add_at(cavity.hole('cavity').at('face_centre', 'top'),
                     post=ad.tranZ(self.epsilon))

        for name, side in SIDES:
            for i, x in enumerate(self.snap_positions):
                maker.add_at(
                    self.snap_catch_node().hole(('snap_catch', name, i)).at('seam'),
                    post=self.inner_wall(side, x))

        maker = maker.solid('box').at()

        post = ad.Cylinder(r=self.post_r, h=self.underside + self.epsilon, fn=self.fn)
        pin = ad.Cone(h=board_z * 0.8 + self.epsilon, r_base=self.pin_r,
                      r_top=self.pin_r * 0.8, fn=self.fn)
        for i in range(len(self.outline.HOLE_POSITIONS)):
            hole = self.hole_at(i)
            maker.add_at(post.solid(('post', i)).at('top'),
                         post=hole * ad.tranZ(-board_z))
            maker.add_at(pin.solid(('pin', i)).at('base'),
                         post=hole * ad.tranZ(-board_z - self.epsilon) * ad.ROTX_180)

        for name, side in SIDES:
            for i, x in enumerate(self.clip_positions):
                maker.add_at(
                    self.clip_node().composite(('clip', name, i)).at('board_edge'),
                    post=side * ad.translate((x, board_y / 2, 0)))
        return maker

    def hole_at(self, i):
        x, y = self.outline.HOLE_POSITIONS[i].p[:2]
        board_x, board_y, _ = self.outline.board_size
        return ad.translate((x - board_x / 2, y - board_y / 2, 0))


@ad.shape
@ad.datatree
class PicoCaseLid(PicoCaseFrame):
    '''The upper half of the case. Its height comes from headroom.'''
    bootsel_r: float=ad.dtfield(2, 'Radius of the hole above BOOTSEL, 0 for none (mm)')

    tongue_length: float=ad.dtfield(3.5, 'Length of the locating tongues (mm)')
    tongue_thickness: float=ad.dtfield(1.4, 'Thickness of the locating tongues (mm)')
    tongue_depth: float=ad.dtfield(2, 'How far the tongues go into the base (mm)')
    tongue_fit: float=ad.dtfield(0.2, 'Gap around the tongues (mm)')

    snap_roof_height: float=ad.dtfield(self_default=lambda s: s.headroom)
    snap_node: ad.Node=ad.ShapeNode(CantileverSnapArm, prefix='snap_')

    EXAMPLE_SHAPE_ARGS=ad.args()
    EXAMPLE_ANCHORS=()
    EXAMPLES_EXTENDED={
        'tall': ad.ExampleParams(shape_args=ad.args(headroom=20)),
    }

    def build(self) -> ad.Maker:
        h = self.headroom
        height = h + self.floor
        c = self.edge_chamfer
        profile = (ad.PathBuilder().move((0, 0)).line((0, height - self.edge_height()), 'side')
                   .line((-c, height), 'chamfer').build())

        # Cuts the opening and the plug recess for the USB socket.
        maker = self.outline.hole('outline').at()
        shell = BoxSideBevels(
            self.outer_size(height), self.corner_radius, fn=self.fn, profile=profile)
        maker.add_at(shell.solid('shell').at('face_centre', 'base', post=ad.ROTX_180))
        cavity = BoxSideBevels(
            self.inner_size(h + self.epsilon),
            max(self.corner_radius - self.wall, 0), fn=self.fn)
        maker.add_at(cavity.hole('cavity').at('face_centre', 'base', post=ad.ROTX_180),
                     post=ad.tranZ(-self.epsilon))
        if self.bootsel_r:
            access = ad.Cylinder(
                r=self.bootsel_r, h=self.floor + 2 * self.epsilon, fn=self.fn)
            button = self.outline.at('bootsel', 'centre').get_translation()
            maker.add_at(access.hole('bootsel_access').at('base'),
                         post=ad.translate((button.x, button.y, h - self.epsilon))
                              * ad.ROTX_180)
        maker = maker.solid('box').at()

        self.add_tongues(maker)
        for name, side in SIDES:
            for i, x in enumerate(self.snap_positions):
                maker.add_at(
                    self.snap_node().composite(('snap', name, i)).at('seam'),
                    post=self.inner_wall(side, x))
        return maker

    def add_tongues(self, maker):
        '''A column in each corner that drops into the base to line the lid up.'''
        x, y, _ = self.inner_size(0)
        fit = self.tongue_fit
        length, thickness = self.tongue_length, self.tongue_thickness
        tongue = BoxSideBevels(
            (length, thickness, self.tongue_depth + self.headroom + self.epsilon),
            thickness / 2 - self.epsilon, fn=self.fn)
        # Closes the gap to the lid's walls above the seam.
        web = ad.Box((length + fit, thickness / 2 + fit, self.headroom + self.epsilon))
        for i, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
            maker.add_at(
                tongue.solid(('tongue', i)).at('face_centre', 'top'),
                post=ad.translate((
                    sx * (x / 2 - fit - length / 2),
                    sy * (y / 2 - fit - thickness / 2),
                    self.headroom + self.epsilon)))
            maker.add_at(
                web.solid(('web', i)).at('face_centre', 'top'),
                post=ad.translate((
                    sx * (x / 2 - (length + fit) / 2 + self.epsilon),
                    sy * (y / 2 - (thickness / 2 + fit) / 2 + self.epsilon),
                    self.headroom + self.epsilon)))


@ad.shape
@ad.datatree
class PicoCase(ad.CompositeShape):
    '''Both halves of the case around a Pico.'''
    base_node: ad.Node=ad.ShapeNode(PicoCaseBase)
    lid_node: ad.Node=ad.ShapeNode(PicoCaseLid)
    board_node: ad.Node=ad.ShapeNode(PicoBoard, prefix='outline_')

    lift: float=ad.dtfield(0, 'How far the lid is lifted off the base (mm)')
    show_board: bool=ad.dtfield(True, 'Include the board')
    show_headers: bool=ad.dtfield(False, 'Include pin headers')
    headers_node: ad.Node=ad.ShapeNode(PicoHeaders, {'below': 'headers_below'}, expose_all=True)

    EXAMPLE_SHAPE_ARGS=ad.args()
    EXAMPLE_ANCHORS=()
    EXAMPLES_EXTENDED={
        'open': ad.ExampleParams(shape_args=ad.args(lift=20)),
        'tall': ad.ExampleParams(shape_args=ad.args(headroom=20)),
        'headers_above': ad.ExampleParams(
            shape_args=ad.args(show_headers=True, headroom=8.5, lift=20)),
        'headers_below': ad.ExampleParams(
            shape_args=ad.args(show_headers=True, headers_below=True, underside=8.5, lift=20)),
    }

    def build(self) -> ad.Maker:
        maker = self.base_node().solid('base').part(ad.Part('base')).colour('dimgray').at()
        maker.add_at(
            self.lid_node().solid('lid').part(ad.Part('lid')).colour('orange').at(),
            post=ad.tranZ(self.lift))
        if self.show_board:
            maker.add_at(self.board_node().solid('board').part(ad.Part('board'))
                         .colour('green').at())
        if self.show_headers:
            # Low priority so that the headers never cut the parts to print.
            maker.add_at(self.headers_node().solid('headers')
                         .part(ad.Part('headers', priority=1)).at())
        return maker


MAIN_DEFAULT=ad.ModuleDefault(all=True)

if __name__ == '__main__':
    ad.anchorscad_main()
