"""Translate Core operations to Python OpenSCAD without changing anchor addresses."""

import math
import numbers
from dataclasses import replace
from functools import lru_cache
from types import SimpleNamespace

import manifold3d as m3d
import numpy as np


try:
    import pythonopenscad_path as path_api
except ImportError:
    path_api = None

try:
    from pythonopenscad_lofter import loft_rings, loft_solid
except ImportError:
    loft_rings = loft_solid = None


class UnsupportedExtrusion(ValueError):
    """The analytic route has no equivalent for this Core input."""


def analytic_curves_available():
    return path_api is not None and hasattr(path_api, 'SourceSegment')


@lru_cache(maxsize=None)
def _supports_path(constructor):
    spec = getattr(constructor, 'OSC_API_SPEC', None)
    return (analytic_curves_available() and loft_rings is not None
            and 'path' in getattr(spec, 'args_map', {}))


def _point(xy):
    return complex(*xy)


def curve_for(op):
    # Import lazily because Core constructs example paths while defining the shapes.
    from .extrude import PathBuilder

    if not analytic_curves_available():
        return None
    if isinstance(op, PathBuilder._LineTo):
        return path_api.Line(_point(op.prev_op.lastPosition()), _point(op.lastPosition()))
    if isinstance(op, PathBuilder._ArcTo):
        arc = op.arcto
        return path_api.EllipticalArc(
            _point(arc.centre), arc.radius, arc.radius * 1j, arc.start_angle, arc.sweep_angle
        )
    if isinstance(op, PathBuilder._SplineToBase):
        controls = tuple(map(_point, op.spline.p))
        curve_type = path_api.CubicBezier if len(controls) == 4 else path_api.QuadraticBezier
        return curve_type(*controls)
    return None


class _Addresses:
    """Assign backend string IDs while retaining Core's arbitrary hashable names."""

    def __init__(self):
        self.names = {}
        self.ids = {}

    def segment(self, op, contour, index):
        if op.name is None:
            return f'unnamed:{contour}:{index}'
        if op.name not in self.ids:
            segment = f'named:{len(self.ids)}'
            self.ids[op.name] = segment
            self.names[segment] = op.name
        return self.ids[op.name]


def _line_spans(segment_id, curve, attrs):
    from .extrude import _line_segments

    start, end = curve.evaluate((0, 1))
    count = _line_segments(start, end, attrs)
    parameters = np.linspace(0., 1., count + 1)
    positions = list(map(_point, curve.evaluate(parameters)))
    spans = tuple(
        path_api.CurveSpan(path_api.Line(a, b), (start, end))
        for a, b, start, end in zip(positions, positions[1:], parameters, parameters[1:])
    )
    return path_api.SourceSegment(segment_id, spans)


def _chains(path, addresses, *, close, line_attrs=None):
    from .extrude import EPSILON

    result = []
    segments = []
    counts = {}
    first = previous = None

    def finish():
        if not segments:
            raise UnsupportedExtrusion('Empty drawing contour')
        if close and abs(previous - first) >= EPSILON:
            closing = path_api.Line(previous, first)
            name = f'close:{len(result)}'
            segment = (_line_spans(name, closing, line_attrs) if line_attrs is not None
                       else path_api.SourceSegment.from_curve(name, closing))
            segments.append(segment)
        result.append(path_api.Contour(tuple(segments)))

    for op in path.ops:
        if op.is_move():
            if first is not None:
                finish()
            segments = []
            first = previous = _point(op.lastPosition())
            continue
        curve = curve_for(op)
        if curve is None or first is None:
            raise UnsupportedExtrusion('Unknown drawing operation')
        if isinstance(curve, path_api.Line) and abs(curve.end - curve.start) < EPSILON:
            if close:
                continue
            raise UnsupportedExtrusion('Duplicate profile position')
        if abs(curve.start - previous) > EPSILON:
            raise UnsupportedExtrusion('Discontinuous drawing contour')
        segment = addresses.segment(op, len(result), len(segments))
        if op.meta_data and op.meta_data.fn and not isinstance(curve, path_api.Line):
            counts[segment] = op.meta_data.fn
        if line_attrs is not None and isinstance(curve, path_api.Line):
            source = _line_spans(segment, curve, op.meta_data or line_attrs)
        else:
            source = path_api.SourceSegment.from_curve(segment, curve)
        segments.append(source)
        previous = curve.end

    if first is None:
        raise UnsupportedExtrusion('Missing drawing contour')
    finish()
    return result, counts


