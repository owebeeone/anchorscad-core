"""Geometry regressions for Core's native and polyhedron extrusion paths.

Run with pytest tests/extrusion_geometry_test.py. These tests deliberately
exercise the renderer through Python OpenSCAD, without launching OpenSCAD.
"""
import math

import manifold3d as m3d
import numpy as np
import pytest

import anchorscad as ad
from anchorscad import graph_model
from anchorscad.extrude import MappedPolygon, PolyhedronBuilderContext
from anchorscad.extrude_flex import LinearFlexExtrude, PathOffsetMaker, make_offset_polygon2d
from anchorscad.renderer import render
from pythonopenscad.m3dapi import M3dRenderer


FN = 32
ATTRS = ad.EMPTY_ATTRS.with_fn(FN)


@pytest.fixture(autouse=True)
def preserve_graph_numbering(monkeypatch):
    # Existing DOT snapshots depend on this process-wide node counter.
    monkeypatch.setattr(graph_model, '_num', 0)


def square(x, y, size):
    return [(x, y), (x + size, y), (x + size, y + size), (x, y + size)]


def profile(*rings, modifier=None, reverse=False):
    builder = ad.PathBuilder(multi=len(rings) > 1, path_modifier=modifier, reverse=reverse)
    for ring in rings:
        builder.move(ring[0])
        for point in ring[1:]:
            builder.line(point)
    return builder.build()


def sweep_mesh(shape, attrs=ad.EMPTY_ATTRS):
    """Extract indexed geometry from the rendered solid, merging normal splits."""
    from pythonopenscad._analytic_extrude import scad_mesh

    result = render(shape.solid('sample').at(), initial_attrs=attrs)
    result.build_mesh()
    return scad_mesh(result.rendered_shape_mesh.get_solid_manifold())


def solid_for(shape):
    model = render(shape.solid('sample').at()).rendered_shape
    solid = model.renderObj(M3dRenderer()).get_solid_manifold()
    assert solid.status() == m3d.Error.NoError
    return solid


def check_solid(solid, volume, components=1):
    # A reversed closed shell can report NoError and a negative volume.
    assert solid.volume() == pytest.approx(volume, rel=1e-6)
    pieces = solid.decompose()
    assert len(pieces) == components
    assert all(piece.volume() > 0 for piece in pieces)


def swept_volume(first_moment, angle):
    # Integrate radius over the profile. Each angular step sweeps a chord,
    # so use sin(step) instead of the ideal continuous arc angle.
    steps = FN * abs(angle) // 360
    return first_moment * steps * math.sin(math.radians(abs(angle)) / steps)


@pytest.fixture(params=[False, True], ids=['native', 'polyhedron'])
def poly(request):
    return request.param


@pytest.fixture(params=['linear', 'rotate'])
def sweep(request, poly):
    def check(path, area, first_moment, components=1):
        if request.param == 'linear':
            shape = ad.LinearExtrude(path=path, h=2, use_polyhedrons=poly)
            volume = area * 2
        else:
            shape = ad.RotateExtrude(path=path, angle=90, fn=FN, use_polyhedrons=poly)
            volume = swept_volume(first_moment, 90)
        solid = solid_for(shape)
        check_solid(solid, volume, components)
        return solid

    return check


@pytest.mark.parametrize('reverse', [False, True], ids=['ccw', 'cw'])
def test_single_outline(sweep, reverse):
    ring = square(2, 0, 4)
    sweep(profile(ring[::-1] if reverse else ring), area=16, first_moment=64)


@pytest.mark.parametrize('angle', [-360, -90, 90, 360])
def test_rotation_direction_and_seam(poly, angle):
    shape = ad.RotateExtrude(path=profile(square(2, 0, 4)), angle=angle,
                             fn=FN, use_polyhedrons=poly)
    solid = solid_for(shape)
    check_solid(solid, swept_volume(64, angle))
    bounds = {
        90: (0, 0, 0, 6, 6, 4),
        -90: (0, -6, 0, 6, 0, 4),
        360: (-6, -6, 0, 6, 6, 4),
        -360: (-6, -6, 0, 6, 6, 4),
    }
    assert solid.bounding_box() == pytest.approx(bounds[angle], abs=1e-6)


