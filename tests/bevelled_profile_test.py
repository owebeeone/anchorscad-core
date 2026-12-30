"""Regression checks for the reusable end profile and its gallery model."""

import numpy as np
import pytest

from anchorscad import graph_model
from anchorscad.renderer import render
from anchorscad_models.basic.bevelled_profile import BevelledProfile
from anchorscad_models.basic.box_side_bevels import BoxSideBevels


@pytest.fixture(autouse=True)
def preserve_graph_numbering(monkeypatch):
    monkeypatch.setattr(graph_model, '_num', 0)


def test_default_profile():
    path = BevelledProfile().build()
    np.testing.assert_allclose([op.lastPosition() for op in path.ops], [(0, 0), (0, 1)])


@pytest.mark.parametrize('params,expected', [
    (dict(r_top=2), [(0, 0), (0, 8), (-2, 10)]),
    (dict(r_top=2, chamfer_top=True), [(0, 0), (0, 8), (-2, 10)]),
    (dict(r_base=4, r_top=6, slope_base=0), [(-4, 0), (0, 4), (-6, 10)]),
])
def test_no_repeated_endpoints(params, expected):
    path = BevelledProfile(h=10, **params).build()
    np.testing.assert_allclose([op.lastPosition() for op in path.ops], expected, atol=1e-12)


def test_tangent_sections_stay_inside_and_meet_the_arcs():
    path = BevelledProfile(h=10, r_base=2, r_top=2, slope_top=30, slope_base=30).build()
    assert all(-2 <= op.lastPosition()[0] <= 1e-12 for op in path.ops)
    for a, b in zip(path.ops[1:], path.ops[2:]):
        np.testing.assert_allclose(a.direction_normalized(1), b.direction_normalized(0), atol=1e-12)


@pytest.mark.parametrize('params', [
    dict(h=0), dict(r_top=-1), dict(r_base=-1), dict(r_base=.6, r_top=.5),
    dict(r_top=.5, slope_top=90), dict(r_base=.5, slope_base=-1),
])
def test_invalid_profile(params):
    with pytest.raises(ValueError):
        BevelledProfile(**params).build()


def test_box_example():
    maker, box = BoxSideBevels.example('bevelled_profile')
    result = render(maker)
    result.build_mesh()
    solid = result.rendered_shape_mesh.get_solid_manifold()
    assert solid.bounding_box() == pytest.approx((-25, -15, -10, 25, 15, 10))
    assert solid.slice(-9).bounds() == pytest.approx((-23, -13, 23, 13))
    assert solid.slice(9).bounds() == pytest.approx((-21-np.sqrt(7), -11-np.sqrt(7),
                                                     21+np.sqrt(7), 11+np.sqrt(7)), abs=.02)
    assert box.profile in result.paths.paths
