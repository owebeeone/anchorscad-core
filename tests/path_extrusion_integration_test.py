"""Exercise the AnchorSCAD adapter through rendering, provenance, and GLB."""

import json
import struct

import numpy as np
import pytest

import anchorscad as ad
import pythonopenscad as posc
from anchorscad._path_extrusion import _backend, _outline
from anchorscad.renderer import render
from anchorscad.svg_renderer import HtmlRenderer, Segment


pytestmark = pytest.mark.skipif(_backend(posc) is None, reason="Requires the local analytic sweep backend")


class Widening(ad.PathFactory):
    def __init__(self, extent=5):
        self.extent = extent
        self.paths = {}

    def samples(self, attrs, **options):
        return (0., .5, 1.)

    def layer(self, r):
        right = 3 + r
        path = (ad.PathBuilder().move((1, 0)).line((right, 0), "front")
                .line((right, 2), "right").line((1, 2), "back")
                .line((1, 0), "left").build())
        self.paths[r] = path
        return self.extent * r, path

    def derivative(self, r, name, t):
        dx = {"front": t, "right": 1., "back": 1. - t, "left": 0.}
        return dx[name], 0., self.extent

    def boundaries(self, r):
        return {"front-right": ("front", 1.)}


def _mesh(shape):
    result = render(shape.solid("sweep").at())
    result.build_mesh()
    solid = result.rendered_shape_mesh.get_solid_manifold()
    mesh = solid.to_mesh64()
    assert solid.volume() > 0 and (mesh.run_flags & 2).all()
    return result, mesh.vert_properties


def _at(data, point):
    hit = np.all(np.isclose(data[:, :3], point, atol=1e-7), axis=1)
    return data[hit, 3:6]


def test_factory_uses_supplied_corner_normals_and_original_svg_paths(tmp_path, monkeypatch):
    # Leave the global SVG sequence intact for subsequent snapshot tests.
    monkeypatch.setattr(Segment, "curr_idx", 0)
    factory = Widening()
    result, data = _mesh(ad.LinearExtrude(factory))
    point = [3.5, 0., 2.5]
    slope = np.array([1, 0, -.2])
    slope /= np.linalg.norm(slope)
    normals = _at(data, point)
    assert len(normals) == 2
    assert any(np.allclose(normal, [0, -1, 0]) for normal in normals)
    assert any(np.allclose(normal, slope) for normal in normals)

    # Only rendered sections enter the SVG collection. Lookahead probes do
    # not. Each collected path still has its original primitive and call site.
    assert len(result.paths.paths) == 3
    for r in (0., .5, 1.):
        path = factory.paths[r]
        assert any(candidate is path for candidate in result.paths.paths)
        assert "sweep" in result.paths.paths[path].anchor_paths[0].to_path()
    svg = tmp_path / "paths.html"
    HtmlRenderer(result.paths.paths).write(svg)
    text = svg.read_text()
    assert '"right"' in text and "path_extrusion_integration_test.py" in text

    from pythonopenscad.glb import write_glb

    glb = tmp_path / "sweep.glb"
    write_glb(result.rendered_shape, glb)
    raw = glb.read_bytes()
    size, = struct.unpack_from("<I", raw, 12)
    doc = json.loads(raw[20:20 + size])
    attrs = doc["meshes"][0]["primitives"][0]["attributes"]

    def attribute(name):
        accessor = doc["accessors"][attrs[name]]
        view = doc["bufferViews"][accessor["bufferView"]]
        offset = 28 + size + view.get("byteOffset", 0) + accessor.get("byteOffset", 0)
        return np.frombuffer(raw, dtype="<f4", count=3 * accessor["count"], offset=offset).reshape(-1, 3)

    exported = _at(np.column_stack((attribute("POSITION"), attribute("NORMAL"))), point)
    assert len(exported) == 2
    assert any(np.allclose(normal, slope, atol=1e-6) for normal in exported)
    assert "polyhedron(" in result.rendered_shape.dumps()


def test_rotational_factory_and_profile_use_the_backend():
    factory = Widening(60)
    result, data = _mesh(ad.RotateExtrude(factory, fn=24))
    parameters = set(np.round(np.degrees(np.arctan2(data[:, 1], data[:, 0])) / 60, 10))
    assert {0., .25, .5, .75, 1.} <= parameters
    assert {id(path) for path in result.paths.paths} == {id(factory.paths[r]) for r in parameters}
    angle = np.radians(30)
    radial = np.array([np.cos(angle), np.sin(angle), 0.])
    expected = radial - np.array([-radial[1], radial[0], 0.]) / (3.5 * np.pi / 3)
    expected /= np.linalg.norm(expected)
    assert any(np.allclose(normal, expected, atol=1e-7) for normal in _at(data, 3.5 * radial))

    factory = Widening()
    outline = factory.layer(0.)[1]
    offsets = (ad.PathBuilder().move((0, 0)).qspline([(-1, 2), (0, 5)], "slope").build())
    result, _ = _mesh(ad.LinearExtrude(outline, profile=offsets, profile_fn=6))
    assert list(result.paths.paths) == [outline, offsets]


