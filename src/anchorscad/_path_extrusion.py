"""Translate AnchorSCAD paths and factories to the Python OpenSCAD sweep API."""

from functools import lru_cache
from itertools import groupby
import math

import anchorscad_lib.linear as linear
import numpy as np
import pythonopenscad as posc


class UnsupportedSweep(ValueError):
    """A legacy path operation or modifier has no analytic sweep equivalent."""


def _backend(model):
    native = getattr(model, "path", None)
    if native is not None and hasattr(model, "ExtrusionProfile") and native.supports_extrusion():
        return native
    return None


def _point(xy):
    return complex(float(xy[0]), float(xy[1]))


def _curve(op, native):
    """Reuse the primitive which supplied the builder's points and directions."""
    curve = getattr(op, "curve", None)
    if curve is None:
        raise UnsupportedSweep(f"Cannot translate {type(op).__name__} to an analytic path")
    if isinstance(curve, native.Line) and curve.start == curve.end:
        return None
    return curve


def _source_site(curve):
    return dict(provenance=curve.provenance) if hasattr(curve, "provenance") else {}


def _segment_id(op, index):
    if op.name is not None:
        return f"named:{op.name!r}"
    return f"unnamed:{index}:{op.trace.filename}:{op.trace.lineno}"


def _line_segment(native, segment_id, curve, attrs):
    from .extrude import _line_segments

    if attrs is None or not attrs.segment_lines:
        return native.SourceSegment.from_curve(segment_id, curve, **_source_site(curve))
    ends = curve.evaluate([0., 1.])
    ts = np.linspace(0., 1., _line_segments(*ends, attrs) + 1)
    points = curve.evaluate(ts)
    spans = tuple(native.CurveSpan(native.Line(_point(a), _point(b), **_source_site(curve)),
                                   (lo, hi), **_source_site(curve))
                  for a, b, lo, hi in zip(points, points[1:], ts, ts[1:]))
    return native.SourceSegment(segment_id, spans, **_source_site(curve))


def _segments(path, native, *, closed, line_attrs=None):
    contours = []
    names = {}
    operations = {}
    for contour_index, (move, groups) in enumerate(groupby(path.ops, lambda op: op.is_move())):
        if move:
            continue
        segments = []
        for index, op in enumerate(groups):
            curve = _curve(op, native)
            if curve is None:
                if closed:
                    continue
                raise ValueError("Duplicate consecutive profile samples")
            segment_id = _segment_id(op, (contour_index, index))
            if op.name is not None:
                names[op.name] = segment_id
            operations[segment_id] = op
            if line_attrs is not None and isinstance(curve, native.Line):
                local = op.meta_data
                line_options = line_attrs.merge(local)
                segments.append(_line_segment(native, segment_id, curve, line_options))
            else:
                segments.append(native.SourceSegment.from_curve(segment_id, curve, **_source_site(curve)))
        if not segments:
            continue
        if closed:
            a = _point(segments[-1].spans[-1].curve.evaluate(1.))
            b = _point(segments[0].spans[0].curve.evaluate(0.))
            if abs(a - b) > 1e-9:
                segments.append(_line_segment(native, f"closing:{contour_index}", native.Line(a, b), line_attrs))
        contours.append(tuple(segments))
    return tuple(contours), names, operations


