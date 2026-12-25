'''
The Raspberry Pi Pico board, for designing things that fit around it.

Dimensions are from Figure 3 of the Pico (Rev3), Pico 2 and Pico 2 W
datasheets, which agree on everything modelled here. The BOOTSEL position is
scaled from the same drawings. Component heights are not in the datasheets and
are nominal.

The board lies along X with the USB connector at +X. The origin is the centre
of the board's top face.
'''

import anchorscad as ad

import anchorscad_models.cases.outline_tools as ot


USB_OVERHANG = 1.3

# The socket itself.
PICO_USB = ot.ShapeFactory(
    ad.Box, ad.args([8.0, 6.3, 2.8]),
    [0, USB_OVERHANG, 0],
    ot.BOX_ANCHOR,
    ot.OBOX_ANCHOR,
    ot.no_op)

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
    ot.no_op)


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


@ad.shape
@ad.datatree(chain_post_init=True)
class PicoBoard(PicoOutline):
    '''
    The board at its real size, to show in a case or check the fit.
    '''
    USB_ACCESS=ot.OutlineLayout(ad.surface_args('face_corner', 4, 1), (
        ('usb', PICO_USB, ad.tranX(21 / 2)),
        ))

    ALL_ACCESS_ITEMS=(USB_ACCESS, PicoOutline.TOP_ACCESS)


MAIN_DEFAULT=ad.ModuleDefault(all=True)

if __name__ == '__main__':
    ad.anchorscad_main()
