'''
The Raspberry Pi Pico board, for designing things that fit around it.

Dimensions are from Figure 3 of the Pico (Rev3), Pico 2 and Pico 2 W
datasheets, which agree on everything modelled here. The components are those of
the Pico (Rev3), with positions scaled from the same drawing. Component heights are not in the datasheets and
are nominal.

The board lies along X with the USB connector at +X. The origin is the centre
of the board's top face.
'''

import anchorscad as ad

import anchorscad_models.cases.outline_tools as ot
from anchorscad_models.components.header.header import Header


USB_OVERHANG = 1.3

# The socket itself.
PICO_USB = ot.ShapeFactory(
    ad.Box, ad.args([8.0, 6.3, 2.8]),
    [0, USB_OVERHANG, 0],
    ot.BOX_ANCHOR,
    ot.OBOX_ANCHOR,
    ot.no_op,
    'silver')

# The socket with 0.4mm of clearance so that a lid can slide down over it, and
# an 'outer' recess for the body of the plug.
PICO_USB_ACCESS = ot.ShapeFactory(
    ad.Box, ad.args([8.8, 6.3, 3.6]),
    [0, USB_OVERHANG, -0.4],
    ot.BOX_ANCHOR,
    ot.OBOX_ANCHOR,
    ot.box_expander([3.2, 0, 3.9]))

PICO_BOOTSEL = ot.ShapeFactory(
    ad.Box, ad.args([4.4, 3.4, 2.0]),
    [0, 0, 0],
    ad.args('face_centre', 1),
    ot.IBOX_ANCHOR,
    ot.no_op,
    'white')


@ad.shape
@ad.datatree(chain_post_init=True)
class PicoOutline(ot.BaseOutline):
    '''
    Raspberry Pi Pico, Pico 2 and Pico 2 W without headers, to cut from a case.
    This includes the access hole for the USB plug. See PicoBoard for the board.
    '''
    board_size: tuple=ad.dtfield((51, 21, 1), 'The board size in mm')
    bevel_radius: float=ad.dtfield(0.5, 'Radius of the board corners')

    HOLE_POSITIONS=tuple(
        ot.OutlineHolePos(
            ot.OutlineHoleSpec(2.1 / 2, 3.8 / 2, ad.surface_args('face_corner', 4, 0)),
            pos)
        for pos in ((2, 4.8), (2, 16.2), (49, 4.8), (49, 16.2)))

    USB_ACCESS=ot.OutlineLayout(ad.surface_args('face_corner', 4, 1), (
        ('usb', PICO_USB_ACCESS, ad.tranX(21 / 2)),
        ))

    # 12mm from the USB edge and 7mm from the edge with pins 1 to 20.
    TOP_ACCESS=ot.OutlineLayout(ad.surface_args('face_corner', 4, 0), (
        ('bootsel', PICO_BOOTSEL, ad.translate((51 - 12, 21 - 7, 0))),
        ))

    ALL_ACCESS_ITEMS=(USB_ACCESS, TOP_ACCESS)

    EXAMPLE_SHAPE_ARGS=ad.args(fn=32)


GROUND = 'GND'
# The names of pins 1 to 43.
PICO_PIN_NAMES = (
    'GP0', 'GP1', GROUND, 'GP2', 'GP3', 'GP4', 'GP5', GROUND, 'GP6', 'GP7',
    'GP8', 'GP9', GROUND, 'GP10', 'GP11', 'GP12', 'GP13', GROUND, 'GP14', 'GP15',
    'GP16', 'GP17', GROUND, 'GP18', 'GP19', 'GP20', 'GP21', GROUND, 'GP22', 'RUN',
    'GP26', 'GP27', 'AGND', 'GP28', 'ADC_VREF', '3V3', '3V3_EN', GROUND, 'VSYS', 'VBUS',
    'SWCLK', GROUND, 'SWDIO')

PICO_PIN_KINDS = {
    GROUND: 'ground', 'AGND': 'ground', 'RUN': 'control', '3V3_EN': 'control', 'ADC_VREF': 'power',
    '3V3': 'power', 'VSYS': 'power', 'VBUS': 'power', 'SWCLK': 'debug', 'SWDIO': 'debug'}