def _outline(path, native, *, profile=False, factory_fn=None, line_attrs=None):
    modifier = path.path_modifier
    if modifier and (modifier.trim_negx or (
            modifier.offset and not profile and modifier.join_type != modifier.OFFSET_ROUND)):
        raise UnsupportedSweep("The outline uses a legacy trim or non-round offset")
    try:
        contours, names, operations = _segments(path, native, closed=True, line_attrs=line_attrs)
        if not contours:
            raise UnsupportedSweep("The analytic sweep has no outline")
        tolerance = 1e-4
        if factory_fn:
            # Use the legacy outline's chord resolution for factory probes.
            # The actual loft still samples the exact source curves.
            t = np.linspace(0., 1., max(2, factory_fn) + 1)
            midpoints = (t[:-1] + t[1:]) / 2
            for segments in contours:
                for segment in segments:
                    curve = segment.spans[0].curve
                    if not isinstance(curve, native.Line):
                        ends = curve.evaluate(t)
                        error = curve.evaluate(midpoints) - (ends[:-1] + ends[1:]) / 2
                        tolerance = max(tolerance, float(np.linalg.norm(error, axis=1).max()))
        result = native.Path(tuple(native.Contour(segments) for segments in contours), tolerance=tolerance)
        if modifier and modifier.offset:
            result = result.offset(modifier.offset)
    except UnsupportedSweep:
        raise
    except ValueError as error:
        raise UnsupportedSweep(f"Cannot resolve the analytic outline: {error}") from error
    return result, names, operations


def _profile(shape, model, native, builder, attrs, *, sources=None):
    from .extrude import _line_segments

    path = shape.profile
    contours, _, operations = _segments(path, native, closed=False)
    if sources is not None:
        sources.update(operations)
    if len(contours) != 1:
        raise ValueError("Expected one finite open profile")
    path_modifier = shape.path.path_modifier
    join = "round"
    if path_modifier is not None:
        if path_modifier.join_type == path_modifier.OFFSET_MITRE:
            join = "miter"
        elif path_modifier.join_type == path_modifier.OFFSET_SQUARE:
            join = "square"
    profile_attrs = attrs.with_fn(shape.profile_fn or shape.fn or attrs.fn)
    counts = {}
    for name, op in operations.items():
        local = getattr(op, "meta_data", None)
        if isinstance(op, builder._LineTo):
            if profile_attrs.segment_lines or (local and local.segment_lines):
                counts[name] = _line_segments(op.prev_op.lastPosition(), op.lastPosition(),
                                              profile_attrs.merge(local))
        elif local and local.fn:
            counts[name] = local.fn
    return model.ExtrusionProfile(contours[0], reverse=path.reverse, segment_fn=counts, join=join,
                                  miter_limit=path_modifier.mitre_limit if path_modifier else 2.)


def _factory(shape, renderer, native, schedule, path_fn, sweep):
    from .extrude import _factory_layer

    recorder = renderer.path_recorder()

    class FactoryAdapter(native.PathFactory):
        def __init__(self):
            self.layers = {}
            self.recorded = set()
            for r in schedule:
                self._read(r)
            for r in schedule:
                self._record(r)

        def _read(self, r):
            if r not in self.layers:
                position, path = _factory_layer(shape.path, r)
                outline, names, operations = _outline(path, native, factory_fn=path_fn)
                self.layers[r] = native.PathFactoryLayer(position, outline), path, names, operations
            return self.layers[r]

        def _record(self, r):
            if r not in self.recorded:
                layer, original, _, operations = self._read(r)
                recorder(original)
                sweep.layers[r] = (layer.position, layer.outline, operations)
                sweep.originals[r] = original
                self.recorded.add(r)

        def samples(self):
            return schedule

        def layer(self, r):
            return self._read(r)[0]

        def derivative(self, r, address):
            _, _, _, operations = self._read(r)
            op = operations.get(getattr(address, "segment_id", None))
            if op is None or op.name is None:
                return None
            try:
                return shape.path.derivative(r, op.name, address.t)
            except (KeyError, NotImplementedError):
                return None

        def boundaries(self, r):
            self._record(r)
            _, _, names, _ = self._read(r)
            result = {}
            for key, selector in shape.path.boundaries(r).items():
                name, t = selector
                if name not in names or not 0 <= t <= 1:
                    raise ValueError(f"Factory boundary {key!r} must identify a source segment")
                result[repr(key)] = native.SourceAddress(names[name], t)
            return result

    return FactoryAdapter()


