"""Factory sampling, stitching and continuous anchor frames."""
from pathlib import Path
from runpy import run_path

import numpy as np
import pytest

import anchorscad as ad
from anchorscad import graph_model
from tests.extrusion_geometry_test import check_solid, solid_for, sweep_mesh

examples = run_path(str(Path(__file__).parents[1] / 'docs' / 'path_factory.py'))
RibbedTube = examples['RibbedTube']


@pytest.fixture(autouse=True)
def preserve_graph_numbering(monkeypatch):
    monkeypatch.setattr(graph_model, '_num', 0)


class Square(ad.PathFactory):
    def __init__(self, extent=10, schedule=(0, .25, 1)):
        self.extent = extent
        self.schedule = schedule
        self.evaluated = []

    def samples(self, attrs, *, twist=0, scale=(1, 1), slices=1):
        self.settings = attrs, twist, scale, slices
        return iter(self.schedule)

    def layer(self, r):
        self.evaluated.append(r)
        path = (ad.PathBuilder().move((5, 0)).line((9, 0), 'front')
                .line((9, 4), 'right').line((5, 4), 'back').build())
        return self.extent * r * r, path

    def derivative(self, r, name, t):
        return 0, 0, 2 * r * self.extent


def test_required_contract():
    assert ad.PathFactory.__abstractmethods__ == {'layer', 'samples', 'derivative'}

    class Incomplete(ad.PathFactory):
        samples = Square.samples
        layer = Square.layer

    with pytest.raises(TypeError, match='derivative'):
        Incomplete()


def test_exact_schedule_and_physical_transforms():
    factory = Square()
    shape = ad.LinearExtrude(factory, twist=90, scale=(2, .5), slices=150,
                             fn=9, path_fn=3, use_polyhedrons=False)
    factory.evaluated.clear()
    vertices, _ = sweep_mesh(shape, ad.EMPTY_ATTRS.with_fn(11).with_fs(2))
    assert set(factory.schedule) <= set(factory.evaluated)
    attrs, twist, scale, slices = factory.settings
    assert (attrs.fn, attrs.fs, twist, scale, slices) == (9, 2, 90, (2, .5), 150)
    assert {0, .625, 10} <= set(vertices[:, 2])
    a = np.deg2rad(-90 / 16)
    expected = [5 * np.cos(a) * 1.0625, 5 * np.sin(a) * .96875, .625]
    assert np.any(np.all(np.isclose(vertices, expected), axis=1))
    assert shape.has_anchor('front') and 'front' in shape.anchor_names()
    check_solid(solid_for(ad.LinearExtrude(Square(), use_polyhedrons=False)), 160)


@pytest.mark.parametrize('kind,extent', [(ad.LinearExtrude, -10), (ad.RotateExtrude, -90)])
def test_physical_position_lookup(kind, extent):
    shape = kind(Square(extent))
    expected = shape.at('right', .5, r=.6).A
    np.testing.assert_allclose(shape.at('edge', 'right', .5, extent * .36).A, expected, atol=1e-9)
    assert solid_for(shape).volume() > 0


@pytest.mark.parametrize('key', ['part', 'torus'])
def test_exact_derivative_and_azimuth_between_samples(key):
    shape = examples[key]
    solid = solid_for(shape)
    assert solid.volume() > 0
    if key == 'torus':
        assert solid.genus() == 1
        # The analytic backend may refine the factory schedule. Every
        # requested section remains and the finished solid retains its volume.
        assert solid.num_vert() >= 24 * 16 * 64
        assert solid.volume() == pytest.approx(2 * np.pi**2 * 36 * 100.5, rel=.005)

    def frame(t, r):
        return shape.at('top', t, r=r).A

    t, r = .25, .3712
    actual = frame(t, r)
    np.testing.assert_allclose(shape.at('azimuth', 'top', az_angle=45, r=r).A, actual)
    step = 1e-6
    du = (frame(t + step, r) - frame(t - step, r))[:3, 3]
    dv = (frame(t, r + step) - frame(t, r - step))[:3, 3]
    normal = np.cross(du, dv) * (-1 if key == 'torus' else 1)
    assert actual[:3, 0] == pytest.approx(du / np.linalg.norm(du), abs=1e-7)
    assert actual[:3, 2] == pytest.approx(normal / np.linalg.norm(normal), abs=1e-7)
    assert np.linalg.det(actual[:3, :3]) == pytest.approx(1)


def test_unique_parameter_on_a_ledge():
    class Ledge(Square):
        def layer(self, r):
            x = 9 - r
            path = (ad.PathBuilder().move((5+r, r)).line((x, r), 'front')
                    .line((x, 4-r), 'right').line((5+r, 4-r), 'back').build())
            return min(4*r, 1) + max(4*r - 3, 0), path

        def derivative(self, r, name, t):
            xy = {"front": (1 - 2*t, 1), "right": (-1, 1 - 2*t), "back": (-1 + 2*t, -1)}
            return (*xy[name], 0 if .25 < r < .75 else 4)

    part = ad.LinearExtrude(Ledge(schedule=(0, .25, .75, 1)))
    assert solid_for(part).volume() > 0
    with pytest.raises(ValueError, match='Ambiguous'):
        part.at('right', .5, h=1)
    for r in (.3, .6):
        frame = part.at('right', .5, r=r).A
        assert frame[:3, 3] == pytest.approx([9 - r, 2, 1])
        assert frame[:3, 2] == pytest.approx([0, 0, 1])