# What the components of a PicoBoard are, and what they are for.
PICO_ONTOLOGY = ad.Ontology(
    tuple((f'pin/{number}', kind)
          for number, name in enumerate(PICO_PIN_NAMES, 1)
          for kind in ('pin', PICO_PIN_KINDS.get(name, 'gpio')))
    + (('rp2040', 'chip'), ('flash', 'chip'), ('flash', 'memory'),
       ('regulator', 'chip'), ('regulator', 'power supply'),
       ('inductor', 'power supply'), ('diode', 'power supply'),
       ('input_capacitor', 'capacitor'), ('input_capacitor', 'power supply'),
       ('output_capacitor', 'capacitor'), ('output_capacitor', 'power supply'),
       ('crystal', 'clock'), ('usb', 'connector'), ('bootsel', 'button'), ('led', 'indicator')))


@ad.shape
@ad.datatree(chain_post_init=True)
class PicoBoard(PicoOutline):
    '''
    The board at its real size, to show in a case or check the fit.

    The holes for header pins are named ('pin', 1) to ('pin', 40), numbered as in
    the datasheet. ('pin', 41) to ('pin', 43) are SWCLK, GND and SWDIO.

    With label_components, exported 3MF and GLB files identify each component and
    pin. A labelled board can't be part of another component.
    '''
    pin_pitch: float=ad.dtfield(2.54, 'Distance between pins (mm)')
    pin_r: float=ad.dtfield(0.5, 'Radius of the pin holes (mm)')
    pin_inset: float=ad.dtfield(1.61, 'Board edge to the centre of the pin holes (mm)')
    debug_inset: float=ad.dtfield(1.6, 'Board edge to the debug pin holes (mm)')
    pad_width: float=ad.dtfield(1.6, 'Width of the pads (mm)')
    pad_height: float=ad.dtfield(0.03, 'How far the pads stand off the board (mm)')
    pin_fn: int=ad.dtfield(24, 'Number of facets in the pin holes')

    label_components: bool=ad.dtfield(False, 'Give each component and pin its own label and material')

    # The material that each colour stands for, when labelled.
    MATERIALS={
        'gold': ad.Material('gold', priority=6),  # The board gives way to its pads.
        'silver': ad.Material('metal'),
        'dimgray': ad.Material('black plastic'),
        'white': ad.Material('white plastic'),
        'tan': ad.Material('ceramic')}

    # The ground pads have square ends.
    GROUND_PINS=(3, 8, 13, 18, 23, 28, 33, 38, 42)

    # Name, centre, size and colour.
    COMPONENTS=(
        ('rp2040', (-0.5, 0), (7, 7, 0.9), 'dimgray'),
        ('flash', (6.4, 3.8), (3, 2.1, 0.6), 'dimgray'),
        ('crystal', (-9.05, 2.3), (2.4, 3.2, 0.8), 'silver'),
        ('regulator', (14.6, -2.9), (2.5, 2.5, 0.9), 'dimgray'),
        ('inductor', (14.6, -6), (2.5, 2, 1), 'dimgray'),
        ('diode', (18.9, -6), (2.9, 2, 1), 'dimgray'),
        ('input_capacitor', (17.1, -2.9), (1.2, 2, 1), 'tan'),
        ('output_capacitor', (12.1, -2.9), (1.2, 2, 1), 'tan'),
        ('led', (20.75, 5.7), (0.8, 1.6, 0.6), 'white'),
    )

    USB_ACCESS=ot.OutlineLayout(ad.surface_args('face_corner', 4, 1), (
        ('usb', PICO_USB, ad.tranX(21 / 2)),
        ))

    ALL_ACCESS_ITEMS=(USB_ACCESS, PicoOutline.TOP_ACCESS)

    EXAMPLES_EXTENDED={
        'components': ad.ExampleParams(
            shape_args=ad.args(fn=32, label_components=True),
            ontology=PICO_ONTOLOGY)}

    def finish(self, name, shape):
        if name == 'board':
            return self.labelled(ad.Component('board', 'Board'), 'green', shape)
        colours = {item: model.colour for layout in self.ALL_ACCESS_ITEMS
                   for item, model, _ in layout.accessor_specs}
        return self.labelled(ad.Component(name, name.upper()), colours[name], shape)

    def labelled(self, component, colour, shape):
        if not self.label_components:
            return shape
        material = self.MATERIALS.get(colour, ad.Material('board'))
        return shape.colour(colour).material(material).component(component)

    def build(self) -> ad.Maker:
        maker = super().build()
        for name, (x, y), size, colour in self.COMPONENTS:
            maker.add_at(
                self.labelled(ad.Component(name, name.replace('_', ' ')), colour,
                              ad.Box(size).solid(name).colour(colour))
                    .at('face_centre', 'base', post=ad.ROTX_180),
                post=ad.translate((x, y, 0)))
        for number in range(1, 44):
            self.add_pin(maker, number)
        return maker

    def pin_at(self, number) -> ad.GMatrix:
        '''The centre of a pin hole on top of the board, +Y towards the board's edge.'''
        x, y, _ = self.board_size
        if number > 40:
            return ad.translate(
                (self.debug_inset - x / 2, (42 - number) * self.pin_pitch, 0)) * ad.ROTZ_90
        # Pins 1 to 20 run away from the USB socket and 21 to 40 run back to it.
        along = (10.5 - number if number <= 20 else number - 30.5) * self.pin_pitch
        side = 1 if number <= 20 else -1
        return ad.translate((along, side * (y / 2 - self.pin_inset), 0)) * (
            ad.IDENTITY if number <= 20 else ad.ROTZ_180)

    def add_pin(self, maker, number):
        '''A plated hole, with a half hole at the edge of the board and a pad joining them.'''
        inset = self.debug_inset if number > 40 else self.pin_inset
        round_end = number not in self.GROUND_PINS
        inner = 0 if round_end else self.pad_width / 2
        thickness = self.board_size[2]
        height = thickness + 2 * self.pad_height
        centre = self.pin_at(number) * ad.tranZ(-thickness / 2)

        name = PICO_PIN_NAMES[number - 1]
        component = ad.Component(f'pin/{number}', f'{number} {name}', {'number': number, 'net': name})

        pad = ad.Box((self.pad_width, inset + inner, height))
        maker.add_at(self.labelled(component, 'gold', pad.solid(('pad', number)).colour('gold'))
                         .at('centre'),
                     post=centre * ad.tranY((inset - inner) / 2))
        if round_end:
            end = ad.Cylinder(r=self.pad_width / 2, h=height, fn=self.pin_fn)
            maker.add_at(self.labelled(component, 'gold', end.solid(('pad_end', number)).colour('gold'))
                             .at('centre'), post=centre)

        hole = ad.Cylinder(r=self.pin_r, h=height + 1, fn=self.pin_fn)
        maker.add_at(hole.hole(('pin', number)).at('centre'), post=centre)
        maker.add_at(hole.hole(('castellation', number)).at('centre'),
                     post=centre * ad.tranY(inset))