def path_extrusion(shape, renderer, *, rotational):
    """Build a sweep node. Only constant sections have a legacy mesh route."""
    from .extrude import PathBuilder, PathFactory, _factory_samples

    native = _backend(renderer.model)
    if native is None:
        if shape._has_layers():
            raise ImportError(
                "Factory and profile extrusions require Python OpenSCAD with analytic "
                "path support and compatible pythonopenscad-path and pythonopenscad-lofter installations")
        return None
    attrs = renderer.get_current_attributes()
    angle = linear.angle(shape.angle).degrees() if rotational else None
    outline_attrs = shape.select_path_attrs(renderer) if rotational else shape.get_path_attributes(renderer)
    options = {
        "path_fn": outline_attrs.fn or 10,
        "_fn": shape.fn or attrs.fn,
    }
    from ._sweep_svg import Sweep
    sweep = Sweep(angle=angle)
    if isinstance(shape.path, PathFactory):
        schedule = _factory_samples(shape, attrs)
        options["path"] = _factory(shape, renderer, native, schedule, options["path_fn"], sweep)
    elif shape.profile is not None:
        options["path"], _, sweep.operations = _outline(shape.path, native, profile=True)
        options["profile"] = _profile(shape, renderer.model, native, PathBuilder, attrs,
                                      sources=sweep.drivers)
        options["profile_fn"] = shape.profile_fn if shape.profile_fn is not None else (shape.fn or attrs.fn or 10)
    else:
        if not rotational and (shape.h <= 0 or np.min(shape.scale) <= 0):
            raise UnsupportedSweep("The constant section uses a negative extent or collapsed scale")
        if rotational:
            magnitude = abs(angle)
            if not 0 < magnitude <= 360:
                raise UnsupportedSweep("The rotation uses a legacy zero or overlong angle")
            segments = max(4, int(magnitude * (outline_attrs.fn or 16) / 360))
            options["_fn"] = math.floor(360 * segments / magnitude)
        for op in shape.path.ops:
            local = getattr(op, "meta_data", None)
            if not local or not local.fn or local.fn == options["path_fn"]:
                continue
            # _line_segment encodes local straight-edge subdivisions as
            # source spans. Curves still share the global sampling count.
            if outline_attrs.segment_lines and isinstance(getattr(op, "curve", None), native.Line):
                continue
            raise UnsupportedSweep("The outline requires per-operation tessellation")
        options["path"] = _outline(shape.path, native, line_attrs=outline_attrs)[0]
    if "profile" in options:
        sweep.outline_path = shape.path
        sweep.profile_path = shape.profile
        sweep.settings = dict(options, extent=angle if rotational else shape.h,
                              twist=None if rotational else shape.twist,
                              slices=None if rotational else shape.slices,
                              fa=shape.fa or attrs.fa if rotational else None,
                              fs=shape.fs or attrs.fs if rotational else None)
    if (sweep.layers or sweep.settings) and hasattr(renderer, "record_sweep"):
        renderer.record_sweep(sweep)
    if rotational:
        return renderer.model.Rotate_Extrude(angle=angle, convexity=shape.convexity,
                                             _fa=shape.fa or attrs.fa, _fs=shape.fs or attrs.fs, **options)
    return renderer.model.Linear_Extrude(height=shape.h, twist=shape.twist, scale=shape.scale,
                                         slices=shape.slices if shape.twist else None, **options)


def _anchor_api():
    native = getattr(posc, "path", None)
    return native if hasattr(native, "SourceAddress") and hasattr(native, "Path") else None


@lru_cache(maxsize=128)
def _anchor_design(native, contours):
    return native.Path(tuple(native.Contour(segments) for segments in contours))


@lru_cache(maxsize=128)
def _anchor_boundary(design, distance):
    return design.offset(distance)


