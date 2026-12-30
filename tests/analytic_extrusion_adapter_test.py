"""Side-by-side checks of the Core and analytic extrusion routes."""

import math

import manifold3d as m3d
import numpy as np
import pytest
import pythonopenscad as posc

import anchorscad as ad
from anchorscad import _analytic_extrude as analytic, graph_model
from anchorscad.extrude import OpBase
from anchorscad_models.basic.extruded_sequence import ExtrudedSequence, ExtrudedSequenceBuilder
from tests.extrusion_geometry_test import solid_for
from tests.path_factory_test import Square
from tests.profiled_extrusion_test import examples as profile_examples


pytestmark = pytest.mark.skipif(
    not analytic._supports_path(posc.Linear_Extrude),
    reason='Requires the local analytic Python OpenSCAD, Path and Lofter APIs',
)


@pytest.fixture(autouse=True)
def preserve_graph_numbering(monkeypatch):
    monkeypatch.setattr(graph_model, '_num', 0)


def compare_surfaces(actual, reference, *, relative=1e-5):
    assert len(actual.decompose()) == len(reference.decompose())
    assert actual.genus() == reference.genus()
    np.testing.assert_allclose(actual.bounding_box(), reference.bounding_box(), atol=2e-5)
    volume = reference.volume()
    assert actual.volume() == pytest.approx(volume, rel=relative)
    removed, added = reference - actual, actual - reference
    assert removed.status() == added.status() == m3d.Error.NoError
    assert abs(removed.volume()) + abs(added.volume()) <= relative * volume


def compare_routes(monkeypatch, shape_for, frames_for, *, relative=1e-5):
    calls = []
    original = analytic.extrusion_model

    def track(*args, **kwargs):
        result = original(*args, **kwargs)
        calls.append(bool(result and getattr(result[0], 'path', None) is not None))
        return result

    with monkeypatch.context() as mock:
        mock.setattr(analytic, 'extrusion_model', lambda *args, **kwargs: None)
        mock.setattr(OpBase, '_analytic_curve', property(lambda self: None))
        shape = shape_for()
        reference = solid_for(shape)
        expected = frames_for(shape)
    with monkeypatch.context() as mock:
        mock.setattr(analytic, 'extrusion_model', track)
        shape = shape_for()
        actual = solid_for(shape)
        frames = frames_for(shape)
    np.testing.assert_allclose(frames, expected, rtol=0, atol=1e-9)
    compare_surfaces(actual, reference, relative=relative)
    return actual, calls


def circle():
    return (ad.PathBuilder(reverse=True).move((8, 0))
            .arc_centre_sweep((6, 0), 180, name=('arc', 0))
            .arc_centre_sweep((6, 0), 180, name=('arc', 1)).build())


@pytest.mark.parametrize('rotational', [False, True])
def test_constant_sweeps_delegate_with_analytic_normals(monkeypatch, rotational):
    def shape():
        if rotational:
            return ad.RotateExtrude(circle(), angle=-103, fn=43, path_fn=13)
        return ad.LinearExtrude(circle(), h=4, path_fn=13, use_polyhedrons=True)

    def frames(shape):
        placement = dict(angle=-30) if rotational else dict(h=2)
        return (shape.edge(('arc', 0), .27, **placement).A,
                shape.azimuth(('arc', 0), -30, t_end=True, **placement).A)

    solid, calls = compare_routes(monkeypatch, shape, frames)
    assert calls == [True]
    mesh = solid.to_mesh64()
    assert (mesh.run_flags & 2).all()
    point = [8, 0, 0]
    corners = mesh.vert_properties
    normals = corners[np.all(np.isclose(corners[:, :3], point, atol=1e-9), axis=1), 3:6]
    assert any(np.allclose(normal, [1, 0, 0], atol=1e-9) for normal in normals)


def test_named_factory_derivative_and_feature_delegate(monkeypatch):
    class Widening(Square):
        def layer(self, r):
            path = (ad.PathBuilder().move((5, 0)).line((9 + r, 0), 'front')
                    .line((9 + r, 4), 'right').line((5, 4), 'back').build())
            return 10 * r, path

        def derivative(self, r, name, t):
            return {'front': t, 'right': 1, 'back': 1 - t}[name], 0, 10

        def boundaries(self, r):
            return {('corner', 1): ('front', 1)}

    solid, calls = compare_routes(
        monkeypatch, lambda: ad.LinearExtrude(Widening()),
        lambda shape: [shape.edge('right', .3, r=.62).A],
    )
    assert calls == [True]
    assert solid.volume() == pytest.approx(180)


