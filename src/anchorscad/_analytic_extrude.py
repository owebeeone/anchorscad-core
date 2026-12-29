"""Translate Core operations to Python OpenSCAD without changing anchor addresses."""

import math
from dataclasses import replace
from functools import lru_cache
from types import SimpleNamespace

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


def _chains(path, addresses, *, close):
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
            segments.append(path_api.SourceSegment.from_curve(f'close:{len(result)}', closing))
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
        segments.append(path_api.SourceSegment.from_curve(segment, curve))
        previous = curve.end

    if first is None:
        raise UnsupportedExtrusion('Missing drawing contour')
    finish()
    return result, counts


def _has_segmented_lines(path):
    return any(getattr(getattr(op, 'meta_data', None), 'segment_lines', False)
               for op in path.ops)


def _outline(path, attrs, addresses):
    if path._modifies_contours() or attrs.segment_lines or _has_segmented_lines(path):
        raise UnsupportedExtrusion('Contour modifiers or segmented lines')
    contours, counts = _chains(path, addresses, close=True)
    fn = attrs.fn or 10
    if any(count != fn for count in counts.values()):
        raise UnsupportedExtrusion('Per-operation outline resolution')
    path = path_api.Path(tuple(contours))
    boundary = path.offset(0)
    expected = {segment.id for contour in contours for segment in contour.segments}
    pieces = [piece for ring in boundary.rings for piece in ring]
    if (len(boundary.rings) != len(contours) or len(pieces) != len(expected)
            or {piece.source_id for piece in pieces} != expected
            or any(piece.t_range != (0., 1.) for piece in pieces)):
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


def _factory(shape, attrs, sections):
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
            outline = _outline(path, attrs, addresses)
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


def _factory_model(shape, renderer, constructor, params, attrs, rotational):
    """Keep the Core mesh when factory refinement or correspondence changes the surface."""
    from .extrude import _factory_mesh, _factory_sections, _polyhedron
    from pythonopenscad.m3dapi import M3dRenderer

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
        factory = _factory(shape, attrs, sections)
        candidate = constructor(path=factory, path_fn=attrs.fn or 10, **params)
        reference = legacy.renderObj(M3dRenderer()).get_solid_manifold()
        analytic = candidate.renderObj(M3dRenderer()).get_solid_manifold()
        if _same_surface(reference, analytic):
            return candidate, paths
    except (AssertionError, LookupError, ValueError):
        # The legacy mesh above has already validated the Core factory contract.
        pass
    return legacy, paths


def _same_surface(reference, analytic):
    import manifold3d as m3d

    if (reference.status() != m3d.Error.NoError or analytic.status() != m3d.Error.NoError
            or reference.is_empty() or analytic.is_empty()):
        return False
    volume = reference.volume()
    if (volume <= 0 or abs(analytic.volume() - volume) > 1e-5 * volume
            or not np.allclose(reference.bounding_box(), analytic.bounding_box(),
                               atol=1e-6, rtol=1e-7)):
        return False
    removed, added = reference - analytic, analytic - reference
    return (removed.status() == added.status() == m3d.Error.NoError
            and abs(removed.volume()) + abs(added.volume()) <= 1e-5 * volume)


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
        # The two sweep tessellators choose different wall diagonals when twisted.
        if shape.twist or tuple(shape.scale) != (1, 1):
            return None
        params = dict(height=shape.h, scale=shape.scale, slices=None if factory else 1)

    if factory:
        return _factory_model(shape, renderer, constructor, params, attrs, rotational)
    try:
        outline = _outline(shape.path, attrs, _Addresses())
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
        elif not _matches_outline(shape.path, attrs, outline):
            return None
        return constructor(path=outline, path_fn=attrs.fn or 10, **params), ()
    except ValueError:
        return None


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
