"""Exercise profiled sweeps through both the mesh builder and the solid renderer."""
from dataclasses import replace
from pathlib import Path
from runpy import run_path
from types import SimpleNamespace

import numpy as np
import pytest

import anchorscad as ad
from anchorscad import graph_model
from anchorscad.extrude import _profile_mesh
from anchorscad.renderer import render
from tests.extrusion_geometry_test import profile, square, solid_for, check_solid, swept_volume

examples = run_path(str(Path(__file__).parents[1] / 'docs' / 'profiled_extrusions.py'))


@pytest.fixture(autouse=True)
def preserve_graph_numbering(monkeypatch):
    monkeypatch.setattr(graph_model, '_num', 0)


def mesh(shape, attrs=ad.EMPTY_ATTRS):
    renderer = SimpleNamespace(get_current_attributes=lambda: attrs)
    return _profile_mesh(shape, renderer, isinstance(shape, ad.RotateExtrude))


@pytest.mark.parametrize('kind', [ad.LinearExtrude, ad.RotateExtrude])
@pytest.mark.parametrize('with_profile', [True, False])
def test_register_original_paths(kind, with_profile):
    path = profile(square(2, 0, 4))
    offsets = profile([(0, 0), (0, 45)]) if with_profile else None
    shape = kind(path, profile=offsets, use_polyhedrons=False)
    paths = list(render(shape.solid('sample').at()).paths.paths)
    assert paths[0] is path
    if with_profile:
        assert len(paths) == 2 and paths[1] is offsets
    else:
        assert len(paths) == 1
        assert (shape.h if kind is ad.LinearExtrude else shape.angle) == (100 if kind is ad.LinearExtrude else 360)


def test_rounded_box():
    shape = examples['rounded_box']()
    assert shape.h == 40
    points, faces = mesh(shape)
    assert np.unique(points[:, 2], return_counts=True)[1].tolist() == [4] + [44] * 18 + [4]
    assert faces.shape == (1596, 3)
    solid = solid_for(shape)
    assert solid.bounding_box() == pytest.approx((-36, -25, 0, 36, 25, 40))
    assert solid.volume() == pytest.approx(128713, rel=1e-4)


def test_ribbed_torus():
    shape = examples['ribbed_torus']()
    points, faces = mesh(shape)
    assert faces.shape == (2 * 576 * 64, 3)
    x, y, z = points.T
    radii = np.hypot(np.hypot(x, y) - 36, z)
    np.testing.assert_allclose(radii, 10 + np.sin(24 * np.arctan2(y, x)), atol=1e-9)
    solid = solid_for(shape)
    assert solid.num_vert() == 576 * 64
    assert solid.genus() == 1
    assert solid.volume() == pytest.approx(2 * np.pi**2 * 36 * 100.5, rel=.003)


@pytest.mark.parametrize('angle', [-360, -90, 90, 360])
@pytest.mark.parametrize('x', [-6, 2])
def test_rotation_winding(x, angle):
    shape = ad.RotateExtrude(profile(square(x, 0, 4), reverse=True), fn=32, path_fn=7,
                             profile=profile([(0, 0), (0, angle)]), use_polyhedrons=False)
    assert shape.angle == angle
    check_solid(solid_for(shape), swept_volume(64, angle))


@pytest.mark.parametrize('fn,profile_fn,op_fn,expected', [
    (None, None, None, 6), (7, None, None, 7), (7, 8, None, 8), (7, 8, 9, 9)])
def test_sampling_precedence(fn, profile_fn, op_fn, expected):
    offsets = (ad.PathBuilder().move((0, 0))
               .qspline([(1, 5), (0, 10)], metadata=ad.EMPTY_ATTRS.with_fn(op_fn)).build())
    shape = ad.LinearExtrude(profile(square(2, 0, 4)), fn=fn, path_fn=12,
                             profile=offsets, profile_fn=profile_fn)
    points, _ = mesh(shape, ad.EMPTY_ATTRS.with_fn(6))
    assert len(np.unique(points[:, 2])) == expected + 1


