"""Builder contracts shared by native Path geometry and compatibility installs."""

import numpy as np
import pytest

import anchorscad as ad
from anchorscad import extrude


def primitives():
    return (ad.PathBuilder().move((0, 0))
            .line((2, 0), "line", direction_override=(0, 1))
            .arc_centre_sweep((2, 2), -90, name="arc")
            .qspline([(1, 4), (2, 2)], "quad")
            .spline([(3, 2), (3, 3), (4, 3)], "cubic").build())


@pytest.mark.parametrize("backend", ["installed", "legacy"])
def test_curve_conventions(monkeypatch, backend):
    if backend == "legacy":
        monkeypatch.setattr(extrude, "_curves", None)
    path = primitives()
    line, arc, quad, cubic = path.ops[1:]
    np.testing.assert_allclose(line.base_position(.5), [1, 0])
    np.testing.assert_allclose(line.normal2d(.5), [-1, 0])
    np.testing.assert_allclose(arc.direction(0), [-1, 0], atol=1e-12)
    np.testing.assert_allclose(arc.base_position(-.5), [2.5, 0], atol=1e-12)
    np.testing.assert_allclose(arc.arcto.evaluate(.5, offset=-2), [2, 2])
    np.testing.assert_allclose(arc.arcto.extents(), [[0, 0], [2, 2]], atol=1e-12)
    np.testing.assert_allclose(quad.base_position(.5), [1, 3])
    np.testing.assert_allclose(quad.direction(1), [2, -4])
    np.testing.assert_allclose(cubic.base_position(1.5), [5.5, 3])
    np.testing.assert_allclose(cubic.spline.derivative(0), [-3, 0])
    attrs = ad.EMPTY_ATTRS.with_fn(4).with_segment_lines(True)
    points = path.points(attrs)
    expected = [path.ops[0].lastPosition()]
    for op in path.ops[1:]:
        expected.extend(op.base_position(t) for t in (.25, .5, .75, 1.))
    np.testing.assert_allclose(points, expected, atol=1e-12)


def test_nonplanar_spline_compatibility():
    spline = extrude.QuadraticSpline([[0, 0, 0], [1, 1, 1], [2, 0, 4]])
    np.testing.assert_allclose(spline.evaluate(.5), [1, .5, 1.5])
    np.testing.assert_allclose(spline.derivative(.5), [-2, 0, -4])
    np.testing.assert_allclose(spline.extents(), [[0, 0, 0], [2, .5, 4]])


def test_public_curve_types():
    native = pytest.importorskip("pythonopenscad.path")
    kinds = (native.Line, native.EllipticalArc, native.QuadraticBezier, native.CubicBezier)
    assert tuple(type(op.curve) for op in primitives().ops[1:]) == kinds
