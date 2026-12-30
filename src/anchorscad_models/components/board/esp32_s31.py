"""WYRED ESP32-S31 component and ontology example.

esp32_s31.json.gz contains the outline, placements, drilling and pad nets from
WYRED's Esp32S31.scene.json plus native shape parameters from its models file.
Includes both outer faces and both internal copper planes. Dimensions are millimetres, with the bottom face at z=0.
"""
import gzip
import json
from pathlib import Path

import anchorscad as ad
from anchorscad_models.components.board import s31_parts as parts
from anchorscad_models.components.board import s31_copper as copper

with gzip.open(Path(__file__).with_suffix('.json.gz'), 'rt', encoding='utf8') as stream:
    BOARD = json.load(stream)
ITEMS = BOARD['components']
PACKAGES = {
    'ChipCapacitor': (parts.ChipCapacitor, 'capacitor'),
    'ChipResistor': (parts.ChipResistor, 'resistor'),
    'ChipInductor': (parts.ChipInductor, 'inductor'),
    'ChipLed': (parts.ChipLed, 'LED'),
    'PushButton': (parts.PushButton, 'push button'),
    'PinHeader': (parts.PinHeader, 'pin header'),
    'RadioModule': (parts.RadioModule, 'radio module'),
    'UsbCReceptacle': (parts.UsbCReceptacle, 'USB-C'),
    'GullWing': (parts.GullWing, 'diode'),
}


def category(ref, item):
    # The regulator and diodes share a package but have different functions.
    if ref == 'U1':
        return 'regulator'
    if 'shape' in item:
        return PACKAGES[item['shape']][1]
    return 'test point' if ref.startswith('TP') else 'registration hole'


def component(ref, item):
    return ad.Component(ref, f"{ref} {item['value']}", {
        'value': item['value'], 'footprint': item['footprint'], 'side': item['side'],
        'pins': [{'pin': p['pin'], 'net': p['net']} for p in item['pads'] if p['pin']],
    })


def ontology():
    edges = [('board', 'PCB'), ('pin header', 'connector'), ('USB-C', 'connector'),
             ('LED', 'diode'), ('LED', 'indicator'), ('regulator', 'power supply'),
             ('capacitor', 'passive'), ('resistor', 'passive'), ('inductor', 'passive')]
    for ref, item in ITEMS.items():
        if category(ref, item) == 'registration hole':
            continue  # Holes are anchors, with no solid to label.
        edges.append((ref, category(ref, item)))
        edges.extend((ref, 'net/' + p['net']) for p in item['pads'] if p['net'])
    edges.extend(LAYERS.items())
    return ad.Ontology(tuple(edges))


# The board has black solder mask, lighter over raised conductors, and white ink.
# Layer dimensions, colours and stacking follow WYRED's BoardModel._drilled_board.
LAYERS = {
    'tracks 1 top': 'copper', 'tracks 2 In1.Cu': 'copper',
    'tracks 3 In2.Cu': 'copper', 'tracks 4 bottom': 'copper',
    **{f'{name} {side}': kind for side in ('top', 'bottom')
       for name, kind in (('pads', 'pads'), ('mask', 'solder mask'),
                          ('lettering', 'silkscreen'))},
}


def substrate():
    """Build the drilled laminate and stack each named layer at its design Z."""
    t, thin = BOARD['thickness'], copper.THICKNESS
    flat = copper.outline([BOARD['outline']]) - copper.drills(BOARD)
    priority = ad.Material('').priority
    maker = (copper.Sheet(flat, h=t).solid('board').component('board')
             .material(ad.Material('board', priority=priority-2))
             .colour(ad.Colour('#c3b27a')).at())

    def layer(name, sheet, colour, z, h=thin):
        if not sheet.is_empty():
            shape = (copper.Sheet(sheet, h=h).solid((name, z)).component(name)
                     .material(ad.Material(name, priority=priority-1))
                     .colour(ad.Colour(colour)))
            maker.add_at(shape.at(), post=ad.tranZ(z))

    for n, plane in enumerate(BOARD['copper']['inner']):
        layer(f"tracks {n+2} {plane['name']}", copper.inner(BOARD, plane) ^ flat,
              ('#4f8fd0', '#b45fb8')[n], plane['z'] - thin/2)

    # Test points are separately labelled copper pads. Keep their footprints
    # in the mask calculation but draw each pad only once.
    test_pads = copper.merge(copper.pad(item['pads'][0]) for ref, item in ITEMS.items()
                             if ref.startswith('TP'))
    for side in ('top', 'bottom'):
        top = side == 'top'
        pads = copper.pads(BOARD, side) ^ flat
        wires = (copper.wiring(BOARD, BOARD['copper'][side]) ^ flat) - pads
        metal = wires + pads
        ink = copper.printing(BOARD, side) ^ flat
        mask = copper.coating(BOARD, side) ^ flat
        cover = copper.COATING
        for name, sheet, colour, low, h in (
            ('tracks 1' if top else 'tracks 4', wires, '#c8743a', 0, thin),
            ('pads', pads if top else pads - test_pads, '#d8b54a', 0, thin),
            ('mask', mask - metal, '#1c1e20', 0, cover),
            ('mask', mask ^ metal, '#555658', thin, cover),
            ('lettering', ink - metal, '#eeeeea', cover, copper.PRINT),
            ('lettering', ink ^ metal, '#eeeeea', thin + cover, copper.PRINT),
        ):
            layer(f'{name} {side}', sheet, colour, t + low if top else -low - h, h)
    return maker


S31_ONTOLOGY = ontology()


@ad.shape
@ad.datatree
class Esp32S31(ad.CompositeShape):
    """Detailed ESP32-S31 board with selectable components and electrical nets."""

    EXAMPLE_ONTOLOGY = S31_ONTOLOGY

    @ad.anchor("Centre of a pad on the mounting face. Index repeated pin names from zero.")
    def pad(self, ref: str, pin: str, index: int = 0) -> ad.GMatrix:
        item = ITEMS[ref]
        pads = [p for p in item['pads'] if p['pin'] == str(pin)]
        if not 0 <= index < len(pads):
            raise ValueError(f"No pad {ref}.{pin} at index {index}")
        pad = pads[index]
        return self._outward(pad, item['side'])

    @ad.anchor("Footprint origin on the board face, Z pointing outwards.")
    def part(self, ref: str) -> ad.GMatrix:
        item = ITEMS[ref]
        return self._outward(item, item['side'])

    @staticmethod
    def _outward(item, side):
        top = side == 'top'
        location = (*item['at'], BOARD['thickness'] if top else 0)
        return ad.translate(location) * ad.rotZ(item['angle']) * ad.rotX(0 if top else 180)

    def build(self) -> ad.Maker:
        maker = substrate()
        for ref, item in ITEMS.items():
            if 'shape' in item:
                cls, _ = PACKAGES[item['shape']]
                args = dict(item['args'])
                if cls not in (parts.PinHeader, parts.PushButton):
                    args['detail'] = 'full'
                body = cls(**args).solid(ref)
            elif ref.startswith('TP'):
                pad = copper.pad(dict(item['pads'][0], at=(0, 0), angle=0))
                body = copper.Sheet(pad).solid(ref).colour(ad.Colour('#d8b54a'))
            else:
                continue
            maker.add_at(body.component(component(ref, item)).at(), post=self.part(ref))
        return maker


MAIN_DEFAULT = ad.ModuleDefault(all=True)

if __name__ == '__main__':
    ad.anchorscad_main()