def test_twist_and_scale_follow_height():
    shape = ad.LinearExtrude(profile(square(2, 0, 4)), twist=90, slices=4, scale=(2, 1),
                             profile=profile([(0, 0), (0, 1), (0, 10)]))
    points, faces = mesh(shape)
    heights = np.unique(points[:, 2])
    assert heights == pytest.approx([0, 1, 3.25, 5.5, 7.75, 10])
    step = len(points) // len(heights)
    for i, h in enumerate(heights):
        a = np.deg2rad(-9 * h)
        assert points[i * step] == pytest.approx(
            [2 * (1 + h / 10) * np.cos(a), 2 * np.sin(a), h], abs=1e-9)
    # Corresponding local vertices stay connected even as the outline turns.
    assert any(0 in face and step in face for face in faces)
    assert solid_for(shape).volume() > 0


def test_edge_positions_and_slope():
    path = ad.PathBuilder().move((2, 0)).line((6, 0), 'base').line((6, 4)).line((2, 4)).build()
    offsets = profile([(0, 0), (1, 90)])
    linear = ad.LinearExtrude(path, profile=offsets)
    frame = linear.edge('base', .5, rh=.5, align_scale=True, align_twist=True).A
    assert frame[:3, 3] == pytest.approx([4, -.5, 45])
    assert frame[:3, 2] @ [0, -1, 90] == pytest.approx(0)
    rotated = ad.RotateExtrude(path, angle=ad.angle(90), profile=offsets)
    assert rotated.edge('base', .5, ex_end=True).A[:3, 3] == pytest.approx([0, 4, -1])
    assert rotated.edge('base', .5, 90, apply_offset=False).A[:3, 3] == pytest.approx([0, 4, 0])
    with pytest.raises(ValueError, match='outside'):
        linear.edge('base', h=91)


def test_negative_height_and_reversed_profile():
    shape = ad.LinearExtrude(profile(square(0, 0, 4)), profile=profile([(0, -3), (0, 0)], reverse=True))
    check_solid(solid_for(shape), 48)


def test_reject_invalid_profiles():
    path = profile(square(2, 0, 4))
    with pytest.raises(ValueError, match='conflicts'):
        ad.LinearExtrude(path, 100, profile=profile([(0, 0), (0, 5)]))
    with pytest.raises(ValueError, match='conflicts'):
        ad.RotateExtrude(path, 360, profile=profile([(0, 0), (0, 90)]))
    for points, error in [
            ([(0, 1), (0, 90)], 'start'), ([(0, 0), (1, 360)], 'seam'),
            ([(0, 0), (0, 361)], 'one turn'), ([(0, 0), (0, 50), (0, 40)], 'retraces'),
            ([(0, 0), (2, 90)], 'axis'), ([(0, 0), (-3, 90)], 'outline')]:
        with pytest.raises(ValueError, match=error):
            mesh(ad.RotateExtrude(path, profile=profile(points)))
    with pytest.raises(ValueError, match='single outline'):
        mesh(ad.LinearExtrude(profile(square(0, 0, 4), square(1, 1, 1)),
                              profile=profile([(0, 0), (0, 1)])))


def test_angular_refinement_keeps_corner_and_uses_renderer_fn():
    offsets = profile([(0, 0), (-1, -7), (0, -90)])
    shape = ad.RotateExtrude(profile(square(2, 0, 4)), profile=offsets, path_fn=5)
    points, _ = mesh(shape, ad.EMPTY_ATTRS.with_fn(72))
    angles = np.unique(np.round(np.degrees(np.arctan2(points[:, 1], points[:, 0])), 8))
    assert -7 in angles
    assert max(np.diff(angles)) <= 5
    assert solid_for(shape).volume() > 0


def test_profile_preserves_line_segmentation_and_base_modifier():
    path = profile(square(2, 0, 4), modifier=ad.PathModifier.with_offset(1).mitre())
    shape = ad.LinearExtrude(path, profile=profile([(0, 0), (-1, 6)]), profile_fn=3, path_fn=8)
    points, _ = mesh(shape, ad.EMPTY_ATTRS.with_segment_lines(True))
    assert np.unique(points[:, 2]) == pytest.approx([0, 2, 4, 6])
    for z in (0, 2, 4, 6):
        x = points[points[:, 2] == z, 0]
        assert np.ptp(x) == pytest.approx(6 - z / 3)
    check_solid(solid_for(shape), 152)


