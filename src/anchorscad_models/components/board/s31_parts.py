"""Native part shapes from WYRED wyred-parts/src/wyred_parts/shapes.py for the ESP32-S31.

Every shape has its origin where its footprint's origin is, on the board surface, with
z pointing away from the board and y up as seen from above. Sizes are in millimetres.
Leads and pads touch z = 0. Only through-hole pins and locating tabs go below it.

``detail`` is "simple" or "full". Each shape decides what to add at "full"; its overall
size and anchors stay the same. A board passes its own level down to every part.

Only the packages used by this board are included.
"""

from __future__ import annotations

from typing import Iterable, Tuple

import anchorscad as ad

METAL = ad.Colour("#c9cbc6")
GOLD = ad.Colour("#c9a13b")
BLACK = ad.Colour("#25282c")
CREAM = ad.Colour("#e6dfcf")
GREY = ad.Colour("#6d7178")
CERAMIC = ad.Colour("#a58462")
ALUMINA = ad.Colour("#efece4")
FERRITE = ad.Colour("#4a4d55")
LENS = ad.Colour("#f4e27a")
GREEN = ad.Colour("#3f9d57")

MARK = ad.Colour("#d9dde1")

Corner = Tuple[float, float, float]
Block = Tuple[object, ad.Colour, Corner, Corner]


def place(maker, shape: ad.Shape, name, colour: ad.Colour, frame: ad.GMatrix):
    """Add a solid at ``frame``, or start a maker with it."""
    piece = shape.solid(name).colour(colour)
    if maker is None:
        return piece.at(post=frame.I)
    return maker.add_at(piece.at(), post=frame)


def blocks(items: Iterable[Block], maker=None):
    """Boxes given by two opposite corners."""
    for name, colour, low, high in items:
        size = tuple(b - a for a, b in zip(low, high))
        maker = place(maker, ad.Box(size), name, colour, ad.translate(low))
    return maker


def level(text: str = "simple"):
    return ad.dtfield(text, "How much to draw: simple or full")


def tapered(size_x: float, size_y: float, h: float, top: float) -> ad.LinearExtrude:
    """A block centred on x and y whose top is ``top`` narrower on every side."""
    x, y = size_x / 2, size_y / 2
    path = ad.PathBuilder().move((-x, -y)).line((x, -y), "front").line((x, y), "right") \
        .line((-x, y), "back").line((-x, -y), "left").build()
    return ad.LinearExtrude(path, h=h, scale=(1 - top / x, 1 - top / y))


def moulded(x: float, y: float, z0: float, z1: float, mark: Tuple[float, float]):
    """A plastic body with sloping sides and a dot by pin 1."""
    waist = z0 + 0.45 * (z1 - z0)
    slope = min(0.12 * (z1 - z0), 0.1)
    maker = place(None, tapered(x, y, z1 - waist, slope), "body", BLACK, ad.tranZ(waist))
    maker = place(maker, tapered(x, y, waist - z0, slope), "body_under", BLACK,
                  ad.tranZ(waist) * ad.rotX(180))
    dot = ad.Cylinder(r=min(0.25, 0.08 * min(x, y)), h=0.02, fn=20)
    return maker.add_at(dot.solid("pin_1_mark").colour(MARK).at("base"),
                        post=ad.translate((*mark, z1 - 0.01)) * ad.rotX(180))


def around(name, colour, x: float, y: float, z0: float, z1: float) -> Block:
    """A block centred on the origin."""
    return name, colour, (-x / 2, -y / 2, z0), (x / 2, y / 2, z1)