def _anchor_source(path, op, native):
    contours, names, operations = _segments(path, native, closed=True)
    key = (names.get(op.name) if op.name is not None
           else next((key for key, source in operations.items() if source is op), None))
    if key is None:
        raise UnsupportedSweep("Anchor operation has no analytic source address")
    return _anchor_design(native, contours), key


def _xy(z):
    return np.array([z.real, z.imag])


def _has_direction_override(op, t):
    direction = np.asarray(op.lastPosition()) - op.prev_op.lastPosition()
    length = np.linalg.norm(direction)
    return length == 0 or not np.allclose(direction / length, op.direction_normalized(t), atol=1e-12)


def anchor_frame(path, op, t, *, distance=0., on_boundary=False, trim_line=False):
    """Return XY, construction tangent, outward normal and construction winding."""
    from .extrude import PathBuilder

    native = _anchor_api()
    if native is None or not 0 <= t <= 1 or op.is_move():
        return None
    if isinstance(op, PathBuilder._LineTo) and _has_direction_override(op, t):
        return None
    modifier = path.path_modifier
    if on_boundary and modifier and (modifier.trim_negx or modifier.join_type != modifier.OFFSET_ROUND):
        return None
    try:
        design, key = _anchor_source(path, op, native)
    except ValueError:
        return None
    try:
        address = native.SourceAddress(key, t)
        frame = design.frame(address)
        tangent = frame.tangent
        winding = 1 if (frame.normal * (1j * tangent.conjugate())).real > 0 else -1
        if not on_boundary:
            # Legacy unconstrained anchors follow the right side of construction
            # order, even on a clockwise contour. They can lie outside a trim.
            return _xy(frame.position - 1j * tangent * distance), _xy(tangent), _xy(frame.normal), winding

        boundary = _anchor_boundary(design, distance)
        if trim_line and distance < 0 and isinstance(op, PathBuilder._LineTo) and all(
                source.is_move() or isinstance(source, PathBuilder._LineTo) for source in path.ops):
            pieces = [piece for ring in boundary.rings for piece in ring if piece.source_id == key]
            if len(pieces) == 1:
                # A profiled inset line's t is fractional along the retained edge.
                lo, hi = pieces[0].t_range
                parameter = hi if t == 1 else lo + (hi - lo) * t
                address = pieces[0].address(parameter)
        frame = boundary.frame(address)
        return _xy(frame.position), _xy(winding * frame.tangent), _xy(frame.normal), winding
    except (native.PathTopologyError, native.BoundaryAnchorError):
        return None


def open_profile_frame(shape, op, t):
    """Read the exact position and derivative of a named open profile segment."""
    from . import core
    from .extrude import PathBuilder
    import pythonopenscad as posc

    native = _anchor_api()
    if native is None or not hasattr(posc, "ExtrusionProfile"):
        return None
    if isinstance(op, PathBuilder._LineTo) and _has_direction_override(op, t):
        return None
    try:
        profile = _profile(shape, posc, native, PathBuilder, core.EMPTY_ATTRS)
    except ValueError:
        return None
    point, derivative = profile.frame(native.SourceAddress(_segment_id(op, 0), t))
    length = np.linalg.norm(derivative)
    if not length:
        return None
    return point, derivative / length