def test_rounded_profile_uses_native_loft(monkeypatch):
    solid, calls = compare_routes(
        monkeypatch, profile_examples['rounded_box'], lambda shape: [], relative=1e-4,
    )
    assert calls == [True]
    assert (solid.to_mesh64().run_flags & 2).all()


def test_twisted_cut_groove_keeps_core_surface_and_profile_frames(monkeypatch):
    params = ad.LinearExtrude.get_example_params('twisted_groove').shape_args
    _, calls = compare_routes(
        monkeypatch, lambda: ad.LinearExtrude(*params[0], **params[1]),
        lambda shape: [shape.edge('front', .5, profile=('groove', t)).A for t in (.1, .3)],
    )
    assert not any(calls)


@pytest.mark.parametrize('first_twist', [0, .1])
def test_carried_frames_and_axis_placement_through_extruded_sequence(monkeypatch, first_twist):
    anchor = ad.PathAnchor.anchor(('arc', 0), azimuth=45, t_range=(.1, .9))

    def shape():
        sequence = (ExtrudedSequenceBuilder(use_polyhedrons=True, fn=32, path_fn=12)
                    .linear(5, lex_twist=first_twist, lex_slices=3)
                    .rotate(3, 90, anchor=anchor, path_xform=ad.ROTZ_180)
                    .linear(8, anchor=anchor).build())
        return ExtrudedSequence(circle(), sequence)

    def frames(shape):
        result = [shape.at(('item', i), 'path_op', ex_end=True, linear_compat=True).A
                  for i in range(3)]
        rotated = shape.sequence[1].get_extrude_path(shape.path)
        assert rotated.extents()[0, 0] == pytest.approx(3)
        assert math.isclose(np.linalg.det(result[-1][:3, :3]), 1)
        return result

    _, calls = compare_routes(monkeypatch, shape, frames)
    assert calls == [True, True, True]


def test_core_collinearity_cleanup_preserves_rotation_bounds(monkeypatch):
    params = ad.RotateExtrude.get_example_params('arc_azimuth2').shape_args
    _, calls = compare_routes(
        monkeypatch, lambda: ad.RotateExtrude(*params[0], **params[1]), lambda shape: [],
    )
    assert calls == [False]


def test_negative_height_keeps_core_mesh(monkeypatch):
    _, calls = compare_routes(
        monkeypatch, lambda: ad.LinearExtrude(circle(), h=-4, use_polyhedrons=True),
        lambda shape: [shape.edge(('arc', 1), .2, h=-2).A],
    )
    assert calls == [False]


def test_rotary_factory_preserves_angular_layers_and_frames(monkeypatch):
    class Rotary(Square):
        def layer(self, r):
            _, path = super().layer(r)
            return 90 * r, path

        def derivative(self, r, name, t):
            return 0, 0, 90

        def boundaries(self, r):
            return {'outer-corner': ('right', 0)}

    _, calls = compare_routes(
        monkeypatch, lambda: ad.RotateExtrude(
            Rotary(schedule=tuple(i / 16 for i in range(17))), fn=32,
        ),
        lambda shape: [shape.edge('right', .3, r=.62).A],
    )
    assert calls == [True]


def test_rotary_profile_delegates_with_same_named_surface_frames(monkeypatch):
    params = ad.RotateExtrude.get_example_params('recessed_elbow').shape_args
    _, calls = compare_routes(
        monkeypatch, lambda: ad.RotateExtrude(*params[0], **params[1]),
        lambda shape: [shape.edge('crown', .32, profile=(name, .5)).A
                       for name in ('entry', 'recess', 'exit')],
        relative=1e-4,
    )
    assert calls == [True]


def tapered_rectangle(*, reverse=False):
    return (ad.PathBuilder(reverse=reverse).move((-4, -2)).line((4, -2), 'front')
            .line((4, 2), 'right', metadata=ad.EMPTY_ATTRS.with_fn(5))
            .line((-4, 2), 'back').build())


@pytest.mark.parametrize(('twist', 'scale', 'slices', 'reverse'), [
    (.1, (1, 1), 1, False),
    (-1, (1, 1), 16, True),
    (0, (1.35, .65), 7, True),
])
def test_transformed_polygon_preserves_surface_and_wall_normals(
        monkeypatch, twist, scale, slices, reverse):
    def shape():
        return ad.LinearExtrude(tapered_rectangle(reverse=reverse), h=7, path_fn=32,
                                twist=twist, scale=scale, slices=slices, use_polyhedrons=True)

    solid, calls = compare_routes(
        monkeypatch, shape,
        lambda shape: [shape.edge('front', .38, h=2.3, align_twist=True, align_scale=True).A],
    )
    assert calls == [True]
    mesh = solid.to_mesh64()
    assert (mesh.run_flags & 2).all()
    x, y = 0, -2
    omega = math.radians(-twist)
    sweep_derivative = [(scale[0] - 1) * x - omega * y, (scale[1] - 1) * y + omega * x, 7]
    normal = np.cross([1, 0, 0], sweep_derivative)
    normal /= np.linalg.norm(normal)
    vertices = mesh.vert_properties
    at_wall = np.all(np.isclose(vertices[:, :3], [x, y, 0], atol=1e-9), axis=1)
    assert any(np.allclose(n, normal, atol=1e-9) for n in vertices[at_wall, 3:6])