@ad.shape
@ad.datatree
class Chip(ad.CompositeShape):
    """A two-ended surface-mount chip. Use the class for its kind, so that a resistor
    does not look like a capacitor."""

    length: float = ad.dtfield(1.0, "End to end, along x")
    width: float = ad.dtfield(0.5, "Along y")
    height: float = ad.dtfield(0.5, "Above the board")
    end: float = ad.dtfield(0.2, "Length of each metal end")
    detail: str = level()

    def build(self) -> ad.Maker:
        x, y, h, inner = self.length / 2, self.width / 2, self.height, \
            self.length / 2 - self.end
        inset = min(0.02, h / 20)
        if self.detail == "full":
            r = min(0.12 * h, 0.06)     # the metal ends are dipped, so they are rounded
            maker = blocks(self.middle(inner, y - inset, inset, h - inset))
            for n, turn in ((1, 180), (2, 0)):
                path = ad.PathBuilder().move((-y, 0)).line((y, 0), "base") \
                    .line((y, h - r), "side").line((y - r, h), "edge") \
                    .line((-y + r, h), "top").line((-y, h - r), "edge2") \
                    .line((-y, 0), "side2").build()
                frame = ad.rotZ(turn) * ad.tranX(inner) * ad.rotZ(90) * ad.rotX(90)
                maker = place(maker, ad.LinearExtrude(path, h=self.end), ("end", n), METAL,
                              frame)
            return maker
        return blocks((
            *self.middle(inner, y - inset, inset, h - inset),
            (("end", 1), METAL, (-x, -y, 0), (-inner, y, h)),
            (("end", 2), METAL, (inner, -y, 0), (x, y, h))))

    def middle(self, x: float, y: float, low: float, high: float) -> Tuple[Block, ...]:
        """What is seen between the metal ends."""
        return (("body", CERAMIC, (-x, -y, low), (x, y, high)),)

    @staticmethod
    def layers(x: float, y: float, *levels) -> Tuple[Block, ...]:
        """Stacked blocks: a height, then (name, colour, next height) going up."""
        found, z = [], levels[0]
        for name, colour, top in levels[1:]:
            found.append((name, colour, (-x, -y, z), (x, y, top)))
            z = top
        return tuple(found)


@ad.shape
@ad.datatree
class ChipCapacitor(Chip):
    """A ceramic capacitor: plain tan all round."""


@ad.shape
@ad.datatree
class ChipResistor(Chip):
    """A resistor: white ceramic with a black top."""

    def middle(self, x, y, low, high):
        return self.layers(x, y, low, ("body", ALUMINA, low + 0.82 * (high - low)),
                           ("top", BLACK, high))


@ad.shape
@ad.datatree
class ChipInductor(Chip):
    """An inductor or ferrite bead: dark grey all round."""

    def middle(self, x, y, low, high):
        return self.layers(x, y, low, ("body", FERRITE, high))


@ad.shape
@ad.datatree
class ChipLed(Chip):
    """An LED: a yellow lens on a white base."""

    def middle(self, x, y, low, high):
        return self.layers(x, y, low, ("base", ALUMINA, low + 0.4 * (high - low)),
                           ("lens", LENS, high))


@ad.shape
@ad.datatree
class GullWing(ad.CompositeShape):
    """A plastic body with bent leads on any side: SOT, SOD, SOIC or QFP."""

    body_x: float = ad.dtfield(1.4, "Body size along x")
    body_y: float = ad.dtfield(3.0, "Body size along y")
    height: float = ad.dtfield(1.2, "Top of the body above the board")
    span_x: float = ad.dtfield(2.5, "Lead tip to lead tip, for left and right leads")
    span_y: float = ad.dtfield(0.0, "Lead tip to lead tip, for top and bottom leads")
    lead: float = ad.dtfield(0.4, "Lead width")
    detail: str = level()
    left: tuple = ad.dtfield((0.95, -0.95), "y of each lead on the left")
    right: tuple = ad.dtfield((0.0,), "y of each lead on the right")
    top: tuple = ad.dtfield((), "x of each lead at the top")
    bottom: tuple = ad.dtfield((), "x of each lead at the bottom")

    def build(self) -> ad.Maker:
        t = 0.15
        if self.detail == "full":
            inset = 0.18 * min(self.body_x, self.body_y)
            maker = moulded(self.body_x, self.body_y, 0.1, self.height,
                            (inset - self.body_x / 2, self.body_y / 2 - inset))
        else:
            maker = blocks([around("body", BLACK, self.body_x, self.body_y, 0.1,
                                   self.height)])
        middle = (0.1 + self.height) / 2
        for side, turn, at, span, body in (
                ("left", 180, self.left, self.span_x, self.body_x),
                ("right", 0, self.right, self.span_x, self.body_x),
                ("top", 90, self.top, self.span_y, self.body_y),
                ("bottom", 270, self.bottom, self.span_y, self.body_y)):
            out, edge = span / 2, body / 2
            knee = edge + min(0.35 * (out - edge) + t, out - edge)
            for n, offset in enumerate(at, 1):
                centre = ad.tranY(offset) if side in ("left", "right") else ad.tranX(offset)
                frame = centre * ad.rotZ(turn)
                for bit, x0, x1, z0, z1 in (("foot", edge, out, 0, t),
                                            ("rise", knee - t, knee, 0, middle),
                                            ("arm", edge - 0.1, knee, middle - t, middle)):
                    maker = place(
                        maker, ad.Box((x1 - x0, self.lead, z1 - z0)), (side, n, bit),
                        METAL, frame * ad.translate((x0, -self.lead / 2, z0)))
        return maker