def anchor_azimuth(path, name, angle, t_end, t_range):
    """Find anchor parameters with Path's analytic tangent solver when compatible."""
    from .extrude import PathBuilder

    native = _anchor_api()
    op = path.get_node(name)
    if native is None or not isinstance(op, (PathBuilder._ArcTo, PathBuilder._SplineToBase)):
        return None
    if not 0 <= t_range[0] < t_range[1] <= 1:
        return None
    radians = linear.angle(angle).radians()
    if not math.isfinite(radians):
        return None
    is_arc = isinstance(op, PathBuilder._ArcTo)
    if is_arc:
        # The legacy circular query has distinct subrange scaling and does
        # not wrap turns. Preserve those established selectors.
        if tuple(t_range) != (0., 1.) or not op.arcto.sweep_angle:
            return None
        parameter = int(t_end) + radians / op.arcto.sweep_angle
        if not 0 <= parameter <= 1:
            return ()
        angles = (radians,)
    else:
        # Core historically selects roots by axis, including the antiparallel
        # tangent, and orders them by increasing source parameter.
        angles = radians, radians + math.pi
    try:
        design, key = _anchor_source(path, op, native)
    except ValueError:
        return None
    interval = t_range[::-1] if t_end else t_range
    roots = []
    for direction in angles:
        for root in range(2):
            try:
                roots.append(design.azimuth(key, direction, t_range=interval, root=root).t)
            except native.AzimuthError:
                break
    if is_arc:
        return (min(roots, key=lambda t: abs(t - parameter)),) if roots else None
    return tuple(sorted(set(roots)))


def _position_breaks(curve, native):
    """Partition a profile primitive into intervals monotone in physical position."""
    if isinstance(curve, native.EllipticalArc):
        start = curve.start_angle
        end = start + curve.sweep_angle
        low, high = sorted((start / math.pi - .5, end / math.pi - .5))
        roots = ((math.pi * (i + .5) - start) / curve.sweep_angle
                 for i in range(math.ceil(low), math.floor(high) + 1))
    elif isinstance(curve, (native.CubicBezier, native.QuadraticBezier)):
        _, derivative = curve.evaluate([0., .5, 1.], direction="derivative")
        a, m, b = derivative[:, 1]
        # Express the sampled quadratic derivative in the power basis.
        coefficients = (a, 4 * m - 3 * a - b, 2 * (a + b - 2 * m))
        roots = (root.real for root in np.polynomial.polynomial.polyroots(coefficients)
                 if abs(root.imag) <= 1e-12)
    else:
        roots = ()
    return (0., *sorted({float(root) for root in roots if 0 < root < 1}), 1.)


def _position_parameter(curve, position, lo, hi, a, b):
    if abs(position - a) <= 1e-12:
        return lo
    if abs(position - b) <= 1e-12:
        return hi
    increasing = a < b
    for _ in range(52):
        mid = (lo + hi) / 2
        value = curve.evaluate(mid)[1]
        if (value < position) == increasing:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2


def open_profile_at_position(shape, position):
    """Evaluate a unique section by height or angle on the exact open profile."""
    from .extrude import EPSILON

    native = _anchor_api()
    if native is None:
        return None
    try:
        contours, _, _ = _segments(shape.profile, native, closed=False)
    except ValueError:
        return None
    if len(contours) != 1:
        return None
    segments, = contours
    reverse = shape.profile.reverse
    hits = []
    for segment in reversed(segments) if reverse else segments:
        curve = segment.spans[0].curve
        parameters = _position_breaks(curve, native)
        if reverse:
            parameters = parameters[::-1]
        values = curve.evaluate(parameters)[:, 1]
        for lo, hi, a, b in zip(parameters, parameters[1:], values, values[1:]):
            if not min(a, b) - EPSILON <= position <= max(a, b) + EPSILON:
                continue
            if abs(a - b) <= EPSILON:
                raise ValueError("Ambiguous profile ledge. Specify profile=(segment, t)")
            param = _position_parameter(curve, np.clip(position, min(a, b), max(a, b)), lo, hi, a, b)
            point, velocity = curve.evaluate(param, direction="derivative")
            # Keep physical-position orientation except at a stationary point.
            if velocity[1] < 0 or (abs(velocity[1]) <= 1e-12 and reverse):
                velocity = -velocity
            hits.append((point[0], velocity / np.linalg.norm(velocity)))
    if not hits:
        raise ValueError("Anchor outside the profile extent")
    if any(abs(offset - hits[0][0]) > EPSILON for offset, _ in hits):
        raise ValueError("Ambiguous profile position. Specify profile=(segment, t)")
    return hits[0]