def _has_segmented_lines(path):
    return any(getattr(getattr(op, 'meta_data', None), 'segment_lines', False)
               for op in path.ops)


def _outline(path, attrs, addresses, *, segmented=False):
    if path._modifies_contours() or (
            not segmented and (attrs.segment_lines or _has_segmented_lines(path))):
        raise UnsupportedExtrusion('Contour modifiers or segmented lines')
    contours, counts = _chains(path, addresses, close=True, line_attrs=attrs if segmented else None)
    fn = attrs.fn or 10
    if any(count != fn for count in counts.values()):
        raise UnsupportedExtrusion('Per-operation outline resolution')
    path = path_api.Path(tuple(contours))
    boundary = path.offset(0)
    expected = {(segment.id, span.t_range) for contour in contours
                for segment in contour.segments for span in segment.spans}
    pieces = [(piece.source_id, piece.t_range) for ring in boundary.rings for piece in ring]
    if len(boundary.rings) != len(contours) or len(pieces) != len(expected) or set(pieces) != expected:
        raise UnsupportedExtrusion('Resolved contour differs from drawing operations')
    return boundary


def _matches_outline(path, attrs, boundary):
    """Check the sampled section before delegating a constant sweep."""
    from .extrude import EPSILON, _section

    core_rings = path._contours(attrs)
    if not core_rings or any(len(ring) < 3 for ring in core_rings):
        return False
    analytic_rings = [
        np.array([(sample.frame.position.real, sample.frame.position.imag)
                  for piece in ring for sample in piece[:-1]])
        for ring in boundary.sample(fn=attrs.fn or 10)
    ]
    core_section = _section(core_rings)
    analytic_section = _section(analytic_rings)
    if core_section.is_empty() or analytic_section.is_empty():
        return False
    # CrossSection removes zero-area spikes. A single legacy contour is
    # swept before that cleanup, so compare the sampled extrema as well.
    core_points = np.concatenate(core_rings)
    analytic_points = np.concatenate(analytic_rings)
    bounds = np.stack((core_points.min(axis=0), core_points.max(axis=0)))
    other_bounds = np.stack((analytic_points.min(axis=0), analytic_points.max(axis=0)))
    span = np.max(bounds[1] - bounds[0])
    if not np.allclose(bounds, other_bounds, atol=max(EPSILON, span * 1e-7), rtol=0):
        return False
    error = (core_section - analytic_section).area() + (analytic_section - core_section).area()
    return error <= 1e-6 * core_section.area()


def _sweep_fragments(shape, renderer, angle, *, layered):
    if layered:
        return shape.fn or renderer.get_current_attributes().fn or 16
    # Core truncates the count for a partial turn. The analytic mesher rounds up.
    full = shape.select_attrs(renderer).fn or 16
    sweep = angle / 360
    count = max(4, int(abs(sweep) * full))
    return math.floor(count / abs(sweep))


def _profile(shape, model, attrs, path_attrs, outline, angle):
    from .extrude import EPSILON, _profile_samples, _smooth_offsets

    samples = _profile_samples(shape, attrs)
    if _has_segmented_lines(shape.profile):
        raise UnsupportedExtrusion('Segmented profile lines use Core sampling')
    if np.any(abs(samples[:, 0]) > EPSILON) and _smooth_offsets(shape.path, path_attrs) is None:
        raise UnsupportedExtrusion('Offsets of nonsmooth outlines use Core joins')
    if angle is not None:
        (low, _), (high, _) = outline.bounds()
        if min(abs(low), abs(high)) <= np.max(abs(samples[:, 0])) + EPSILON:
            raise UnsupportedExtrusion('Profile may reach the rotation axis')
        if abs(angle) == 360 and abs(samples[0, 0] - samples[-1, 0]) > 1e-9:
            raise UnsupportedExtrusion('Profile seam uses Core tolerance')
        steps = max(4, math.ceil(abs(angle) * (shape.fn or attrs.fn or 16) / 360))
        if any(not isinstance(curve_for(op), path_api.Line)
               for op in shape.profile.ops[1:]) and np.max(abs(np.diff(samples[:, 1]))) > abs(angle) / steps:
            raise UnsupportedExtrusion('Angular refinement of curved profile')
    chains, counts = _chains(shape.profile, _Addresses(), close=False)
    if len(chains) != 1:
        raise UnsupportedExtrusion('Multiple profile strokes')
    return model.ExtrusionProfile(
        chains[0].segments, reverse=shape.profile.reverse, segment_fn=counts
    )