@ad.shape
@ad.datatree
class PinHeader(ad.CompositeShape):
    """A single-row pin header. Pin 1 is at the origin and the rest run along -y.

    Chamfered housings and tapered pins, after ``Header`` in AnchorSCAD's
    ``anchorscad_models.components.header``. It looks the same at every level.
    """

    pins: float = ad.dtfield(3, "How many")
    pitch: float = ad.dtfield(2.54, "Between pins")
    above: float = ad.dtfield(8.54, "Pin tip above the board")
    below: float = ad.dtfield(3.0, "Pin tip below the board surface it sits on")
    pin: float = ad.dtfield(0.64, "Pin thickness")
    base: float = ad.dtfield(2.54, "Height of the plastic housing")
    chamfer: float = ad.dtfield(0.35, "Cut off each corner of a housing")
    taper: float = ad.dtfield(0.65, "Length of the narrowing at each pin end")

    @ad.anchor("Tip of a pin, counted from 1; z points away from the board.")
    def tip(self, pin: int = 1) -> ad.GMatrix:
        return ad.translate((0, (1 - pin) * self.pitch, self.above))

    def build(self) -> ad.Maker:
        a, b, narrow = self.pitch / 2, self.pitch / 2 - self.chamfer, 0.2 * self.pin
        corners = ((a, b), (b, a), (-b, a), (-a, b), (-a, -b), (-b, -a), (b, -a))
        path = ad.PathBuilder().move((a, -b))
        for n, corner in enumerate((*corners, (a, -b))):
            path.line(corner, ("side", n))
        housing = ad.LinearExtrude(path.build(), h=self.base)
        low, high = self.taper - self.below, self.above - self.taper
        shaft = ad.Box((self.pin, self.pin, high - low))
        end = tapered(self.pin, self.pin, self.taper, narrow)
        maker = None
        for n in range(1, int(self.pins) + 1):
            at = ad.tranY((1 - n) * self.pitch)
            maker = place(maker, housing, ("block", n), BLACK, at)
            maker = place(maker, shaft, ("pin", n), GOLD,
                          at * ad.translate((-self.pin / 2, -self.pin / 2, low)))
            maker = place(maker, end, ("tip", n), GOLD, at * ad.tranZ(high))
            maker = place(maker, end, ("tail", n), GOLD, at * ad.tranZ(low) * ad.rotX(180))
        return maker


@ad.shape
@ad.datatree
class UsbCReceptacle(ad.CompositeShape):
    """A surface-mount USB-C socket. The plug enters travelling towards +y."""

    width: float = ad.dtfield(8.94, "Shell width")
    front: float = ad.dtfield(-3.67, "y of the open end")
    back: float = ad.dtfield(3.67, "y of the closed end")
    contacts: float = ad.dtfield(4.11, "y of the contact tips")
    bottom: float = ad.dtfield(0.0, "Underside of the shell")
    height: float = ad.dtfield(3.31, "Top of the shell")
    tab: float = ad.dtfield(0.95, "How far the shell's legs go into the board")
    detail: str = level()

    WALL = 0.3

    def _slot(self, inset: float, depth: float) -> ad.LinearExtrude:
        """The rounded-end outline of the shell, lying in x-z, extruded along y."""
        w, h = self.width / 2 - inset, self.height - self.bottom - 2 * inset
        r = 0.45 * h
        path = (ad.PathBuilder().move([-w + r, 0]).line([w - r, 0], "bottom")
                .arc_centre_sweep([w - r, r], 90, name="r1")
                .line([w, h - r], "right").arc_centre_sweep([w - r, h - r], 90, name="r2")
                .line([-w + r, h], "top").arc_centre_sweep([-w + r, h - r], 90, name="r3")
                .line([-w, r], "left").arc_centre_sweep([-w + r, r], 90, name="r4")
                .build())
        return ad.LinearExtrude(path, h=depth, fn=48)

    @ad.anchor("Centre of the opening, z pointing out of the socket.")
    def opening(self) -> ad.GMatrix:
        return ad.translate((0, self.front, (self.bottom + self.height) / 2)) * ad.rotX(90)

    def build(self) -> ad.Maker:
        deep = self.back - self.front
        stand = ad.translate((0, self.back, self.bottom)) * ad.rotX(90)
        shell = self._slot(0, deep).solid("outside").colour(METAL).at()
        shell.add_at(self._slot(self.WALL, deep).hole("inside").at(),
                     post=ad.translate((0, self.WALL, self.WALL)))
        maker = place(None, shell, "shell", METAL, stand)
        mid, x = (self.bottom + self.height) / 2, self.width / 2
        items = [("tongue", BLACK, (-3.35, self.front + 0.9, mid - 0.35),
                  (3.35, self.back - 0.1, mid + 0.35)),
                 ]
        if self.detail == "full":
            for n in range(12):
                c = (n - 5.5) * 0.5
                for face, z in (("upper", mid + 0.35), ("lower", mid - 0.37)):
                    items.append(((face, n + 1), GOLD, (c - 0.12, self.front + 1.1, z),
                                  (c + 0.12, self.back - 0.4, z + 0.02)))
            for n in range(12):
                c = (n - 5.5) * 0.58
                items.append((("contact", n + 1), GOLD, (c - 0.15, self.back - 0.3, 0),
                              (c + 0.15, self.contacts, 0.2)))
        else:
            items.append(("contacts", GOLD, (-3.4, self.back - 0.3, 0),
                          (3.4, self.contacts, 0.2)))
        for sx in (-1, 1):
            for n, y in enumerate((self.front + 1.2, self.back - 1.6)):
                a, b = sorted((sx * (x - self.WALL), sx * x))
                items.append((("leg", sx, n), METAL, (a, y, -self.tab), (b, y + 1.0, mid)))
        return blocks(items, maker)