def test_adapter_preserves_native_curve_geometry():
    path = (ad.PathBuilder().move((0, 0))
            .line((4, 0), "line")
            .arc_centre_sweep((4, 1), 90, name="arc")
            .qspline([(5, 3), (3, 3)], "quad")
            .spline([(2, 4), (1, 4), (0, 2)], "cubic").build())
    native = _backend(posc)
    translated, names, _ = _outline(path, native)
    segments = {seg.id: seg for seg in translated.contours[0].segments}
    for name in ("line", "arc", "quad", "cubic"):
        op = path.get_node(name)
        segment = segments[names[name]]
        assert segment.spans[0].curve is op.curve
        if hasattr(native, "SourceLocation"):
            site = native.SourceLocation.from_trace(op.trace)
            assert site == op.curve.provenance == segment.provenance == segment.spans[0].provenance
            assert site.filename == __file__
        for t in (.17, .53, .91):
            source = translated.frame(native.SourceAddress(names[name], t))
            expected = path.get_node(name).base_position(t)
            np.testing.assert_allclose([source.position.real, source.position.imag], expected, atol=1e-10)


@pytest.mark.parametrize("rotational", [False, True])
def test_anchors_evaluate_the_shared_frames_between_rendered_layers(monkeypatch, rotational):
    from pythonopenscad import path as native
    from pythonopenscad import ExtrusionProfile

    calls = []
    design_frame = native.Path.frame
    boundary_frame = native.OffsetBoundary.frame
    profile_frame = ExtrusionProfile.frame

    def design(self, address):
        calls.append(("outline", address.t))
        return design_frame(self, address)

    def boundary(self, address):
        calls.append(("boundary", address.t))
        return boundary_frame(self, address)

    def profile(self, address):
        calls.append(("profile", address.t))
        return profile_frame(self, address)

    monkeypatch.setattr(native.Path, "frame", design)
    monkeypatch.setattr(native.OffsetBoundary, "frame", boundary)
    monkeypatch.setattr(ExtrusionProfile, "frame", profile)

    extent = 80 if rotational else 5
    cls = ad.RotateExtrude if rotational else ad.LinearExtrude
    factory = Widening(extent)
    t, r = .37, .43
    outline = factory.layer(0)[1]
    base = cls(outline)
    transform = base.edge("right", t).A
    np.testing.assert_allclose(transform[:3, 3], [3, 0, 2 * t] if rotational else [3, 2 * t, 0])
    assert calls == [("outline", t)]

    sweep = cls(factory)
    calls.clear()
    transform = sweep.edge("right", t, r=r).A
    expected = [3 + r, 2*t, extent*r]
    if rotational:
        angle = np.radians(extent * r)
        expected = [(3 + r)*np.cos(angle), (3 + r)*np.sin(angle), 2*t]
    np.testing.assert_allclose(transform[:3, 3], expected)
    assert ("boundary", t) in calls and ("outline", t) in calls

    # Nonuniform progress along the curve exposes any interpolation from a
    # coarse profile mesh in the physical position lookup.
    offsets = (ad.PathBuilder().move((0, 0))
               .qspline([(1.3, extent * .2), (.4, extent)], "slope").build())
    swept = cls(outline, profile=offsets, profile_fn=2)
    calls.clear()
    named = swept.edge("right", t, profile=("slope", r)).A
    assert ("profile", r) in calls and ("boundary", t) in calls
    position = offsets.get_node("slope").base_position(r)[1]
    selector = {"angle": position} if rotational else {
        "h": position, "align_twist": True, "align_scale": True,
    }
    physical = swept.edge("right", t, **selector).A
    np.testing.assert_allclose(physical[:3, 3], named[:3, 3], atol=1e-10)
    if not rotational:
        np.testing.assert_allclose(physical, named, atol=1e-10)


@pytest.mark.parametrize("cls", [ad.LinearExtrude, ad.RotateExtrude])
def test_azimuth_uses_path_solver_and_extrapolation_keeps_legacy_position(monkeypatch, cls):
    from pythonopenscad import path as native

    outline = (ad.PathBuilder().move((5, 0))
               .arc_centre_sweep((3, 0), 90, name="arc")
               .line((3, 0)).line((5, 0)).build())
    sweep = cls(outline)
    roots = []
    original = native.Path.azimuth

    def azimuth(self, *args, **kwargs):
        root = original(self, *args, **kwargs)
        roots.append(root.t)
        return root

    monkeypatch.setattr(native.Path, "azimuth", azimuth)
    np.testing.assert_allclose(sweep.azimuth("arc", 45).A, sweep.edge("arc", .5).A)
    assert roots == pytest.approx([.5])

    xy = outline.get_node("arc").position(1.25)
    expected = [xy[0], 0, xy[1]] if cls is ad.RotateExtrude else [*xy, 0]
    np.testing.assert_allclose(sweep.edge("arc", 1.25).A[:3, 3], expected, atol=1e-10)