def _factory(shape, attrs, sections, *, segmented):
    from .extrude import _factory_layer

    original = shape.path
    addresses = _Addresses()
    feature_ids = {}
    required = {r: (position, path, selectors) for r, position, path, selectors in sections}
    paths = {}

    class Factory(path_api.PathFactory):
        def samples(self):
            return tuple(required)

        @lru_cache(maxsize=None)
        def layer(self, r):
            if r in required:
                position, path, _ = required[r]
            else:
                position, path = _factory_layer(original, r)
            outline = _outline(path, attrs, addresses, segmented=segmented)
            if len(outline.rings) != 1:
                raise UnsupportedExtrusion('Factory layers require a single outline')
            paths[r] = path
            return path_api.PathFactoryLayer(position, outline)

        def boundaries(self, r):
            self.layer(r)
            selectors = required[r][2] if r in required else original.boundaries(r)
            return {
                feature_ids.setdefault(key, f'feature:{len(feature_ids)}'):
                path_api.SourceAddress(addresses.ids[name], t)
                for key, (name, t) in selectors.items()
            }

        def derivative(self, r, address):
            name = addresses.names.get(getattr(address, 'segment_id', None))
            self.layer(r)
            if name is None or paths[r].get_node(name) is None:
                return None
            # Core only calls this hook for requested anchors. Factories may
            # provide derivatives for a subset of the names used by the loft.
            try:
                return original.derivative(r, name, address.t)
            except (LookupError, NotImplementedError):
                return None

    return Factory()


def _factory_model(shape, renderer, constructor, params, attrs, rotational, *, transformed):
    """Keep the Core mesh when factory refinement or correspondence changes the surface."""
    from .extrude import _factory_mesh, _factory_sections, _polyhedron

    sections = tuple(_factory_sections(shape, renderer.get_current_attributes()))
    paths = []
    capture = SimpleNamespace(
        get_current_attributes=renderer.get_current_attributes, add_path=paths.append
    )
    points, faces = _factory_mesh(shape, capture, rotational, sections)
    legacy = _polyhedron(renderer.model, points.tolist(), faces.tolist())
    if loft_solid is None:
        return legacy, paths
    try:
        factory = _factory(shape, attrs, sections, segmented=transformed)
        candidate = constructor(path=factory, path_fn=attrs.fn or 10, **params)
        if _equivalent_sweep(legacy, candidate):
            return candidate, paths
    except (AssertionError, LookupError, ValueError, m3d.ManifoldError):
        # The legacy mesh above has already validated the Core factory contract.
        pass
    return legacy, paths


def _quad_split_volume(model):
    """Bound the difference between legacy quad triangulations by their tetrahedra."""
    from .extrude import _ExtrusionPolyhedron

    if not isinstance(model, _ExtrusionPolyhedron):
        return sum(_quad_split_volume(child) for child in model.children())
    quads = [face for face in model.faces if len(face) == 4]
    if not quads:
        return 0.
    points = np.asarray(model.points)[quads]
    vectors = points[:, 1:] - points[:, :1]
    return np.abs(np.linalg.det(vectors)).sum() / 6


def _equivalent_sweep(legacy, candidate, *, relative=1e-5, quad_split_volume=0.):
    from pythonopenscad.m3dapi import M3dRenderer

    reference = legacy.renderObj(M3dRenderer()).get_solid_manifold()
    if reference.status() != m3d.Error.NoError or reference.is_empty():
        return False
    volume = reference.volume()
    # The analytic writer emits the direct mesh's triangles. Legacy SCAD can
    # triangulate wall quads differently. Reserve their possible difference
    # before comparing the two direct meshes.
    budget = relative * volume - quad_split_volume
    if volume <= 0 or budget < 0:
        return False
    analytic = candidate.renderObj(M3dRenderer()).get_solid_manifold()
    if (analytic.status() != m3d.Error.NoError or analytic.is_empty()
            or abs(analytic.volume() - volume) > budget
            or not np.allclose(reference.bounding_box(), analytic.bounding_box(),
                               atol=1e-6, rtol=1e-7)
            or reference.genus() != analytic.genus()
            or len(reference.decompose()) != len(analytic.decompose())):
        return False
    removed, added = reference - analytic, analytic - reference
    return (removed.status() == added.status() == m3d.Error.NoError
            and abs(removed.volume()) + abs(added.volume()) <= budget)