@ad.shape
@ad.datatree
class PushButton(ad.CompositeShape):
    """A small surface-mount push button, pressed from above."""

    span: float = ad.dtfield(4.48, "Contact tip to contact tip, along x")
    body_x: float = ad.dtfield(3.64, "Body size along x")
    body_y: float = ad.dtfield(3.12, "Body size along y")
    body_height: float = ad.dtfield(1.24, "Top of the frame")
    height: float = ad.dtfield(1.54, "Top of the button, not pressed")
    button_x: float = ad.dtfield(1.4, "Button size along x")
    button_y: float = ad.dtfield(1.2, "Button size along y")
    contact_y: float = ad.dtfield(1.05, "y of the contact centres, either side")

    @ad.anchor("Centre of the button's top, z pointing away from it.")
    def press(self) -> ad.GMatrix:
        return ad.tranZ(self.height)

    def build(self) -> ad.Maker:
        items = [around("body", GREY, self.body_x, self.body_y, 0, self.body_height),
                 around("button", GOLD, self.button_x, self.button_y,
                        self.body_height, self.height)]
        for sy in (-1, 1):
            y = sy * self.contact_y
            items.append((("contact", sy), METAL, (-self.span / 2, y - 0.2, 0),
                          (self.span / 2, y + 0.2, 0.3)))
        return blocks(items)



@ad.shape
@ad.datatree
class RadioModule(ad.CompositeShape):
    """A radio module: a small circuit board with a metal can and a printed aerial at +y."""

    size_x: float = ad.dtfield(18.0, "Along x")
    size_y: float = ad.dtfield(25.5, "Along y, aerial included")
    height: float = ad.dtfield(3.1, "Top of the can above the board it sits on")
    board: float = ad.dtfield(0.8, "Thickness of the module's own board")
    can_x: float = ad.dtfield(15.8, "Can size along x")
    can_y: float = ad.dtfield(17.6, "Can size along y")
    can_from_end: float = ad.dtfield(1.05, "From the end without the aerial to the can")
    antenna: float = ad.dtfield(6.0, "Length of the end that holds the aerial")
    detail: str = level()

    @ad.anchor("Middle of the aerial's end, z pointing away from the module.")
    def aerial(self) -> ad.GMatrix:
        return ad.translate((0, self.size_y / 2, self.board / 2)) * ad.rotX(-90)

    def build(self) -> ad.Maker:
        x, y, t = self.size_x / 2, self.size_y / 2, self.board
        low = self.can_from_end - y
        items = [around("board", BLACK, self.size_x, self.size_y, 0, t)]
        if self.detail == "full":
            # a folded strip: uprights joined at the top and the bottom in turn
            wide, high, step = 0.6, self.antenna - 1.0, (self.size_x - 3.0) / 8
            foot = y - self.antenna + 0.5
            for n in range(9):
                c = 1.5 - x + n * step
                items.append((("aerial", n), GOLD, (c - wide / 2, foot, t),
                              (c + wide / 2, foot + high, t + 0.03)))
                if n < 8:
                    at = foot + high - wide if n % 2 == 0 else foot
                    items.append((("fold", n), GOLD, (c + wide / 2, at, t),
                                  (c + step - wide / 2, at + wide, t + 0.03)))
        maker = blocks(items)
        if self.detail != "full":
            return blocks([("can", METAL, (-self.can_x / 2, low, t),
                            (self.can_x / 2, low + self.can_y, self.height))], maker)
        return place(maker, tapered(self.can_x, self.can_y, self.height - t, 0.1), "can", METAL,
                     ad.translate((0, low + self.can_y / 2, t)))
