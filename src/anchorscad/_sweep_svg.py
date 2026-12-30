"""Local, pre-placement extrusion sections for the interactive path document."""

from dataclasses import dataclass, field
from html import escape
import json
import os
import math
from pathlib import Path

import numpy as np
import pythonopenscad as posc

FIT_MM = .001


@dataclass
class Sweep:
    angle: float | None
    name: str = ""
    constant: object = None
    profile_path: object = None
    outline_path: object = None
    originals: dict = field(default_factory=dict)
    layers: dict = field(default_factory=dict)
    operations: dict = field(default_factory=dict)
    drivers: dict = field(default_factory=dict)
    settings: dict = field(default_factory=dict)


def _cubics(piece, a, b, tolerance=FIT_MM, depth=0):
    """Fit positive handle lengths along the traversal tangents.

    Each split reuses the same analytic tangent on both sides (G1). Never
    smooth across a primitive boundary. Check interior residuals separately
    from the least-squares fit. This is a sampled tolerance, not an error bound.
    """
    start, end = piece.frame(a), piece.frame(b)
    p, q = start.position, end.position
    u = np.arange(1, 16) / 16
    v = 1 - u
    target = np.array([piece.frame(a + (b-a)*t).position for t in u])
    fixed = v*v*(1+2*u)*p + u*u*(1+2*v)*q
    handles = np.column_stack((3*v*v*u*start.tangent, -3*v*u*u*end.tangent))
    matrix = handles[3::4]
    rhs = (target-fixed)[3::4]
    lengths = np.linalg.lstsq(np.vstack((matrix.real, matrix.imag)),
                              np.r_[rhs.real, rhs.imag], rcond=None)[0]
    if min(lengths) > 0 and max(abs(fixed + handles @ lengths - target)) <= tolerance:
        yield a, b, (p, p + lengths[0]*start.tangent, q - lengths[1]*end.tangent, q)
    elif depth < 14:
        mid = (a+b)/2
        yield from _cubics(piece, a, mid, tolerance, depth+1)
        yield from _cubics(piece, mid, b, tolerance, depth+1)
    else:
        raise ValueError("Spline fit exceeded subdivision limit")


def _xy(z):
    return f"{z.real:.12g},{-z.imag:.12g}"


def _commands(piece, curve):
    a, b = piece.traversal_range
    if (curve is None and not piece.join_id) or isinstance(curve, posc.path.Line):
        return "L" + _xy(piece.frame(b).position)
    circle = isinstance(curve, posc.path.EllipticalArc) and math.isclose(
        abs(curve.x_axis), abs(curve.y_axis), rel_tol=1e-12)
    if piece.join_id or circle:
        # Split full and major arcs into unambiguous small arcs. SVG flips Y.
        result = []
        prev = piece.frame(a)
        for t in np.linspace(a, b, 5)[1:]:
            frame = piece.frame(t)
            normal_change = abs(frame.normal-prev.normal)
            if not normal_change:
                raise ValueError("Cannot resolve arc radius")
            radius = abs(frame.position-prev.position) / normal_change
            sweep = int((prev.normal.conjugate()*frame.normal).imag < 0)
            result.append(f"A{radius:.12g},{radius:.12g} 0 0 {sweep} {_xy(frame.position)}")
            prev = frame
        return "".join(result)
    return "".join("C" + " ".join(map(_xy, controls[1:]))
                   for _, _, controls in _cubics(piece, a, b))


def _source(op):
    return dict(name=str(op.name) if op.name is not None else type(op.curve).__name__,
                file=op.trace.filename, line=op.trace.lineno)


def _section(boundary, operations):
    if not boundary.rings:
        raise ValueError("Offset has no surviving outline")
    rings = []
    for ring in boundary.rings:
        pieces = []
        for piece in ring:
            join = piece.join_id
            ids = [join.incoming.segment_id, join.outgoing.segment_id] if join else [piece.source_id]
            sources = [_source(operations[key]) for key in ids if key in operations]
            curve = operations[piece.source_id].curve if piece.source_id in operations else None
            start = piece.frame(piece.traversal_range[0]).position
            pieces.append(dict(ids=ids, sources=sources, start=_xy(start),
                               command=_commands(piece, curve), interval=piece.traversal_range))
        rings.append(pieces)
    return dict(rings=rings, bounds=boundary.bounds(), offset=boundary.distance)


def _boundary(path):
    return path if isinstance(path, posc.path.OffsetBoundary) else path.offset(0)


def _stations(path, profile, extent, twist, slices, fa, fs, _fn, profile_fn, path_fn, rotational):
    """Match Python OpenSCAD 3 sweep refinement, retaining the driving operation.

    The backend exposes no public station iterator. Isolate its internal
    sampler here and sample per segment to retain ledges and reversed order.
    """
    from pythonopenscad._extrusion_profile import _sample_profile
    from pythonopenscad.modifier import get_fragments_from_fn_fa_fs

    step = math.inf
    if rotational:
        radius = max(abs(pt[0]) for pt in _boundary(path).bounds())
        fragments = get_fragments_from_fn_fa_fs(radius, _fn, fa, fs)
        step = abs(extent) / max(4, math.ceil(abs(extent)*fragments/360))
    elif twist:
        step = abs(extent) / (slices or max(16, math.ceil(abs(twist)/90)))
    stations = []
    for segment in profile.segments[::-1] if profile.reverse else profile.segments:
        counts = {k: n for k, n in profile.segment_fn if k == segment.id}
        part = posc.ExtrusionProfile((segment,), reverse=profile.reverse, segment_fn=counts)
        strips = _sample_profile(part, profile_fn, _fn, step)
        stations.extend((d, h, segment.id) for (d, h) in (strip.start for strip in strips))
    if not rotational or abs(extent) != 360:
        stations.append((strips[-1].end[0], extent, segment.id))
    return stations