def test_hole_is_void(sweep):
    # Off-centre so a misplaced hole also changes the revolved volume.
    path = profile(square(2, 0, 4), square(2.5, 1, 2)[::-1])
    sweep(path, area=12, first_moment=64 - 4 * 3.5)


def test_disjoint_outlines(sweep):
    path = profile(square(2, 0, 2), square(6, 0, 2))
    sweep(path, area=8, first_moment=4 * (3 + 7), components=2)


def clipped_profile():
    # The existing test_remove_negx2 comb. Removing its negative-X spine
    # yields four islands spanning x=0..10 with a combined height of 25.
    ring = [(10, 0), (-20, 1), (-20, 41), (10, 40)]
    for y in (30, 20, 10):
        ring.extend([(10, y), (-10, y + 1), (-10, y - 4), (10, y - 5)])
    return profile(ring + [ring[0]], modifier=ad.PathModifier(trim_negx=True))


def test_clipping_geometry_before_extrusion():
    rings = clipped_profile().cleaned_polygons(ATTRS)
    assert len(rings) == 4
    for i, ring in enumerate(sorted(rings, key=lambda r: np.min(r[:, 1]))):
        low = 10 * i
        left_bottom = low + (0.5 if i else 1 / 3)
        left_top = low + (5.5 if i < 3 else 10 + 1 / 3)
        expected = [(10, low), (10, low + (5 if i < 3 else 10)),
                    (0, left_top), (0, left_bottom)]
        # Only cycle the starting vertex. Reversing the winding is significant.
        start = np.argmin(np.linalg.norm(ring - np.array(expected[0]), axis=1))
        np.testing.assert_allclose(np.roll(ring, -start, axis=0), expected, atol=1e-6)


def test_clipped_islands(sweep):
    sweep(clipped_profile(), area=250, first_moment=1250, components=4)


@pytest.mark.parametrize('delta', [-1, 1])
def test_mitre_offset(sweep, delta):
    path = profile(square(2, 0, 4), modifier=ad.PathModifier.with_offset(delta).mitre())
    area = (4 + 2 * delta) ** 2
    sweep(path, area=area, first_moment=4 * area)


def test_offset_split(sweep):
    # A one-unit neck disappears when the outline shrinks by one.
    ring = [(2, 0), (6, 0), (6, 1.5), (8, 1.5), (8, 0), (12, 0),
            (12, 4), (8, 4), (8, 2.5), (6, 2.5), (6, 4), (2, 4)]
    path = profile(ring, modifier=ad.PathModifier.with_offset(-1).mitre())
    sweep(path, area=8, first_moment=4 * (4 + 10), components=2)


def test_offset_erases_profile():
    path = profile(square(2, 0, 4), modifier=ad.PathModifier.with_offset(-3).mitre())
    assert len(path.cleaned_polygons(ATTRS)) == 0


@pytest.mark.parametrize('cached', [False, True], ids=['function', 'maker'])
def test_flex_round_offset(cached):
    path = profile(square(2, 0, 4))
    if cached:
        maker = PathOffsetMaker(MappedPolygon(path, ATTRS))
        ring = maker.offset_polygon(1)
    else:
        ring = make_offset_polygon2d(path, 1, PathOffsetMaker.OFFSET_ROUND, ATTRS)
    # Every point lies on a unit arc around the nearest original corner.
    distances = np.linalg.norm(np.asarray(ring)[:, None, :] - square(2, 0, 4), axis=2)
    np.testing.assert_allclose(distances.min(axis=1), 1, atol=1e-6)
    section = m3d.CrossSection([ring])
    assert section.bounds() == pytest.approx((1, -1, 7, 5))
    assert section.area() == pytest.approx(16 + 16 + FN * math.sin(math.tau / FN) / 2)


@pytest.mark.parametrize('shift', range(4))
def test_closure_does_not_cancel_xy(shift):
    ring = [(0, 0), (4, 0), (4, 4), (-1, 1)]
    path = profile(ring[shift:] + ring[:shift])
    points, = path.cleaned_polygons(ATTRS)
    assert len(points) == 4
    assert m3d.CrossSection([points]).area() == pytest.approx(12)