def test_reject_multiple_profile_paths_and_degenerate_outline():
    path = profile(square(2, 0, 4))
    with pytest.raises(ValueError, match='one finite open profile'):
        mesh(ad.LinearExtrude(path, profile=profile([(0, 0), (0, 2)], [(1, 3), (0, 4)])))
    with pytest.raises(ValueError, match='Degenerate'):
        mesh(ad.LinearExtrude(profile([(2, 0), (6, 4), (2, 4), (6, 0)]),
                              profile=profile([(0, 0), (0, 4)])))


@pytest.mark.parametrize('kind,name', [(ad.LinearExtrude, 'twisted_groove'),
                                       (ad.RotateExtrude, 'recessed_elbow')])
def test_standard_surface_examples(kind, name):
    assert name in kind.examples()
    maker, part = kind.example(name)
    assert not part.has_anchor('surface')
    entries = kind.EXAMPLES_EXTENDED[name].anchors
    assert len(entries) == 2
    for entry in entries:
        assert entry.name == ('front' if kind is ad.LinearExtrude else 'crown')
        assert entry.label == f"{entry.name!r}, {entry.pargs[1]}, profile={entry.kwds['profile']!r}"
        named = part.at(*entry.pargs, **entry.kwds)
        explicit = part.at('edge', *entry.pargs, **entry.kwds)
        np.testing.assert_allclose(named.A, explicit.A)
        assert entry.label_anchor is None and entry.scale_anchor is None
        assert entry.label in maker.entries
    result = render(maker)
    result.build_mesh()
    assert result.rendered_shape_mesh.get_solid_manifold().volume() > 0


def test_groove_branches_and_ledge():
    _, part = ad.LinearExtrude.example('twisted_groove')
    a, b = [part.at('front', .5, profile=('groove', t)).A for t in (.1, .3)]
    assert a[2, 3] == pytest.approx(b[2, 3])
    assert np.linalg.norm(a[:3, 3] - b[:3, 3]) == pytest.approx(30)
    assert a[2, 2] == pytest.approx(np.sqrt(3) / 2)
    assert b[2, 2] == pytest.approx(np.sqrt(3) / 2)
    with pytest.raises(ValueError, match='Ambiguous'):
        part.edge('front', .5, h=a[2, 3])
    with pytest.raises(ValueError, match='ledge'):
        part.edge('front', .5, h=135)
    assert part.edge('front', .5, h=60).A[:3, 3] == pytest.approx(
        part.edge('front', .5, profile=('lower', 60/135)).A[:3, 3])
    for name, sign in [('lip', 1), ('shelf', -1)]:
        assert part.edge('front', .5, profile=(name, .5)).A[:3, 2] == pytest.approx([0, 0, sign])


@pytest.mark.parametrize('fn', [60, 100])
def test_groove_inset_corner_correspondence(fn):
    _, part = ad.LinearExtrude.example('twisted_groove')
    straight = replace(part, twist=0, cut_planes=(), profile_fn=fn)
    offsets, heights = straight.profile.points(ad.EMPTY_ATTRS.with_fn(fn)).T
    assert np.any(np.diff(heights) < 0)
    points, faces = mesh(straight)
    assert points[:, 2] == pytest.approx(np.repeat(heights, 3))
    directions = points[:, :2] / np.linalg.norm(points[:, :2], axis=1)[:, None]
    ids = np.argmax(directions @ directions[:3].T, axis=1)
    assert all(len(set(ids[face])) == 2 for face in faces[:-2])
    r = 150 + offsets
    volume = np.sqrt(3) * np.sum(np.diff(heights) * (r[:-1]**2 + r[:-1]*r[1:] + r[1:]**2))
    check_solid(solid_for(straight), volume)
    twisted = solid_for(replace(part, cut_planes=(), profile_fn=fn))
    assert twisted.genus() == 0
    assert twisted.volume() == pytest.approx(volume, rel=.0002)