def _profile_layers(sweep):
    options = sweep.settings
    base = _boundary(options["path"])
    profile = options["profile"]
    stations = _stations(**options, rotational=sweep.angle is not None)
    distances = [base.distance + d for d, _, _ in stations]
    cache = {}
    polygons = None
    for i, (distance, (_, position, key)) in enumerate(zip(distances, stations)):
        if distance not in cache:
            try:
                if profile.join != "round" and distance:
                    raise ValueError("Mesh join")
                cache[distance] = _section(base.path.offset(distance), sweep.operations)
            except ValueError:
                # Non-round polygon joins and singular offsets may have no
                # analytic frame. Use actual mesh contours without guessed links.
                if polygons is None:
                    from pythonopenscad._profiled_extrude import _resolved_rings
                    polygons = _resolved_rings(base, distances, {"fn": options["path_fn"]}, profile)
                points = polygons[i].outline
                piece = dict(ids=[], sources=[], start=_xy(complex(*points[0])),
                             command="".join("L"+_xy(complex(*pt)) for pt in points[1:])+"Z")
                cache[distance] = dict(rings=[[piece]], offset=distance,
                                       bounds=[points.min(axis=0), points.max(axis=0)])
        yield dict(cache[distance], position=position, driver=_source(sweep.drivers[key]),
                   profilePoint=[stations[i][0], -position], driverId=key)


def _profile_command(curve):
    """Draw the open profile independently of the tessellation of its layers."""
    start = "M" + _xy(curve.start)
    if isinstance(curve, posc.path.Line):
        return start + "L" + _xy(curve.end)
    if isinstance(curve, posc.path.QuadraticBezier):
        return start + "Q" + _xy(curve.control) + " " + _xy(curve.end)
    if isinstance(curve, posc.path.CubicBezier):
        return start + "C" + " ".join(map(_xy, (curve.control1, curve.control2, curve.end)))
    if isinstance(curve, posc.path.EllipticalArc):
        radius = abs(curve.x_axis)
        direction = int(curve.sweep_angle * (curve.x_axis.conjugate()*curve.y_axis).imag < 0)
        points = curve.evaluate(np.linspace(0., 1., 5))
        return start + "".join(f"A{radius:.12g},{radius:.12g} 0 0 {direction} {_xy(complex(*pt))}"
                               for pt in points[1:])
    raise ValueError("Unsupported profile primitive")


def diagram(sweep):
    if sweep.constant is not None:
        from ._path_extrusion import _outline
        boundary, _, ops = _outline(sweep.constant, posc.path)
        layers = [dict(_section(boundary, ops), position=0.)]
        kind = "Offset"
    elif sweep.settings:
        layers = list(_profile_layers(sweep))
        kind = "Profile"
    else:
        kind = "Factory"
        layers = [dict(_section(_boundary(path), ops), position=h, parameter=r)
                  for r, (h, path, ops) in sorted(sweep.layers.items())]
    bounds = np.array([layer.pop("bounds") for layer in layers])
    x, y = bounds[:, 0].min(axis=0)
    right, top = bounds[:, 1].max(axis=0)
    pad = .12*max(right-x, top-y)
    return dict(kind=kind, name=sweep.name, rotary=sweep.angle is not None, layers=layers,
                view=[x-pad, -top-pad, right-x+2*pad, top-y+2*pad], tolerance=FIT_MM,
                profile=[dict(key=k, d=_profile_command(op.curve)) for k, op in sweep.drivers.items()])


def sweep_data(paths):
    """Connect source outlines to the same path IDs the legacy viewer uses."""
    path_ids = {path: f"path{i}" for i, path in enumerate(paths)}
    diagrams = []
    warnings = []
    for sweep in getattr(paths, "sweeps", ()):
        try:
            group = diagram(sweep)
        except (ValueError, ImportError) as error:
            warnings.append(dict(name=sweep.name, message=str(error)))
            continue
        if sweep.profile_path is not None:
            group["profilePathId"] = path_ids[sweep.profile_path]
        for layer in group["layers"]:
            if sweep.originals:
                original = sweep.originals[layer["parameter"]]
            else:
                original = sweep.outline_path if sweep.outline_path is not None else sweep.constant
            layer["pathId"] = path_ids[original]
        diagrams.append(group)
    return diagrams, warnings


def encoded_sweeps(diagrams, output_dir=None):
    from .svg_renderer import normalize_path

    # Keep machine-specific roots out of the exported path data. Local HTML
    # can resolve relative source locations against its own file URL.
    def relative(filename):
        if output_dir is not None:
            try:
                return Path(os.path.relpath(filename, output_dir)).as_posix()
            except ValueError:
                pass  # Different Windows drives.
        return normalize_path(filename)

    def encode(value):
        if isinstance(value, dict):
            return {k: relative(v) if k == "file" else encode(v) for k, v in value.items()}
        if isinstance(value, list):
            return [encode(item) for item in value]
        return value

    return encode(diagrams)


def inspector(payload, output_dir=None):
    """One unavailable section must not suppress the original SVG document."""
    diagrams, warnings = payload
    notice = "".join(f"<p>{escape(w['name'])} · Sections unavailable. {escape(w['message'])}</p>"
                     for w in warnings)
    if not diagrams:
        return notice
    data = json.dumps(encoded_sweeps(diagrams, output_dir), separators=(",", ":"),
                      default=lambda value: value.tolist(), allow_nan=False)
    template = Path(__file__).with_name("_sweep_svg.html").read_text(encoding="utf-8")
    return notice + template.replace("/*SWEEPS*/", data.replace("<", r"\u003c"))
