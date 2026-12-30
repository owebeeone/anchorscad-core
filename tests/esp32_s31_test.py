"""Check the WYRED example through the same export API used by Runner."""
import json
import struct

import numpy as np
import pythonopenscad as posc
from anchorscad.renderer import render
from anchorscad_lib.threemf import read_annotations, read_model
from anchorscad_models.components.board.esp32_s31 import Esp32S31, ITEMS, BOARD, LAYERS, copper


def test_s31_seats_and_drilling():
    board = Esp32S31()
    np.testing.assert_allclose(board.at('part', 'U2').A[:3, 3], [12.7, 49.25, 1.6])
    header = board.at('part', 'J3').A
    np.testing.assert_allclose(header[:3, 3], [1.27, 52.13, 0])
    np.testing.assert_allclose(header[:3, 2], [0, 0, -1], atol=1e-12)
    np.testing.assert_allclose(board.at('pad', 'C1', '1').A[:3, 3], [7.5, 34.55, 1.6])
    np.testing.assert_allclose(board.at('pad', 'J3', '20').A[:3, 3], [1.27, 3.87, 0])
    flat = copper.outline([BOARD['outline']]) - copper.drills(BOARD)
    solid = flat.extrude(BOARD['thickness'])
    for ref in ('H1', 'H2', 'J3', 'J4', 'J1'):
        for pad in ITEMS[ref]['pads']:
            if pad['drill']:
                x, y = pad['at']
                assert not solid.ray_cast((x, y, -1), (x, y, 2)), ref
    for via in BOARD['copper']['vias']:
        x, y = via['at']
        assert not solid.ray_cast((x, y, -1), (x, y, 2))
    assert solid.ray_cast((12, 26, -1), (12, 26, 2))


def test_s31_component_exports(tmp_path):
    maker, _ = Esp32S31.example()
    model = render(maker, ontology=Esp32S31.get_example_params().ontology).rendered_shape
    glb = tmp_path / 'board.glb'
    three_mf = tmp_path / 'board.3mf'
    posc.generate_resources(model, glb=glb, three_mf=three_mf)

    raw = glb.read_bytes()
    size, kind = struct.unpack_from('<I4s', raw, 12)
    assert kind == b'JSON'
    scene = json.loads(raw[20:20+size])
    components = {}
    copper_bounds = {}
    for node in scene['nodes']:
        extras = node.get('extras', {})
        if 'component' in extras:
            ref = extras['component']
            if ref.startswith('tracks '):
                # Position accessors are in board coordinates before the GLB root transform.
                bounds = [scene['accessors'][prim['attributes']['POSITION']]
                          for child in node['children']
                          for prim in scene['meshes'][scene['nodes'][child]['mesh']]['primitives']]
                copper_bounds[ref] = (min(b['min'][2] for b in bounds),
                                      max(b['max'][2] for b in bounds))
            assert ref not in components
            components[ref] = {k: v for k, v in extras.items() if k != 'component'}

    annotations = read_annotations(read_model(three_mf))
    assert components == annotations['components']
    assert len(components) == 59
    assert len(copper_bounds) == 4
    for layer, lo in [('tracks 1 top', 1.6), ('tracks 2 In1.Cu', 1.458),
                      ('tracks 3 In2.Cu', 0.107), ('tracks 4 bottom', -0.035)]:
        np.testing.assert_allclose(copper_bounds[layer], [lo, lo + 0.035], atol=1e-6)
    assert set(components) == (set(ITEMS) - {'H1', 'H2'}) | {'board'} | set(LAYERS)
    assert components['C1']['data']['value'] == '22uF'
    assert components['J3']['data']['pins'][0] == {'pin': '1', 'net': '+3V3'}
    assert annotations['ontology'] == scene['scenes'][0]['extras']['anchorscad']['ontology']
    edges = annotations['ontology']['edges']
    for edge in (['R1', 'resistor'], ['C1', 'capacitor'], ['J3', 'pin header'],
                 ['C1', 'net/GND'], ['U1', 'regulator'], ['U2', 'radio module']):
        assert edge in edges
