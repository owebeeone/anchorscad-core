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