def test_combined_twist_and_anisotropic_taper_preserves_azimuth_frame(monkeypatch):
    def shape():
        outline = circle().transform(ad.tranX(-6))
        return ad.LinearExtrude(outline, h=7, twist=30, scale=(1.35, .65), slices=100,
                                path_fn=64, use_polyhedrons=True)

    solid, calls = compare_routes(
        monkeypatch, shape,
        lambda shape: [shape.azimuth(('arc', 0), -30, t_end=True, h=3.2,
                                    align_twist=True, align_scale=True).A],
    )
    assert calls == [True]
    assert (solid.to_mesh64().run_flags & 2).all()


def test_coarse_twist_retains_legacy_scad_quads(monkeypatch):
    def shape():
        outline = (ad.PathBuilder().move((-4, -2)).line((4, -2), 'front')
                   .line((4, 2)).line((-4, 2)).build())
        return ad.LinearExtrude(outline, h=7, twist=60, slices=1, path_fn=16, use_polyhedrons=True)

    _, calls = compare_routes(
        monkeypatch, shape,
        lambda shape: [shape.edge('front', .38, h=2.3, align_twist=True, align_scale=True).A],
    )
    assert calls == [False]


def test_coarse_combined_sweep_retains_legacy_diagonals(monkeypatch):
    def shape():
        path = (ad.PathBuilder().move((-4, -2)).line((4, -2), 'front')
                .line((4, 2)).line((-4, 2)).build())
        return ad.LinearExtrude(path, h=7, twist=30, scale=(1.35, .65), slices=4,
                                path_fn=16, use_polyhedrons=True)

    _, calls = compare_routes(
        monkeypatch, shape,
        lambda shape: [shape.edge('front', .38, h=2.3, align_twist=True, align_scale=True).A],
    )
    assert calls == [False]


@pytest.mark.parametrize(('twist', 'scale', 'expected'), [
    (0, (1.35, .65), True),
    (30, (1, 1), False),
])
def test_transformed_uneven_profile_preserves_selector(monkeypatch, twist, scale, expected):
    def shape():
        profile = (ad.PathBuilder().move((0, 0)).line((0, 1), 'lower')
                   .line((0, 7), 'upper').build())
        return ad.LinearExtrude(tapered_rectangle(), profile=profile, twist=twist,
                                scale=scale, slices=4, path_fn=8)

    solid, calls = compare_routes(
        monkeypatch, shape,
        lambda shape: [shape.edge('right', .38, profile=('upper', .33)).A],
    )
    assert calls == [expected]
    if expected:
        assert (solid.to_mesh64().run_flags & 2).all()


@pytest.mark.parametrize(('twist', 'scale', 'slices', 'expected'), [
    (-30, (1, 1), 1, True),
    (0, (1.35, .65), 4, True),
    (-30, (1, 1), 4, False),
])
def test_transformed_factory_preserves_uneven_layer_frames(
        monkeypatch, twist, scale, slices, expected):
    class Uneven(Square):
        def layer(self, r):
            _, outline = super().layer(r)
            return self.extent * r, outline

        def derivative(self, r, name, t):
            return 0, 0, self.extent

    def shape():
        return ad.LinearExtrude(Uneven(extent=7, schedule=(0, .17, .38, .72, 1)),
                                twist=twist, scale=scale, slices=slices, path_fn=8)

    solid, calls = compare_routes(
        monkeypatch, shape,
        lambda shape: [shape.edge('right', .3, r=.62).A],
    )
    assert calls == [expected]
    if expected:
        assert (solid.to_mesh64().run_flags & 2).all()


def test_explicit_child_extrusion_retains_renderer_route(monkeypatch):
    from anchorscad.renderer import render

    def unexpected(*args, **kwargs):
        pytest.fail('Explicit child extrusion entered the analytic polyhedron route')

    monkeypatch.setattr(analytic, 'extrusion_model', unexpected)
    shape = ad.LinearExtrude(tapered_rectangle(), h=7, twist=30, scale=(1.35, .65),
                            slices=4, use_polyhedrons=False)
    scad = render(shape.solid('sample').at()).rendered_shape.dumps()
    assert 'linear_extrude(' in scad
    assert 'polygon(' in scad