@pytest.mark.parametrize('tolerances', [(1e-7, 0.1), (0.1, 1e-7)])
def test_cleanup_tolerance_is_per_call(tolerances):
    path = profile([(0, 0), (2, 0.001), (4, 0), (4, 4), (0, 4)])
    shared = MappedPolygon(path, ATTRS)
    for tolerance in tolerances:
        expected = MappedPolygon(path, ATTRS).cleaned(tolerance)
        assert len(expected) == (5 if tolerance == 1e-7 else 4)
        np.testing.assert_allclose(shared.cleaned(tolerance), expected)


def test_identity_keeps_trim_and_reversal():
    path = profile([(-2, 0), (4, 0), (4, 4), (-2, 4)],
                   modifier=ad.PathModifier(trim_negx=True), reverse=True)
    transformed = path.transform()
    points, = transformed.cleaned_polygons(ATTRS)
    assert np.min(points[:, 0]) == pytest.approx(0)
    assert m3d.CrossSection([points]).area() == pytest.approx(16)
    np.testing.assert_allclose(transformed.points(ATTRS), path.points(ATTRS))


@pytest.mark.parametrize('reverse', [False, True])
def test_point_metadata_matches_traversal(reverse):
    points, _, mapping = profile(square(0, 0, 4), reverse=reverse).polygon_with_maps(ATTRS)
    np.testing.assert_allclose([entry.point for entry in mapping], points)


def test_segment_direction_is_translation_invariant():
    path = (ad.PathBuilder().move((5, 5))
            .line((9, 5), direction_override=(4, 0)).build())
    samples = path.points(ad.EMPTY_ATTRS.with_fn(10).with_segment_lines(True))
    np.testing.assert_allclose(samples, np.linspace((5, 5), (9, 5), 11))


def test_trim_multiple_contours():
    path = profile(square(-5, 0, 2), square(3, 0, 2),
                   modifier=ad.PathModifier(trim_negx=True))
    solid = solid_for(ad.LinearExtrude(path=path, h=1, use_polyhedrons=False))
    check_solid(solid, 4)
    assert solid.bounding_box() == pytest.approx((3, 0, 0, 5, 2, 1))


@pytest.mark.parametrize('delta', [0.5, 1])
def test_offset_contracts_hole(delta):
    path = profile(square(1, 0, 4), square(2, 1, 2)[::-1],
                   modifier=ad.PathModifier.with_offset(delta).mitre())
    solid = solid_for(ad.LinearExtrude(path=path, h=1, use_polyhedrons=False))
    check_solid(solid, (4 + 2 * delta) ** 2 - (2 - 2 * delta) ** 2)


@pytest.mark.parametrize('closed', [False, True], ids=['implicit', 'explicit'])
@pytest.mark.parametrize('rotate', [False, True], ids=['linear', 'revolution'])
def test_closed_hollow_profile(poly, closed, rotate):
    outer = [(1, 0), (5, 0), (5, 4), (1, 4)]
    hole = [(2, 1), (2, 3), (4, 3), (4, 1)]
    if closed:
        outer.append(outer[0])
        hole.append(hole[0])
    path = profile(outer, hole)
    if rotate:
        shape = ad.RotateExtrude(path=path, angle=360, fn=16, use_polyhedrons=poly)
        # Full revolution encloses a separate inner shell.
        volume = 12 * 3 * 16 * math.sin(math.tau / 16)
    else:
        shape = ad.LinearExtrude(path=path, h=1, use_polyhedrons=poly)
        volume = 12
    solid = solid_for(shape)
    assert solid.volume() == pytest.approx(volume, rel=1e-6)
    # A small box centred inside the intended cavity must contain no material.
    probe = m3d.Manifold.cube((0.2, 0.2, 0.2), center=True)
    centre = (3, 0, 2) if rotate else (3, 2, 0.5)
    assert (solid ^ probe.translate(centre)).is_empty()


