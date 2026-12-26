"""Labelling the components of a model."""
import pytest

import anchorscad as ad
import pythonopenscad as p
from anchorscad.renderer import render
from anchorscad_models.cases.pico.pico_outline import PICO_ONTOLOGY, PICO_PIN_NAMES, PicoBoard
from anchorscad_lib.threemf import read_annotations, read_model
from pythonopenscad.materials import export_regions

R1 = ad.Component('power/R1', 'R1', {'ohms': 10})


def box(name, component=None, x=0, mode='solid', material=ad.Material('body')):
    shape = getattr(ad.Box([2, 2, 2]), mode)(name).material(material)
    if component:
        shape = shape.component(component)
    return shape.at('centre', post=ad.tranX(x))


def regions(maker, **kwds):
    return [(r.component and r.component.id, r[0], round(r[2].volume(), 6))
            for r in export_regions(render(maker, **kwds).rendered_shape)]


def test_components_stay_apart():
    maker = box('a', R1)
    maker.add(box('b', 'power/R2', 5))
    maker.add(box('c', None, 10))
    maker.add(box('d', R1, 15))
    assert sorted(regions(maker), key=str) == [
        ('power/R1', 'body', 16), ('power/R2', 'body', 8), (None, 'body', 8)]


def test_labels_never_cut():
    maker = box('a', 'a')
    maker.add(box('b', 'b', 1))
    assert sorted(regions(maker)) == [('a', 'body', 8), ('b', 'body', 8)]


def test_materials_and_holes_still_cut():
    maker = box('a', 'a')
    maker.add(box('b', 'b', 1, material=ad.Material('metal', priority=9)))
    maker.add(box('c', 'c', 4))
    maker.add(box('hole', None, 4.5, mode='hole'))
    expected = [('a', 'body', 4), ('b', 'metal', 8), ('c', 'body', 2)]
    assert sorted(regions(maker)) == expected
    assert sorted(regions(maker.solid('outer').at())) == expected


def test_a_label_covers_everything_inside():
    maker = box('a')
    maker.add(box('b', None, 5, material=ad.Material('metal')))
    assert sorted(regions(maker.solid('outer').component(R1).at())) == [
        ('power/R1', 'body', 8), ('power/R1', 'metal', 8)]


def test_components_cannot_nest():
    with pytest.raises(ValueError, match="'power/R2'.*inside component 'power/R1'"):
        render(box('a', 'power/R2').solid('outer').component(R1).at())
    # The same component again changes nothing.
    assert regions(box('a', R1).solid('outer').component(R1).at()) == [('power/R1', 'body', 8)]


def test_one_id_has_one_description():
    maker = box('a', R1)
    maker.add(box('b', ad.Component('power/R1', 'other'), 5))
    with pytest.raises(ValueError, match='two different descriptions'):
        render(maker)


@pytest.mark.parametrize('mode', ['intersect', 'hull', 'minkowski'])
def test_operators_cannot_mix_components(mode):
    def maker(a, b):
        result = box('a', a)
        result.add(box('b', b, 1))
        return getattr(result, mode)('op')

    with pytest.raises(ValueError, match=f'{mode}.*mixes components'):
        render(maker('a', 'b').at())
    plain = regions(maker(None, None).at())
    assert regions(maker(None, None).component('a').at()) == [('a',) + r[1:] for r in plain]


def test_parts_and_ontology(tmp_path):
    maker = box('a', R1)
    maker.add(ad.Box([1, 1, 1]).solid('b').part(ad.Part('lid')).component('lid/1').at(post=ad.tranX(9)))
    ontology = ad.Ontology((('power/R1', 'resistor'),))
    result = render(maker, ontology=ontology)
    assert len(result.parts) == 2
    for model in (result.rendered_shape, *result.parts.values()):
        p.generate_resources(model, three_mf=tmp_path / 'x.3mf')
        found = read_annotations(read_model(tmp_path / 'x.3mf'))
        assert found['ontology'] == {'edges': [['power/R1', 'resistor']], 'nodes': {}}
        assert found['components']


def test_labelled_pico_board_is_the_same_board(tmp_path):
    def solids(label):
        shape = PicoBoard(fn=8, pin_fn=8, label_components=label)
        return list(export_regions(render(shape.solid('board').at()).rendered_shape))

    labelled, plain = solids(True), solids(False)
    whole = sum((r[2] for r in labelled[1:]), start=labelled[0][2])
    board = sum((r[2] for r in plain[1:]), start=plain[0][2])
    assert (whole - board).volume() == pytest.approx(0, abs=1e-6)
    assert (board - whole).volume() == pytest.approx(0, abs=1e-6)
    ids = {r.component.id for r in labelled}
    assert {f'pin/{n}' for n in range(1, 44)} < ids and len(PICO_PIN_NAMES) == 43
    # Everything in the ontology is on the board, or groups things that are.
    groups = {broader for _, broader in PICO_ONTOLOGY.edges}
    assert {name for name, _ in PICO_ONTOLOGY.edges} == ids - {'board'}
    assert 'gpio' in groups and not groups & ids
    assert {n - 1 for n in PicoBoard.GROUND_PINS} | {32} == {
        i for i, name in enumerate(PICO_PIN_NAMES) if name.endswith('GND')}