@ad.shape
@ad.datatree
class PicoHeaders(ad.CompositeShape):
    '''
    Pin headers for a Pico, in the same place as the board. There is one along each
    side and a short one for the debug pins.
    '''
    below: bool=ad.dtfield(False, 'Fit the headers under the board, pins down')
    board_node: ad.Node=ad.ShapeNode(PicoBoard, prefix='outline_')
    header_node: ad.Node=ad.ShapeNode(Header, prefix='header_')
    header_pins_x: int=ad.dtfield(20, 'Pins along each side')
    header_pins_y: int=ad.dtfield(1, 'Rows of pins along each side')

    EXAMPLE_SHAPE_ARGS=ad.args()
    EXAMPLE_ANCHORS=()

    def build(self) -> ad.Maker:
        board = self.board_node()
        length, width, thickness = board.board_size
        # The headers stand on the pads.
        face = ad.tranZ(board.pad_height)
        if self.below:
            face = ad.tranZ(-thickness - board.pad_height) * ad.ROTX_180
        maker = ad.Box((0.1, 0.1, 0.1)).cage('origin').at('centre')
        side = width / 2 - board.pin_inset
        for name, pins, place in (
                ('left', self.header_pins_x, ad.tranY(side)),
                ('right', self.header_pins_x, ad.tranY(-side)),
                ('debug', 3, ad.tranX(board.debug_inset - length / 2) * ad.ROTZ_90)):
            maker.add_at(
                self.header_node(pins_x=pins).solid(name)
                    .at('face_centre', 'base', post=ad.ROTX_180),
                'centre', post=place * face)
        return maker


MAIN_DEFAULT=ad.ModuleDefault(all=True)

if __name__ == '__main__':
    ad.anchorscad_main()