@pytest.mark.parametrize('distance, volume', [(-10, 0), (-2, 8), (2, 16)])
def test_cut_plane_intersection(poly, distance, volume):
    path = (ad.PathBuilder().move((1, 0)).line((5, 0), name='side')
            .line((5, 4)).line((1, 4)).build())
    plane = ad.surface_args('side', post=ad.tranZ(distance))
    shape = ad.LinearExtrude(path=path, h=1, use_polyhedrons=poly, cut_planes=(plane,))
    solid = solid_for(shape)
    assert solid.is_empty() == (volume == 0)
    assert solid.volume() == pytest.approx(volume, abs=1e-6)


def test_flex_contraction():
    maker = PathOffsetMaker(MappedPolygon(profile(square(2, 0, 4)), ATTRS))
    ring = maker.offset_polygon(-0.6)
    assert m3d.CrossSection([ring]).bounds() == pytest.approx((2.6, 0.6, 5.4, 3.4))


@pytest.mark.parametrize('angle', [-360, -90, 90, 360])
def test_negative_radius_winding(poly, angle):
    shape = ad.RotateExtrude(path=profile(square(-6, 0, 4)), angle=angle,
                             fn=FN, use_polyhedrons=poly)
    solid = solid_for(shape)
    check_solid(solid, swept_volume(64, angle))
    if abs(angle) == 90:
        y = (-6, 0) if angle > 0 else (0, 6)
        assert solid.bounding_box() == pytest.approx((-6, y[0], 0, 0, y[1], 4), abs=1e-6)


@pytest.mark.parametrize('rotated', [False, True])
def test_erased_profile_renders_empty(poly, rotated):
    path = profile(square(2, 0, 4), modifier=ad.PathModifier.with_offset(-3).mitre())
    shape = ad.RotateExtrude if rotated else ad.LinearExtrude
    assert solid_for(shape(path=path, use_polyhedrons=poly)).is_empty()


def test_island_inside_hole(sweep):
    path = profile(square(2, 0, 6), square(3, 1, 4)[::-1], square(4, 2, 2))
    sweep(path, area=24, first_moment=120, components=2)


def test_flex_hollow(poly):
    path = profile(square(2, 0, 4), square(3, 1, 2)[::-1])
    check_solid(solid_for(LinearFlexExtrude(path=path, h=2, use_polyhedrons=poly)), 24)


def test_single_ring_flex_rejects_lost_contours():
    path = profile(square(2, 0, 4), square(3, 1, 2)[::-1])
    with pytest.raises(ValueError, match='single input contour'):
        PathOffsetMaker(MappedPolygon(path, ATTRS)).offset_polygon(0.2)
    maker = PathOffsetMaker(MappedPolygon(profile(square(2, 0, 4)), ATTRS))
    with pytest.raises(ValueError, match='got 0'):
        maker.offset_polygon(-3)
    # A collapsed offset must not replace the original cached section.
    np.testing.assert_allclose(m3d.CrossSection([maker.offset_polygon(0)]).bounds(), (2, 0, 6, 4))


def test_transformed_multi_path_with_metadata(sweep):
    path = profile(square(2, 0, 2), square(6, 0, 2), reverse=True)
    moved = path.transform(ad.tranX(1), metadata=ATTRS)
    sweep(moved, area=8, first_moment=48, components=2)


def test_direction_override_does_not_move_anchors():
    path = (ad.PathBuilder().move((5, 5))
            .line((9, 5), name='edge', direction_override=(0, 2)).build())
    edge = path.get_node('edge')
    np.testing.assert_allclose(edge.direction(0.5), (0, 2))
    np.testing.assert_allclose(edge.position(0.5), (7, 5))


def test_closure_index_remapped_inside_layer():
    points = np.asarray([(0, 0), (9, 9), (1, 0), (1, 1)])
    context = PolyhedronBuilderContext(points, (3, 0, 2, 3))
    np.testing.assert_allclose([context.vec_points[i].A[:2] for i in context.vec_path],
                               points[[3, 0, 2]])