@pytest.mark.parametrize('schedule', [(0, .5), (.1, 1), (0, .7, .5, 1), (0, 0, 1)])
def test_invalid_schedule(schedule):
    with pytest.raises(ValueError, match='samples'):
        solid_for(ad.LinearExtrude(Square(schedule=schedule)))


def test_factory_conflicts_and_bad_seam():
    with pytest.raises(ValueError, match='combined'):
        ad.LinearExtrude(Square(), profile=ad.PathBuilder().move((0, 0)).line((0, 10)).build())
    with pytest.raises(ValueError, match='conflicts'):
        ad.RotateExtrude(Square(90), angle=180)
    class OpenLoop(RibbedTube):
        def layer(self, r):
            return self.extent * r, super().layer(r / 4)[1]

    with pytest.raises(ValueError, match='seam'):
        solid_for(ad.RotateExtrude(OpenLoop(360, ribs=1)))
    with pytest.raises(ValueError, match='between'):
        ad.LinearExtrude(Square()).at('front', .5, r=1.1)
    with pytest.raises(ValueError, match='alone'):
        ad.LinearExtrude(Square()).at('front', .5, r=.5, h=5)


def test_changing_vertex_counts_and_negative_loop():
    class Changing(RibbedTube):
        def boundaries(self, r):
            # Force an extra sample on one section of the periodic sweep.
            return {'detail': ('top', .31)} if r == .5 else {}

    shape = ad.RotateExtrude(Changing(-360, ribs=1), fn=16, path_fn=8, use_polyhedrons=False)
    points, faces = sweep_mesh(shape)
    angles = np.round(np.arctan2(points[:, 1], points[:, 0]), 8)
    _, sizes = np.unique(angles, return_counts=True)
    assert set(sizes) == {16, 17}
    assert len(faces) == 2 * len(points)
    solid = solid_for(shape)
    assert solid.genus() == 1 and solid.volume() > 0


def test_spiral_creases_survive_ribbing_and_wraparound():
    spiral = run_path(str(Path(__file__).parents[1] / 'docs' / 'spiral_factory.py'))
    factory = spiral['RoundSpiralFactory'](turns=2, ribs=1, steps=12)
    shape = ad.RotateExtrude(factory, fn=24, path_fn=16)
    points, faces = sweep_mesh(shape)
    assert len(faces) == 2 * len(points)
    # Recover each placed crease from its analytic endpoint, independent of
    # backend refinement, vertex ordering and split normals.
    theta = np.arctan2(points[:, 1], points[:, 0])
    layers = np.unique(np.round((theta / (2 * np.pi)) % 1, 12))
    assert len(layers) >= factory.steps * factory.turns
    edges = {(i, j) for tri in faces for i, j in zip(tri, np.roll(tri, -1))}
    crease = np.zeros(len(points), dtype=bool)
    for t in (0, 1):
        ids = []
        for r in layers:
            angle, path = factory.layer(r)
            x, z = path.get_node('tube').base_position(t)
            a = np.deg2rad(angle)
            expected = [x * np.cos(a), x * np.sin(a), z]
            i, = np.flatnonzero(np.linalg.norm(points - expected, axis=1) < 1e-7)
            ids.append(i)
        crease[ids] = True
        for i, j in zip(ids, np.roll(ids, -1)):
            assert (i, j) in edges and (j, i) in edges
    radius = np.hypot(np.hypot(points[:, 0], points[:, 1]) - factory.major, points[:, 2])
    tube = np.isclose(radius, factory.tube + factory.rib * np.sin(theta))
    bead = ~tube
    assert bead.any() and np.all(tube[crease])
    assert not np.any((tube & ~crease)[faces].any(axis=1) & bead[faces].any(axis=1))
    assert solid_for(shape).genus() == 1


def test_partial_interior_and_mismatched_seam_boundaries():
    class Partial(Square):
        def boundaries(self, r):
            return {'corner': ('front', 0)} if r == 0 else {}

    check_solid(solid_for(ad.LinearExtrude(Partial())), 160)

    class Interior(Square):
        def boundaries(self, r):
            return {'middle': ('front', .5)}

    points, _ = sweep_mesh(ad.LinearExtrude(Interior()))
    assert set(points[(points[:, 0] == 7) & (points[:, 1] == 0), 2]) == {0, .625, 10}
    with pytest.raises(ValueError, match='features at the seam'):
        solid_for(ad.RotateExtrude(Partial(360)))


@pytest.mark.parametrize('kind', [ad.LinearExtrude, ad.RotateExtrude])
def test_only_layered_meshes_require_analytic_backend(kind, monkeypatch):
    from anchorscad import _path_extrusion

    monkeypatch.setattr(_path_extrusion, '_backend', lambda model: None)
    factory = Square(90)
    _, outline = factory.layer(0)
    offsets = ad.PathBuilder().move((0, 0)).line((0, 90)).build()
    for shape in (kind(factory), kind(outline, profile=offsets)):
        with pytest.raises(ImportError, match='pythonopenscad-path and pythonopenscad-lofter'):
            solid_for(shape)
    assert solid_for(kind(outline, use_polyhedrons=True)).volume() > 0


def test_unsupported_layered_modifier_reports_original_error():
    from dataclasses import replace

    _, outline = Square().layer(0)
    trimmed = replace(outline, path_modifier=ad.PathModifier(trim_negx=True))
    offsets = ad.PathBuilder().move((0, 0)).line((0, 10)).build()
    with pytest.raises(ValueError, match='trim'):
        solid_for(ad.LinearExtrude(trimmed, profile=offsets))