@pytest.mark.parametrize("twist,scale,slices,reverse", [
    (.1, (1, 1), 1, False),
    (-1, (1, 1), 16, True),
    (0, (1.35, .65), 7, True),
    (30, (1.35, .65), 4, False),
])
def test_transformed_wall_normals_honor_local_line_subdivisions(twist, scale, slices, reverse):
    path = (ad.PathBuilder(reverse=reverse).move((-4, -2))
            .line((4, -2), "front", metadata=ad.EMPTY_ATTRS.with_fn(4))
            .line((4, 2), "right").line((-4, 2), "back").build())
    shape = ad.LinearExtrude(path, h=7, path_fn=32, twist=twist, scale=scale,
                             slices=slices, use_polyhedrons=True)
    _, data = _mesh(shape)
    # At the start of the sweep, d/dt follows X. The sweep derivative
    # combines taper, clockwise twist and the full height of the extrusion.
    base = data[np.isclose(data[:, 2], 0) & np.isclose(data[:, 1], -2)]
    np.testing.assert_allclose(np.unique(base[:, 0]), [-4, -2, 0, 2, 4])
    omega = np.radians(-twist)
    for x in (-2, 0, 2):
        y = -2
        derivative = [(scale[0] - 1) * x - omega * y, (scale[1] - 1) * y + omega * x, 7]
        normal = np.cross([1, 0, 0], derivative)
        normal /= np.linalg.norm(normal)
        assert any(np.allclose(n, normal, atol=1e-9, rtol=0) for n in _at(data, [x, y, 0]))


@pytest.mark.parametrize("factory", [True, False])
def test_uneven_layers_use_physical_height_for_twist_and_taper(factory):
    class Uneven(Widening):
        def samples(self, attrs, **options):
            return (0., .17, .38, .72, 1.)

    path = Uneven(7)
    if factory:
        params = {"path": path}
        selector = {"r": .62}
        height = 7 * .62
        x = 3 + .62
    else:
        profile = (ad.PathBuilder().move((0, 0))
                   .line((0, 1), "lower").line((0, 7), "upper").build())
        params = {"path": path.layer(0)[1], "profile": profile}
        selector = {"profile": ("upper", .33)}
        height = 1 + 6 * .33
        x = 3
    shape = ad.LinearExtrude(**params, twist=30, scale=(1.35, .65), slices=4)
    _mesh(shape)
    frame = shape.edge("right", .3, **selector).A
    fraction = height / 7
    angle = np.radians(-30 * fraction)
    c, s = np.cos(angle), np.sin(angle)
    expected = [(1 + .35*fraction)*(c*x - s*.6), (1 - .35*fraction)*(s*x + c*.6), height]
    np.testing.assert_allclose(frame[:3, 3], expected, atol=1e-9)
    np.testing.assert_allclose(np.linalg.det(frame[:3, :3]), 1, atol=1e-9)


@pytest.mark.parametrize("first_twist", [0, .1])
def test_extruded_sequence_carries_frames_across_rotated_section(first_twist):
    from anchorscad_models.basic.extruded_sequence import ExtrudedSequence, ExtrudedSequenceBuilder

    circle = (ad.PathBuilder(reverse=True).move((8, 0))
              .arc_centre_sweep((6, 0), 180, name=("arc", 0))
              .arc_centre_sweep((6, 0), 180, name=("arc", 1)).build())
    anchor = ad.PathAnchor.anchor(("arc", 0), azimuth=45, t_range=(.1, .9))
    sequence = (ExtrudedSequenceBuilder(use_polyhedrons=True, fn=32, path_fn=12)
                .linear(5, lex_twist=first_twist, lex_slices=3)
                .rotate(3, 90, anchor=anchor, path_xform=ad.ROTZ_180)
                .linear(8, anchor=anchor).build())
    shape = ExtrudedSequence(circle, sequence)
    rotated = shape.sequence[1].get_extrude_path(shape.path)
    assert rotated.extents()[0, 0] == pytest.approx(3)
    for i in range(3):
        frame = shape.at(("item", i), "path_op", ex_end=True, linear_compat=True).A
        assert np.linalg.det(frame[:3, :3]) == pytest.approx(1)