@pytest.mark.parametrize('mirror', [True, False], ids=['mirror', 'identity'])
def test_arc_transform(poly, mirror):
    metadata = None if mirror else ad.EMPTY_ATTRS.with_fn(4)
    path = (ad.PathBuilder().move((2, 0)).arc_centre_sweep((0, 0), 90, metadata=metadata)
            .line((0, 0)).build())
    factor = -1 if mirror else 1
    transformed = path.transform(ad.scale([factor, 1, 1])) if mirror else path.transform()
    np.testing.assert_allclose(transformed.points(ATTRS), path.points(ATTRS) * (factor, 1),
                               atol=1e-10)
    volumes = [solid_for(ad.LinearExtrude(path=p, h=1, fn=FN, use_polyhedrons=poly)).volume()
               for p in (path, transformed)]
    assert volumes[1] == pytest.approx(volumes[0])


def check_redundant_cut(poly, path, **options):
    plane = ad.surface_args('side', post=ad.tranZ(100))
    plain, cut = [solid_for(ad.LinearExtrude(path=path, cut_planes=cuts,
                                            use_polyhedrons=poly, **options))
                  for cuts in ((), (plane,))]
    assert cut.bounding_box() == pytest.approx(plain.bounding_box(), abs=1e-6)
    assert cut.volume() == pytest.approx(plain.volume(), rel=1e-6)


def test_redundant_cut_preserves_arc(poly):
    path = (ad.PathBuilder().move((1, 0)).line((5, 0), name='side')
            .arc_tangent_point((1, 0), angle=90).build())
    check_redundant_cut(poly, path, h=1, path_fn=64, fn=5)


@pytest.mark.parametrize('slices', [1, 4])
def test_redundant_cut_preserves_twist(poly, slices):
    path = (ad.PathBuilder().move((2, 0)).line((6, 0), name='side')
            .line((6, 4)).line((2, 4)).build())
    check_redundant_cut(poly, path, h=4, twist=90, slices=slices)


@pytest.mark.parametrize('scale,volume', [((0, 0), 32 / 3), ((0, 1), 16), ((1, 0), 16)])
def test_collapsed_tip(poly, scale, volume):
    shape = ad.LinearExtrude(path=profile(square(-2, -2, 4)), h=2,
                             scale=scale, use_polyhedrons=poly)
    check_solid(solid_for(shape), volume)


def test_twist_closure_invariance(poly):
    ring = [(1, 0), (1, 4), (5, 4), (5, 0)]

    def twist(points):
        return solid_for(ad.LinearExtrude(path=profile(points), h=10, fn=8,
                                          slices=5, twist=90, use_polyhedrons=poly))

    reference = twist(ring + [ring[0]])
    cross_section = reference.slice(1)
    for i in range(4):
        shifted = ring[i:] + ring[:i]
        for points in (shifted, shifted + [shifted[0]]):
            solid = twist(points)
            assert solid.volume() == pytest.approx(reference.volume(), rel=1e-6)
            section = solid.slice(1)
            assert (section - cross_section).area() + (cross_section - section).area() < 1e-5


@pytest.mark.parametrize('scale,expected', [((1, 1), 32), ((0, 0), 32 / 3), ((0, 1), 16)])
def test_scad_face_orientation(scale, expected):
    """SCAD uses clockwise faces viewed from outside, opposite to Manifold."""
    import ast
    import re

    shape = ad.LinearExtrude(path=profile(square(-2, -2, 4)), h=2,
                             scale=scale, use_polyhedrons=True)
    model = render(shape.solid('orientation').at()).rendered_shape
    scad = str(model)
    call = re.search(r'polyhedron\(.*?\);', scad, re.S)
    assert call
    args = {kw.arg: ast.literal_eval(kw.value)
            for kw in ast.parse(call[0]).body[0].value.keywords}
    points = np.array(args['points'])
    # Fan integration gives signed volume, independently of the backend.
    volume = 0
    for face in args['faces']:
        a, *rest = points[face]
        for b, c in zip(rest, rest[1:]):
            volume += np.dot(a, np.cross(b, c)) / 6
    assert volume == pytest.approx(-expected)
    check_solid(model.renderObj(M3dRenderer()).get_solid_manifold(), expected)
    assert str(model) == scad