def _transformed_model(shape, renderer, attrs, candidate):
    from .extrude import _polyhedron, _swept_model

    model = renderer.model
    if shape.profile is None:
        rings = shape.path._contours(attrs)
        legacy = _swept_model(model, rings, shape.generate_transforms(), shape.h > 0)
    else:
        points, faces = shape._layer_geometry(renderer, rotational=False)
        legacy = _polyhedron(model, points.tolist(), faces.tolist())
    try:
        if _equivalent_sweep(legacy, candidate, relative=1e-4,
                             quad_split_volume=_quad_split_volume(legacy)):
            return candidate
    except (ValueError, m3d.ManifoldError):
        pass
    return legacy


def extrusion_model(shape, renderer, *, rotational):
    """Return an analytic Python OpenSCAD node and paths to register, or None."""
    from .extrude import EPSILON, PathFactory
    import pythonopenscad as model

    if renderer.model is not model:
        return None
    constructor = model.Rotate_Extrude if rotational else model.Linear_Extrude
    if not _supports_path(constructor):
        return None
    attrs = shape.select_path_attrs(renderer) if rotational else shape.get_path_attributes(renderer)
    current = renderer.get_current_attributes()
    factory = isinstance(shape.path, PathFactory)
    profile = shape.profile is not None
    angle = None
    transformed = False
    if rotational:
        from anchorscad_lib.linear import angle as to_angle

        angle = to_angle(shape.angle).degrees()
        if not math.isfinite(angle) or not EPSILON < abs(angle) <= 360:
            return None
        params = dict(angle=angle, convexity=shape.convexity, _fn=_sweep_fragments(
            shape, renderer, angle, layered=factory or profile
        ))
    else:
        if not math.isfinite(shape.h) or (not (factory or profile) and shape.h <= 0):
            return None
        scale = tuple(shape.scale)
        transformed = bool(shape.twist) or scale != (1, 1)
        slices = shape.slices if shape.twist else 1
        if transformed and (not math.isfinite(shape.twist) or len(scale) != 2
                            or not np.all(np.isfinite(scale)) or min(scale) <= 0
                            or not isinstance(slices, numbers.Integral) or slices < 1):
            return None
        if shape.twist and not (factory or profile) and abs(shape.twist) / slices >= 180:
            return None
        params = dict(height=shape.h, scale=scale, slices=None if factory else slices)
        if shape.twist:
            params['twist'] = shape.twist
        if factory and shape.twist:
            # Factory parameters already specify the layer positions. Use the
            # slice count for the angular refinement limit without adding a grid.
            params['_fn'] = slices

    if factory:
        return _factory_model(shape, renderer, constructor, params, attrs, rotational,
                              transformed=transformed)
    try:
        outline = _outline(shape.path, attrs, _Addresses(), segmented=transformed)
        if rotational:
            (low, _), (high, _) = outline.bounds()
            if low < 0 < high or (min(abs(low), abs(high)) < 1e-6
                                    and not _axis_edges(outline)):
                return None
        if profile:
            if not hasattr(model, 'ExtrusionProfile') or len(outline.rings) != 1:
                return None
            params.update(profile=_profile(shape, model, current, attrs, outline, angle),
                          profile_fn=shape.profile_fn or shape.fn or current.fn or 10)
        elif not transformed and not _matches_outline(shape.path, attrs, outline):
            return None
        candidate = constructor(path=outline, path_fn=attrs.fn or 10, **params)
    except ValueError:
        return None
    if transformed:
        candidate = _transformed_model(shape, renderer, attrs, candidate)
    return candidate, ()


def _axis_edges(boundary):
    """Reject isolated contacts, including contacts inside a curved segment."""
    for ring in boundary.rings:
        ends = [tuple(piece.frame(t).position.real for t in piece.traversal_range)
                for piece in ring]
        tolerance = 8 * np.spacing(max(abs(value) for pair in ends for value in pair))
        for i, (piece, (start, end)) in enumerate(zip(ring, ends)):
            (low, _), (high, _) = replace(boundary, rings=((piece,),)).bounds()
            if min(abs(low), abs(high)) > 1e-6:
                continue
            at_start, at_end = abs(start) <= tolerance, abs(end) <= tolerance
            if not (at_start or at_end):
                return False
            if at_start and abs(ends[i - 1][0]) > tolerance and not at_end:
                return False
            if at_end and abs(ends[(i + 1) % len(ring)][1]) > tolerance and not at_start:
                return False
    return True