@pytest.mark.parametrize('rotational', [False, True])
def test_surface_matches_transformed_tangents(rotational):
    if rotational:
        _, part = ad.RotateExtrude.example('recessed_elbow')
        edge, segment = 'crown', 'entry'
    else:
        _, part = ad.LinearExtrude.example('twisted_groove')
        part = replace(part, scale=(1.4, .65))
        edge, segment = 'front', 'groove'

    def frame(t, u):
        return part.at(edge, t, profile=(segment, u)).A

    t, u = .28, .34
    axes = frame(t, u)[:3, :3]
    du = (frame(t + 1e-5, u) - frame(t - 1e-5, u))[:3, 3]
    dv = (frame(t, u + 1e-5) - frame(t, u - 1e-5))[:3, 3]
    outward = np.cross(du, dv)
    np.testing.assert_allclose(axes.T @ axes, np.eye(3), atol=1e-10)
    assert np.linalg.det(axes) == pytest.approx(1)
    assert axes[:, 0] == pytest.approx(du / np.linalg.norm(du), abs=1e-8)
    assert axes[:, 2] == pytest.approx(outward / np.linalg.norm(outward), abs=1e-8)


@pytest.mark.parametrize('sign', [1, -1])
def test_rotated_ledge_and_reverse_step(sign):
    outline = (ad.PathBuilder().move((10, 0)).line((20, 0), 'bottom')
               .line((20, 10), 'outer').line((10, 10)).build())
    offsets = (ad.PathBuilder().move((0, 0)).line((0, sign*30), 'first')
               .line((-1, sign*30), 'ledge').line((-2, sign*25), 'return')
               .line((-3, sign*50), 'last').build())
    shape = ad.RotateExtrude(outline, profile=offsets, fn=120)
    assert solid_for(shape).volume() > 0
    a = shape.at('outer', .5, profile=('ledge', .5)).A
    assert a[:3, 2] == pytest.approx([-.5, sign*np.sqrt(3)/2, 0], abs=1e-9)
    with pytest.raises(ValueError, match='Ambiguous'):
        shape.edge('outer', .5, angle=sign*27)
    assert shape.edge('outer', .5, angle=sign*10).A[:3, 3] == pytest.approx(
        shape.at('outer', .5, profile=('first', 1/3)).A[:3, 3])


@pytest.mark.parametrize('kind', [ad.LinearExtrude, ad.RotateExtrude])
def test_profile_keyword_requires_a_unique_selector(kind):
    outline = (ad.PathBuilder().move((2, 0)).line((6, 0), 'front')
               .line((6, 4)).line((2, 4)).build())
    plain = kind(outline)
    np.testing.assert_allclose(plain.at('front', .5).A, plain.at('edge', 'front', .5).A)
    with pytest.raises(ValueError, match='no profile'):
        plain.at('front', .5, profile=('step', .5))
    part = kind(outline, profile=ad.PathBuilder().move((0, 0)).line((-1, 30), 'step').build())
    with pytest.raises(ValueError, match='alone'):
        part.at('front', .5, 10, profile=('step', .5))
    for selector in ['step', ('step', 1.1), ('missing', .5)]:
        with pytest.raises(ValueError):
            part.at('front', .5, profile=selector)



@pytest.mark.parametrize("radius", [0, 3])
def test_box_profile_preserves_height_and_cage(radius):
    from anchorscad_models.basic.box_side_bevels import BoxSideBevels

    size = (30, 20, 10)
    bevel = profile([(-1, 0), (0, 1), (0, 8), (-2, 10)])
    plain = BoxSideBevels(size, bevel_radius=radius, fn=24)
    box = BoxSideBevels(size, bevel_radius=radius, fn=24, profile=bevel)
    for face in range(6):
        np.testing.assert_allclose(box.at("face_centre", face).A, plain.at("face_centre", face).A)
    solid = solid_for(box)
    assert solid.bounding_box() == pytest.approx((-15, -10, -5, 15, 10, 5))
    assert solid.slice(-4.75).bounds() == pytest.approx((-14.25, -9.25, 14.25, 9.25))
    assert solid.slice(4.75).bounds() == pytest.approx((-13.25, -8.25, 13.25, 8.25))
