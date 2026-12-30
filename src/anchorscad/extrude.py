'''
Created on 7 Jan 2021

@author: gianni
'''

from collections.abc import Iterable
from copy import copy
from abc import ABC, abstractmethod
from types import FunctionType
from typing import Any, Callable, Dict, List, Tuple, Union, overload

from frozendict import frozendict

import anchorscad.core as core
from datatrees import datatree, dtfield
from dataclasses import replace
import anchorscad_lib.linear as l
from anchorscad import path_mesh as _path_mesh
from anchorscad.path_utils import remove_colinear_points
from anchorscad.polyhedron_from_planes import (
    EmptyPolyhedron,
    face_to_cut_plane,
    polyhedron_from_planes,
)
import numpy as np
import traceback as tb
import numbers
import manifold3d as m3d
import pythonopenscad as posc


class DuplicateNameException(Exception):
    '''The name requested is already used.'''

class MoveNotAllowedException(Exception):
    '''Attempt to insert a move in a closed path.'''
    
class InvalidSplineParametersException(Exception):
    '''PathBuiler.spine requires 3 control points or 2 points and a length.'''
    
class IncorrectAnchorArgsException(Exception):
    '''Unable to interpret args.'''
    
class UnknownOperationException(Exception):
    '''Requested anchor is not found.'''
    
class UnableToFitCircleWithGivenParameters(Exception):
    '''There was no solution to the requested arc. Try a spline.'''
    
class TooFewPointsInPath(Exception):
    '''There were too few points in the given path.'''
    
class MultiplePathPolygonBuilderNotImplemented(Exception):
    '''Paths with multiple polygons are not implemented yet.'''
    
class PathElelementNotFound(Exception):
    '''The requested path element was not found.'''

class AzimuthNotPossibleOnSegment(Exception):
    '''The requested azimuth is not possible for given segment.'''
    
class OffsetOutOfRange(Exception):
    '''Path segment position with the offset is not possible for the geometry.'''
    
class CutCausedMultiplePathsUnimplemented(Exception):
    '''Cutting a path at the Y axis caused the path to split into more than 1.'''
    
class NameNotFoundException(Exception):
    '''The requested name was not found.'''

class CannotBuildConstructionException(Exception):
    '''Constructions can only be closed, not built.'''

EPSILON=1e-6

POINT2=Union[Tuple[float, float], np.ndarray, l.GVector, List[float]]
NAME=Any

def strict_t_or_none(v, t):
    if v is None or v == 'None':
        return None
    
    if isinstance(v, str):
        raise TypeError(
            'Was provided a string value but expecting a numeric value or None.')
    return t(v)

def strict_int_or_none(v):
    return strict_t_or_none(v, int)

def strict_float_or_none(v):
    return strict_t_or_none(v, float)

def strict_angle_or_none(v):
    return strict_t_or_none(v, l.angle)

LIST_2_FLOAT_OR_NONE = l.list_of(strict_float_or_none, len_min_max=(2, 2), fill_to_min=None)
LIST_2_INT_OR_NONE = l.list_of(strict_float_or_none, len_min_max=(2, 2), fill_to_min=None)
LIST_2_ANGLE_OR_NONE = l.list_of(strict_angle_or_none, len_min_max=(2, 2), fill_to_min=None)
LIST_3_ANGLE_OR_NONE = l.list_of(strict_angle_or_none, len_min_max=(3, 3), fill_to_min=None)
LIST_2_FLOAT = l.list_of(l.strict_float, len_min_max=(2, 3), fill_to_min=0.0)
LIST_3_FLOAT = l.list_of(l.strict_float, len_min_max=(3, 3), fill_to_min=0.0)
LIST_2X2_FLOAT = l.list_of(LIST_2_FLOAT, len_min_max=(2, 2), fill_to_min=None)
LIST_3X2_FLOAT = l.list_of(LIST_2_FLOAT, len_min_max=(3, 3), fill_to_min=None)
LIST_23X2_FLOAT = l.list_of(LIST_2_FLOAT, len_min_max=(2, 3), fill_to_min=None)

def _vlen2(v):
    '''Returns the sqaure of the length of a vector.'''
    return np.sum(v**2)

def _vlen(v):
    '''Returns the length of a vector.'''
    return np.sqrt(np.sum(v**2))

def _normalize(v):
    d = _vlen(v)
    if d == 0:
        raise ValueError('Cannot normalize a zero length vector.')
    return v / d

def extentsof(p: np.ndarray) -> np.ndarray:
    return np.array((p.min(axis=0), p.max(axis=0)))


@datatree(frozen=True)
class CubicSpline():
    '''Cubic spline evaluator, extents and inflection point finder.'''
    p: object=dtfield(doc='The control points for the spline.')
    dimensions: int=dtfield(
        self_default=lambda s: len(s.p[0]),
        init=True, 
        doc='The number of dimensions in the spline.')
    coefs: np.ndarray=dtfield(init=False)
    
    COEFFICIENTS=np.array([
        [-1.,  3, -3,  1 ],
        [  3, -6,  3,  0 ],
        [ -3,  3,  0,  0 ],
        [  1,  0,  0,  0 ]])
    
    #@staticmethod # For some reason this breaks on Raspberry Pi OS.
    def _dcoeffs_builder(dims):
        zero_order_derivative_coeffs=np.array([[1.] * dims, [1] * dims, [1] * dims, [1] * dims])
        derivative_coeffs=np.array([[3.] * dims, [2] * dims, [1] * dims, [0] * dims])
        second_derivative=np.array([[6] * dims, [2] * dims, [0] * dims, [0] * dims])
        return (zero_order_derivative_coeffs, derivative_coeffs, second_derivative)
    
    DERIVATIVE_COEFFS = tuple((
        _dcoeffs_builder(1), 
        _dcoeffs_builder(2), 
        _dcoeffs_builder(3), ))
    
    def _dcoeffs(self, deivative_order):
        return self.DERIVATIVE_COEFFS[self.dimensions - 1][deivative_order]
        
    def __post_init__(self):
        object.__setattr__(self, 'coefs', np.matmul(self.COEFFICIENTS, self.p))
    
    def _make_ta3(self, t):
        t2 = t * t
        t3 = t2 * t
        ta = np.tile([t3, t2, t, 1], (self.dimensions, 1)).T
        return ta
        
    def _make_ta2(self, t):
        t2 = t * t
        ta = np.tile([t2, t, 1, 0], (self.dimensions, 1)).T
        return ta
    
    def evaluate(self, t):
        return np.sum(np.multiply(self.coefs, self._make_ta3(t)), axis=0)
  
    @classmethod
    def find_roots(cls, a, b, c, *, t_range: Tuple[float, float]=(0.0, 1.0)):
        '''Find roots of quadratic polynomial that are between t_range.'''
        # a, b, c are quadratic coefficients i.e. at^2 + bt + c
        if a == 0:
            # Degenerate curve is a linear. Only one possible root.
            if b == 0:
                # Degenerate curve is constant so there is no 0 gradient.
                return ()
            t = -c / b
            
            return (t,) if  t >= t_range[0] and t <= t_range[1] else ()
    
        b2_4ac = b * b - 4 * a * c
        if b2_4ac < 0:
            if b2_4ac > -EPSILON: # Could be a rounding error, so treat as 0.
                b2_4ac = 0
            else:
                # Complex roots - no answer.
                return ()
    
        sqrt_b2_4ac = np.sqrt(b2_4ac)
        two_a = 2 * a
    
        values = ((-b + sqrt_b2_4ac) / two_a, (-b - sqrt_b2_4ac) / two_a)
        return tuple(t for t in values if t >= t_range[0] and t <= t_range[1])
    
    # Solve for minima and maxima over t. There are two possible locations 
    # for each axis. The results for t outside of the bounds 0-1 are ignored
    # since the cubic spline is only interpolated in those bounds.
    def curve_maxima_minima_t(self, t_range: Tuple[float, float]=(0.0, 1.0)):
        '''Returns a dict with an entry for each dimension containing a list of
        t for each minima or maxima found.'''
        # Splines are defined only for t in the range [0..1] however the curve may
        # go beyond those points. Each axis has a potential of two roots.
        d_coefs = self.coefs * self._dcoeffs(1)
        return dict((i, self.find_roots(*(d_coefs[0:3, i]), t_range=t_range)) 
                    for i in range(self.dimensions))

    def curve_inflexion_t(self, t_range: Tuple[float, float]=(0.0, 1.0)):
        '''Returns a dict with an entry for each dimension containing a list of
        t for each inflection point found.'''
        # Splines are defined only for t in the range [0..1] however the curve may
        # go beyond those points. Each axis has a potential of two roots.
        d_coefs = self.coefs * self._dcoeffs(2)
        return dict((i, self.find_roots(0., *(d_coefs[0:2, i]), t_range=t_range))
                    for i in range(self.dimensions))
    
    def derivative(self, t):
        return -np.sum(
            np.multiply(
                np.multiply(self.coefs, self._dcoeffs(1)), self._make_ta2(t)), axis=0)
    
    def normal2d(self, t, dims=[0, 1]):
        '''Returns the normal to the curve at t for the 2 given dimensions.'''
        d = self.derivative(t)
        vr = np.array([d[dims[1]], -d[dims[0]]])
        d = np.sqrt(np.sum(vr**2))
        return vr / d
    
    def extremes(self):
        roots = self.curve_maxima_minima_t()
        t_values = [0.0, 1.0]
        for v in roots.values():
            t_values.extend(v)
        t_values.sort()
        return np.array(tuple(self.evaluate(t) for t in t_values if t >= 0 and t <= 1))
    
    def extents(self):
        extr = self.extremes()
        return extentsof(extr)
    
    def transform(self, m: l.GMatrix) -> 'CubicSpline':
        '''Returns a new spline transformed by the matrix m.'''
        new_p = list((m * to_gvector(p)).A[0:self.dimensions] for p in self.p)
        return CubicSpline(np.array(new_p), self.dimensions)
    
    
    def azimuth_t(self, angle: Union[float, l.Angle]=0, t_end: bool=False, 
                t_range: Tuple[float, float]=(0.0, 1.0)) -> Tuple[float, ...]:
        '''Returns the list of t where the tangent is at the given angle from the beginning of the
        given t_range. The angle is in degrees or Angle.'''
        
        angle = l.angle(angle)
        
        start_slope = self.normal2d(t_range[1 if t_end else 0])
        start_rot: l.GMatrix = l.rotZ(sinr_cosr=(start_slope[1], -start_slope[0]))
        
        qs: CubicSpline = self.transform(l.rotZ(angle.inv()) * start_rot)
        
        roots = qs.curve_maxima_minima_t(t_range)

        return sorted(roots[0])


@datatree(frozen=True)
class QuadraticSpline():
    '''Quadratic spline evaluator, extents and inflection point finder.'''
    p: object=dtfield(doc='The control points for the spline.')
    dimensions: int=dtfield(
        self_default=lambda s: len(s.p[0]),
        init=True, 
        doc='The number of dimensions in the spline.')
    coefs: np.ndarray=dtfield(init=False)
    
    COEFFICIENTS=np.array([
        [  1., -2,  1 ],
        [ -2.,  2,  0 ],
        [  1.,  0,  0 ]])
    
    #@staticmethod # For some reason this breaks on Raspberry Pi OS.
    def _dcoeffs_builder(dims):
        zero_order_derivative_coeffs=np.array([[1.] * dims, [1] * dims, [1] * dims])
        derivative_coeffs=np.array([[2] * dims, [1] * dims, [0] * dims])
        second_derivative=np.array([[2] * dims, [0] * dims, [0] * dims])
        return (zero_order_derivative_coeffs, derivative_coeffs, second_derivative)
    
    DERIVATIVE_COEFFS = tuple((
        _dcoeffs_builder(1), 
        _dcoeffs_builder(2), 
        _dcoeffs_builder(3), ))
    
    def _dcoeffs(self, deivative_order):
        return self.DERIVATIVE_COEFFS[self.dimensions - 1][deivative_order]
        
    def __post_init__(self):
        object.__setattr__(self, 'coefs', np.matmul(self.COEFFICIENTS, self.p))
    
    def _qmake_ta2(self, t):
        ta = np.tile([t**2, t, 1], (self.dimensions, 1)).T
        return ta
        
    def _qmake_ta1(self, t):
        ta = np.tile([t, 1, 0], (self.dimensions, 1)).T
        return ta
    
    def evaluate(self, t):
        return np.sum(np.multiply(self.coefs, self._qmake_ta2(t)), axis=0)
    
    @classmethod
    def find_roots(cls, a, b, *, t_range: Tuple[float, float]=(0.0, 1.0)):
        '''Find roots of linear equation that are between t_range.'''
        # There either 1 or no roots.
        if a == 0:
            # Degenerate curve is constant so there is no 0 gradient.
            return ()
        
        # Only return the root if it is within the range.
        t = -b / a
        return (t,) if  t >= t_range[0] and t <= t_range[1] else ()

    # Solve for minima and maxima over t. There are two possible locations 
    # for each axis. The results for t outside of the bounds 0-1 are ignored
    # since the cubic spline is only interpolated in those bounds.
    def curve_maxima_minima_t(self, t_range: Tuple[float, float]=(0.0, 1.0)):
        '''Returns a dict with an entry for each dimension containing a list of
        t for each minima or maxima found.'''
        # Splines are defined only for t in the range [0..1] however the curve may
        # go beyond those points. Each axis has a potential of two roots.
        d_coefs = self.coefs * self._dcoeffs(1)
        return dict((i, self.find_roots(*(d_coefs[0:2, i]), t_range=t_range)) 
                    for i in range(self.dimensions))

    def curve_inflexion_t(self, t_range: Tuple[float, float]=(0.0, 1.0)):
        '''Returns a dict with an entry for each dimension containing a list of
        t for each inflection point found.'''
        
        # Quadradic splines have no inflection points since their second order
        # derivative is constant.
        return dict((i, ()) for i in range(self.dimensions))
    
    def derivative(self, t):
        return -np.sum(
            np.multiply(
                np.multiply(self.coefs, self._dcoeffs(1)), self._qmake_ta1(t)), axis=0)
    
    def normal2d(self, t, dims=[0, 1]):
        '''Returns the normal to the curve at t for the 2 given dimensions.'''
        d = self.derivative(t)
        vr = np.array([d[dims[1]], -d[dims[0]]])
        d = np.sqrt(np.sum(vr**2))
        return vr / d
    
    def extremes(self):
        roots = self.curve_maxima_minima_t()
        t_values = [0.0, 1.0]
        for v in roots.values():
            t_values.extend(v)
        t_values.sort()
        return np.array(tuple(self.evaluate(t) for t in t_values if t >= 0 and t <= 1))
    
    def extents(self):
        extr = self.extremes()
        return extentsof(extr)
    
    def transform(self, m: l.GMatrix) -> 'QuadraticSpline':
        '''Returns a new spline transformed by the matrix m.'''
        new_p = list((m * to_gvector(p)).A[0:self.dimensions] for p in self.p)
        return QuadraticSpline(np.array(new_p), self.dimensions)
    
    def azimuth_t(self, angle: float | l.Angle=0, t_end: bool=False, 
                t_range: Tuple[float, float]=(0.0, 1.0)) -> Tuple[float, ...]:
        '''Returns the list of t where the tangent is at the given angle from the beginning of the
        given t_range. The angle is in degrees or Angle.'''
        
        angle = l.angle(angle)
        
        start_slope = self.normal2d(t_range[1 if t_end else 0])
        start_rot: l.GMatrix = l.rotZ(sinr_cosr=(-start_slope[1], start_slope[0]))
        
        qs: QuadraticSpline = self.transform(angle.inv().rotZ * start_rot)
        
        roots = qs.curve_maxima_minima_t(t_range)

        return sorted(roots[0])


def _normal_of_2d(v1, v2, dims=[0, 1]):
    vr = np.array(v1)
    vr[dims[0]] = v1[dims[1]] - v2[dims[1]]
    vr[dims[1]] = v2[dims[0]] - v1[dims[0]]
    d = np.sqrt(np.sum(vr * vr))
    return vr / d

def adder(a, b):
    if a is None:
        return None
    if b is None:
        return a
    return a + b

def _traceback(trace_level: int=5) -> tb.FrameSummary:
    '''Returns the frame summary for the frame_no.'''
    return tb.extract_stack(limit=trace_level)[1 - trace_level]


@datatree(frozen=True, provide_override_field=False)
class OpBase(ABC):
    '''Base class for path operations (move, line, arc and spline).
    '''
    # Implementation state should consist of control points that can be easily 
    # transformed via a matrix multiplication.
    
    trace: tb.FrameSummary=dtfield(
        default_factory=_traceback, 
        repr=False,
        compare=False)
    
    def _as_non_defaults_dict(self):
        return dict((k, getattr(self, k)) 
                    for k in core.annotation_keys(self) 
                        if getattr(self, k) is not None and k != 'prev_op')
        
    def is_move(self):
        return False
    
    def render_as_svg(self, svg_model):
        raise NotImplementedError('Derived class must implement this.')
    
    def get_centre(self) -> Union[np.array, None]:
        '''Returns the centre of the operation, if the operation has a centre.'''
        return None

    def azimuth_t(self, angle: Union[float, l.Angle]=0, t_end: bool=False, 
                t_range: Tuple[float, float]=(0.0, 1.0)) -> tuple[float, ...] | None:
        # Base implementation defaults to not having an azimuth.
        return None
    
    def position(self, t: float, apply_offset: bool=True):
        '''Returns the position of the operation at t with the offset applied.'''
        base_pos = self.base_position(t)
        if apply_offset:
            offset: float = self.get_offset()
            if not offset:
                return self.base_position(t)
            d = self.direction_normalized(t)
            n = np.array([d[1], -d[0]])
            return base_pos + n * offset
        return base_pos
    
    @abstractmethod
    def lastPosition(self) -> np.ndarray:
        '''Returns the end (t=1) position of the operation.'''
        pass
    
    @abstractmethod
    def base_position(self, t: float) -> np.ndarray:
        '''Returns the pre offset position of the operation at t.'''
        pass
    
    @abstractmethod
    def direction_normalized(self, t: float) -> np.ndarray:
        '''Returns the direction of the operation at t.'''
        pass
    
    @abstractmethod
    def transform(self, m : l.GMatrix) -> 'OpBase':
        '''Returns a new operation transformed by the matrix m.'''
        pass
    
    def apply_modifier(self, path_modifier: 'PathModifier', next_op: 'OpBase') -> 'OpBase':
        '''Returns a new operation with the modifier applied.'''
        
        return replace(self, path_modifier=path_modifier)
    
    def get_offset(self):
        '''Returns the offset of the operation.'''
        if self.path_modifier is None:
            return 0.0
        return self.path_modifier.offset
    
    @abstractmethod
    def extremes(self) -> np.array:
        pass
    

@datatree
class OpMetaData():
    '''The Op and parameters used to generate the point.'''
    op: OpBase
    point: tuple
    count: int=None
    t: float=None
    dupe_ops_md: list=dtfield(default_factory=list, init=False)

    
@datatree()
class MapBuilder:
    '''Builder for a map of points to the OpMetaData associated with the point.'''
    opmap: List[OpMetaData]=dtfield(default_factory=list)
    
    def append(self, op: OpBase, point: tuple, count: int=None, t: float=None):
        self.opmap.append(OpMetaData(op, point, count, t))


@datatree()
class NullMapBuilder:
    '''A null builder'''
    opmap: List[OpMetaData]=None
    
    def append(self, op: OpBase, point: tuple, count: int=None, t: float=None):
        pass


@datatree(frozen=True)
class JoinType:
    '''The type of offset to apply.'''
    join_type: int


@datatree(frozen=True)
class PathModifier:
    '''A modifier for a path. This is used to provide an calculate anchors.'''
    
    OFFSET_ROUND=JoinType(m3d.JoinType.Round)
    OFFSET_MITRE=JoinType(m3d.JoinType.Miter)
    OFFSET_SQUARE=JoinType(m3d.JoinType.Square)
    
    offset: float=0.0
    join_type: JoinType=dtfield(OFFSET_ROUND, doc='The type of joins to apply.')
    mitre_limit: float=dtfield(2, doc='The miter limit for the offset.')
    circular_segments: int=dtfield(
        8, 
        doc='The number of circular segments to use for the offset. meta_data.fn is used if None.')
    trim_negx: bool=dtfield(False, doc='Trim the parts of the path that have negative X.')
    
    def add_offset(self, offset: float) -> 'PathModifier':
        return replace(self, offset=self.offset + offset)
    
    def round(self) -> 'PathModifier':
        return replace(self, join_type=self.OFFSET_ROUND)
    
    def mitre(self) -> 'PathModifier':
        return replace(self, join_type=self.OFFSET_MITRE)
    
    def square(self) -> 'PathModifier':
        return replace(self, join_type=self.OFFSET_SQUARE)
    
    def segments(self, segments: int) -> 'PathModifier':
        return replace(self, circular_segments=segments)
    
    @classmethod
    def with_offset(cls, offset: float) -> 'PathModifier':
        return PathModifier(offset=offset)
    
    @classmethod
    def with_segments(cls, circular_segments: int) -> 'PathModifier':
        return PathModifier(circular_segments=circular_segments)
    
    @classmethod
    def as_round(cls) -> 'PathModifier':
        return PathModifier(join_type=cls.OFFSET_ROUND)
    
    @classmethod
    def as_mitre(cls) -> 'PathModifier':
        return PathModifier(join_type=cls.OFFSET_MITRE)
    
    @classmethod
    def as_square(cls) -> 'PathModifier':
        return PathModifier(join_type=cls.OFFSET_SQUARE)


MISSING_PATH_MODIFIER = object()


def _eval_overlapping_range(a, b, tolerance=EPSILON):
    '''Returns the range of a that overlaps with b. The ranges may be directional,
    i.e. a may be [0, 10] or [10, 0] and are identical.'''
    
    a = a if a[0] < a[1] else (a[1], a[0])
    b = b if b[0] < b[1] else (b[1], b[0])
    
    # If the ranges do not overlap then return None.
    if b[0] + tolerance > a[1] or b[1] < a[0] + tolerance:
        return None

    return (max(a[0], b[0]), min(a[1], b[1]))   

def _eval_removed_range(base_range: np.ndarray, remove_range: np.ndarray, tolerance=EPSILON) -> Tuple[np.ndarray]:
    '''Returns 0, 1 or 2 ranges that are the result of removing the remove_range from
    the base_range.
    The ranges must overlap or touch.
    If the remove range is None or smaller than the tolerance then the base range is returned.
    '''
    
    if remove_range is None or np.abs(remove_range[0] - remove_range[1]) < tolerance:
        return (base_range,)
    
    # If the start of the ranges is the same:
    if np.abs(remove_range[0] - base_range[0]) < tolerance:
        # if the end of the remove range is the same or greater than the base range
        if remove_range[1] - base_range[1] > -tolerance:
            return ()  # Nothing remains.
        # The remove range is inside the base range.
        return (np.array((remove_range[1], base_range[1])),)
        
    # If the end of the ranges is the same:
    if np.abs(remove_range[1] - base_range[1]) < tolerance:
        # The remove range is inside the base range.
        return (np.array((base_range[0], remove_range[0])),)
    
    return (np.array((base_range[0], remove_range[0])),
                np.array((remove_range[1], base_range[1])))

   
@datatree
class Segment:
    points: List[np.ndarray]  # 2 points
    
    def __init__(self, points: List[np.ndarray]):
        self.points = np.array(LIST_2_FLOAT(points))

    def isparallel(self, other: 'Segment', tolerance=EPSILON):
        '''Returns true if the two segments are parallel.'''
        v1 = self.points[1] - self.points[0]
        v2 = other.points[1] - other.points[0]
        cross = v1[0]*v2[1] - v1[1]*v2[0]
        return np.abs(cross) < tolerance
    
    def iscolinear(self, other: 'Segment', tolerance=EPSILON):
        '''Returns true if the two segments are colinear.'''
        return self.isparallel(other, tolerance) and self.ispointon(other.points[0], tolerance)
    
    def ispointon(self, point: np.ndarray, tolerance=EPSILON):
        '''Returns true if the point is on the segment.'''
        v1 = self.points[1] - self.points[0]
        v2 = point - self.points[0]
        cross = v1[0]*v2[1] - v1[1]*v2[0]
        return np.abs(cross) < tolerance
        
    def rebuild_segment(self, 
            ranges: List[np.ndarray], direction: np.ndarray, origin: np.ndarray) -> 'Segment':
        '''Returns a new segment that is the range of this segment.'''
        if not ranges:
            return None # No range left.
        
        assert len(ranges) == 1, 'Merge of ranges not implemented yet.'
        
        range = ranges[0]
        
        points = [origin + direction * range[0], origin + direction * range[1]]
        
        return Segment(points)
        
    
    def _remove_coincidence(self, other: 'Segment') -> Tuple['Segment', 'Segment']:
        '''Removes the coincident part of the segments. This assumes they are colinear'''
        # The vector referenced to the start of this segment.
        v = self.points[1] - self.points[0]
        v_len = _vlen(v)
        v_dir = v / v_len
        
        # The start and ends of the last segment which may overlap.
        w = other.points - self.points[0]
    
        other_range = np.dot(w, v_dir)
        self_range = np.array([0.0, v_len])
        overlapping_range = _eval_overlapping_range(self_range, other_range)
        
        self_remaining = _eval_removed_range(self_range, overlapping_range)
        other_remaining = _eval_removed_range(other_range, overlapping_range)
        
        new_self = self.rebuild_segment(self_remaining, v_dir, self.points[0])
        new_other = self.rebuild_segment(other_remaining, v_dir, self.points[0])
        
        return new_self, new_other
    
    def remove_colinear_segment(self, other: 'Segment', tolerance=EPSILON):
        '''Return a replacement set of segments.'''
        
        # if the segments are not colinear, then no change is needed.
        if not self.iscolinear(other, tolerance):
            return self, other
        
        segments = self._remove_coincidence(other)
        
        return segments


def _line_segments(start, end, attrs):
    if attrs.fn:
        return attrs.fn
    if attrs.fs:
        return max(1, int(np.ceil(_vlen(end - start) / attrs.fs)))
    return 4


def clean_polygons(points: np.ndarray, colinear_remove: bool, tolerance=EPSILON) -> np.ndarray:
    '''Returns a cleaned polygon. Removes colinear segments.'''
    if colinear_remove and len(points) > 2:
        points = remove_colinear_points(points, tolerance)
    
    last_len = 0
    
    # Remove colinear segments until there are no more to remove.
    while len(points) != last_len:
        
        last_len = len(points)
        if last_len < 3:
            return points
        
        last = Segment(points[-2:][::-1])
        first = Segment(points[:2])

        new_first, new_last = first.remove_colinear_segment(last)
        
        if not new_first:
            points = points[1:]
        else:
            points[0:2] = new_first.points
            
        if not new_last:
            points = points[:-1]
        else:
            points[-2:] = new_last.points[::-1]
            
        if colinear_remove:
            points = remove_colinear_points(points, tolerance)

    # Remove the last point if it is almost the same as the first.
    if _vlen(points[0] - points[-1]) < tolerance:
        points = points[:-1]

    return points

@datatree
class MappedPolygon:
    '''A polygon with a map of points to the OpMetaData associated with the point.'''
    path: 'Path'
    meta_data: core.ModelAttributes
    map_builder_type: FunctionType=NullMapBuilder
    epsilon: float=EPSILON
    points: np.ndarray=dtfield(init=False)
    ranges: np.ndarray=dtfield(init=False)
    opmap: List[OpMetaData]=dtfield(init=False)
    cleaned_polygons: np.ndarray=dtfield(default=None, init=False)
    _cleaned_tolerance: float=dtfield(default=None, init=False, repr=False, compare=False)
    
    def __post_init__(self):
        self.points, self.ranges, self.opmap = self.path.polygons_with_map_ops(
            self.meta_data,
            map_builder_type=self.map_builder_type)
    
    def cleaned(self, tolerance=EPSILON):
        '''Returns a cleaned polygon. Removes colinear segments. If colinear_remove
        is False and removes overlappiing end segments.'''
        
        if self.ranges:
            return self.points
        if self.cleaned_polygons is None or self._cleaned_tolerance != tolerance:
            self.cleaned_polygons = clean_polygons(
                self.points.copy(), not self.meta_data.segment_lines, tolerance=tolerance)
            self._cleaned_tolerance = tolerance
        return self.cleaned_polygons


@datatree
class _Segment:
    points: List[np.ndarray]  # 2D points
    start_idx: int = -1
    end_idx: int= -1

    IS_START = True
    
    def val(self):
        return self.points[0]
    
    def other_end_val(self):
        return self.points[-1]
    
    def set_idx(self, idx):
        self.start_idx = idx
        
    def set_end_idx(self, idx):
        self.end_idx = idx
        
    def segment(self) -> '_Segment':
        return self


@datatree
class _EndSegment:
    segment: Segment
    
    IS_START = False 
    
    def val(self):
        return self.segment.other_end_val()       
    
    def other_end_val(self):
        return self.segment.val()
    
    def set_idx(self, idx):
        self.segment.set_end_idx(idx)
        
    def segment(self) -> _Segment:
        return self.segment
        

@datatree(frozen=True)
class Path():
    '''Encapsulated a "path" generate by a list of path "Op"s (move, line, arc etc).
    Each move op indicates a separate path. This can be a hole (anticlockwise) or a
    polygon (clockwise).
    A Path can generate a polygon with a differing number of facets or extents 
    (bounding box) or can be transformed into another path using a [ad.GMatrix].
    
    '''
    ops: Tuple[OpBase, ...]
    name_map: Dict[str, OpBase]  # frozendict
    path_modifier: PathModifier=dtfield(default=None)
    constructions: List['Construction']=dtfield(default=None)
    reverse: bool=False

    def get_node(self, name) -> OpBase | None:
        return self.name_map.get(name, None)
    
    def get_centre_of(self, name) -> Union[np.array, None]:
        node = self.get_node(name)
        if not node:
            raise PathElelementNotFound(f'Unable to find path element: {name}')
        return node.get_centre()
    
    def at_node_t(self, path_node_name, t: float = 0) -> tuple[np.array, np.array]:
        """Returns the position and tangent at the given t value."""
        node = self.get_node(path_node_name)
        if not node:
            raise PathElelementNotFound(f'Unable to find path element: {path_node_name}')
        return node.position(t), node.direction_normalized(t)
    
    def at_centre_of(self, name: str, alt_name: str | None=None, t: float=0) -> tuple[np.array, np.array]:
        """Returns the position and tangent at the centre of the path element."""
        node = self.get_node(name)
        if not node:
            raise PathElelementNotFound(f'Unable to find path element named: "{name}"')
        centre = node.get_centre()
        if centre is None:
            raise UnknownOperationException(f'Segment has no "centre" property: {name}')
        if alt_name:
            dir_node = self.get_node(alt_name)
            if not dir_node:
                raise PathElelementNotFound(f'Unable to find path element named: "{alt_name}"')
        else:
            dir_node = node
        dir = dir_node.direction_normalized(t)
        return centre, dir
    
    @overload
    def at_pos_dir(self, name: str, t: float) -> tuple[np.array, np.array]:
        """Returns the position at the given t value."""
        ...
    
    @overload
    def at_pos_dir(self, name: str, azimuth: float | l.Angle, t_index: int=0) -> tuple[np.array, np.array]:
        """Returns the position and tangent at the given azimuth and t value."""
        ...
        
    @overload
    def at_pos_dir(self, centre: str, alt_name: str | None=None, t: float=0) -> tuple[np.array, np.array]:
        """Returns the position of the centre of the path element "centre" the direction at
        the given t value and optionally the alternate segment name "alt_name".
        ."""
        ...
    
    def at_pos_dir(self, *args, **kwargs) -> tuple[np.array, np.array]:
        """Returns the position and tangent for the given anchor params.
        """
        if 'azimuth' in kwargs:
            angle = kwargs.pop('azimuth')
            return self.at_azimuth_t(*args, angle=angle, **kwargs)
        
        if 'centre' in kwargs:
            name = kwargs.pop('centre')
            return self.at_centre_of(name, *args, **kwargs)
        
        return self.at_node_t(*args, **kwargs)
    
    def at(self, *args, **kwargs) -> l.GMatrix:
        """Returns the GMatrix for the given anchor params - this rotates about the z axis
        and translates only in the x, y plane.
        """
        pos, dir = self.at_pos_dir(*args, **kwargs)
        
        return l.translate((*pos, 0)) * l.angle(cosr_sinr=dir).rotZ
    
    def at_azimuth_t(self, name, angle: float | l.Angle=0, t_end: bool=False, 
                t_range: Tuple[float, float]=(0.0, 1.0), t_index: int=0) \
                    -> tuple[np.ndarray, np.ndarray]:
        """Returns the position and tangent at the given azimuth and t value.
        Args:
            name: The name of the path element.
            angle: The angle (in degrees or l.Angle) which it is desired to find the t.
            t_end: If True then the angle is measured from the end of the segment.
            t_range: The range of t to search for the t value that matches the angle.
            t_index: The index of the t value to return.
        """
        node: OpBase = self.get_node(name)
        if not node:
            raise PathElelementNotFound(f'Unable to find path element named: "{name}"')

        # Potentially multiple t values.
        ts: tuple[float, ...] = node.azimuth_t(angle, t_end, t_range)
        if not ts or len(ts) < t_index + 1:
            params_str = f'az_angle={angle} t_index={t_index} t_end={t_end} t_range={t_range}'
            if ts:
                # Requesting the second root but it's not there.
                raise AzimuthNotPossibleOnSegment(
                    f'Requested t_index not available for "{name}" with {params_str}')
            raise AzimuthNotPossibleOnSegment(
                f'Azimuth not possible for segment "{name}" with {params_str}')
        
        t = ts[t_index]
        return node.position(t), node.direction_normalized(t)
    
    def azimuth_t(self, name, angle: float | l.Angle=0, t_end: bool=False, 
                t_range: Tuple[float, float]=(0.0, 1.0)) -> Tuple[float, ...]:
        '''Returns the list of t where the tangent is at the given angle changed
        from the beginning of the given t_range.
        Args:
            name: The name of the path element.
            angle: The angle (in degrees or l.Angle) which it is desired to find the t.
            t_end: If True then the angle is measured from the end of the segment.
            t_range: The range of t to search for the t value that matches the angle.
        '''
        
        node = self.get_node(name)
        if not node:
            raise PathElelementNotFound(f'Unable to find path element named: "{name}"')
        return node.azimuth_t(angle, t_end, t_range)
    
    def extents(self, include_constructions: bool=True):
        itr = iter(self.ops)
        extnts = extentsof(next(itr).extremes())
        for op in itr:
            ops_extremes = op.extremes()
            cated = np.concatenate((ops_extremes, extnts))
            extnts = extentsof(cated)
            
        if include_constructions and self.constructions:
            for c in self.constructions:
                c_extnts = c.extremes()
                cated = np.concatenate((c_extnts, extnts))
                extnts = extentsof(cated)

        return extnts
    
    def build(self, meta_data, map_builder_type=None):
        path_builder = []
        start_indexes = []
        map_builder = map_builder_type() if map_builder_type else NullMapBuilder()
        for op in self.ops:
            op.populate(path_builder, start_indexes, map_builder, meta_data)
        points = np.array(path_builder)
        if self.reverse:
            new_start_indexes = [len(points) - i for i in start_indexes[::-1]]
            start_indexes = [0, *new_start_indexes[:-1]]
            points = points[::-1]
            if map_builder.opmap is not None:
                map_builder.opmap.reverse()
        return (points, start_indexes, map_builder)
    
    def points(self, meta_data):
        points, _, _ = self.build(meta_data)
        return points

    def polygons_with_map_ops(self, meta_data, map_builder_type=None):
        points, start_indexes, map_ops = self.build(
            meta_data, map_builder_type=map_builder_type)
        if len(start_indexes) == 1:
            return (points, None, map_ops.opmap)
        
        start_ranges = []
        # Close paths.
        for i in range(len(start_indexes)):
            start_point = start_indexes[i]
            if i + 1 < len(start_indexes):
                end_point = start_indexes[i + 1] - 1
            else:
                end_point = len(points) - 1
            extra_point = ()
            if _vlen(points[start_point] - points[end_point]) > EPSILON:
                extra_point = (start_point,)
            start_ranges.append(tuple(range(start_point, end_point + 1)) + extra_point)
        return (points, tuple(start_ranges), map_ops.opmap)
    
    def polygon_with_maps(self, meta_data):
        return self.polygons_with_map_ops(
            meta_data, map_builder_type=MapBuilder)
    
    def polygons(self, meta_data, map_builder_type=None):
        points, ranges, _ = self.polygons_with_map_ops(meta_data, map_builder_type)
        if ranges:
            return points, ranges
        return (points,)
    
    def cleaned_polygons(self, meta_data, map_builder_type=None):
        """Preserve the indexed form of unmodified multi-paths for existing callers."""
        points, ranges, _ = self.polygons_with_map_ops(meta_data, map_builder_type)
        if ranges and not self._modifies_contours():
            return points, ranges
        return self._clean_rings(points, ranges, meta_data)

    def _modifies_contours(self):
        return self.path_modifier and (self.path_modifier.offset or self.path_modifier.trim_negx)

    def _contours(self, meta_data):
        """Return coordinate rings only, never a mixture of points and indices."""
        points, ranges, _ = self.polygons_with_map_ops(meta_data)
        return self._clean_rings(points, ranges, meta_data)

    def _clean_rings(self, points, ranges, meta_data):
        if ranges:
            # Ignore synthetic closure indices, retaining any explicit line endpoint.
            rings = [points[list(idx[:-1] if idx[-1] == idx[0] else idx)] for idx in ranges]
        else:
            rings = [points]
        if meta_data.segment_lines:
            # A path can omit the straight closing line. Sample it exactly as
            # a line operation, including when ranges repeat the first index.
            for i, ring in enumerate(rings):
                if len(ring) > 1 and _vlen(ring[-1] - ring[0]) >= EPSILON:
                    n = _line_segments(ring[-1], ring[0], meta_data)
                    if n > 1:
                        extra = np.linspace(ring[-1], ring[0], n + 1)[1:-1]
                        ring = np.concatenate((ring, extra))
                rings[i] = ring
        rings = tuple(clean_polygons(ring, not meta_data.segment_lines) for ring in rings)
        if not self._modifies_contours():
            return rings
        section = _section(rings)
        modifier = self.path_modifier
        if modifier.offset and not section.is_empty():
            segments = modifier.circular_segments
            if segments is None:
                segments = meta_data.fn
            # Fourth positional parameter is circular_segments in v3, quality in v4.
            section = section.offset(modifier.offset, modifier.join_type.join_type,
                                     modifier.mitre_limit, segments or 8)
        if modifier.trim_negx and not section.is_empty():
            section = self._trim_negx(section)
        return section.to_polygons()

    def _trim_negx(self, cs: m3d.CrossSection):
        min_x, min_y, max_x, max_y = cs.bounds()
        
        if min_x < 0:
            sq = m3d.CrossSection.square([-min_x + EPSILON, max_y - min_y + EPSILON])
            sqt = sq.translate([min_x - EPSILON, min_y - EPSILON / 2])
            result_cs = cs - sqt
            
            return result_cs
        
        return cs
    
    def svg_path_render(self, svg_model):
        for op in self.ops:
            op.render_as_svg(svg_model)
        
        with svg_model.construction() as csvg_model:
            for c in self.constructions:
                for op in c.ops:
                    op.render_as_svg(csvg_model)

    def transform_to_builder(self, 
                             m: l.GMatrix, 
                             builder: Union['PathBuilder', None]=None, 
                             suffix: Any=None, 
                             appender: Callable[[Any, Any], Any]=adder,
                             skip_first_move: bool=None,
                             offset: float=None,
                             include_constructions: bool=True,
                             metadata: core.ModelAttributes=None) -> 'PathBuilder':
        '''Returns a PathBuilder with the new transformed path.
        Args:
          m: A GMatrix to transform the points.
          builder: Optional builder to append path to.
          suffix: Names from this path are suffixed by this.
          appender: Function to perform appending. Default is adder.
          skip_first_move: Skips the first move operation.
        '''
        if builder is None:
            skip_first_move = False if skip_first_move is None else skip_first_move
            path_modifier = self.path_modifier
            if offset:
                path_modifier = (path_modifier or PathModifier()).add_offset(offset)
            if metadata and metadata.fn:
                path_modifier = (path_modifier or PathModifier()).segments(metadata.fn)
            builder = PathBuilder(path_modifier=path_modifier, reverse=self.reverse,
                                  multi=sum(op.is_move() for op in self.ops) > 1)

        # Perform skip on first op if it is a move.
        iterops = iter(self.ops)
        if skip_first_move:
            try:
                op = next(iterops)
                if not op.is_move():
                    builder.add_op_with_params(
                        op.transform(m), appender(op.name, suffix), trace=op.trace)
            except StopIteration:
                pass
        
        for op in iterops:
            builder.add_op_with_params(
                op.transform(m), 
                appender(op.name, suffix), 
                path_modifier=builder.get_path_modifier(),
                trace=op.trace)
            
            
        if include_constructions and self.constructions:
            for c in self.constructions:
                with builder.construction() as cb:
                    cb.add_transformed(c, m, cb, suffix=suffix, appender=appender)
                
        return builder
            
    def transform(
        self, m: l.GMatrix=l.IDENTITY, offset: float=None,
        metadata: core.ModelAttributes=None) -> 'Path':
        '''Returns a new Path but transformed by m with offset path modifier.'''
        return self.transform_to_builder(m=m, offset=offset, metadata=metadata).build()

    def transform_for_rotate_extrude(self, m: l.GMatrix, radius: float=0.0) -> 'Path':
        '''Transforms to an orientation to allow for rotate_extrude for a radius.'''
        xform = l.ROTZ_90 * m
        new_path = self.transform(xform)
        bbox = new_path.extents(include_constructions=False)
        offset_path = radius - bbox[0][0]
        return new_path.transform(l.tranX(offset_path))
    

def to_gvector(np_array):
    if len(np_array) == 2:
        return l.GVector([np_array[0], np_array[1], 0, 1])
    else:
        return l.GVector(np_array)
    
def to_3ddirection(np_array):
    if len(np_array) == 2:
        return np.array([np_array[0], np_array[1], 0, 0])
    else:
        return np.array([np_array[0], np_array[1], np_array[2], 0])
    
    
# Solution derived from https://planetcalc.com/8116/
def solve_circle_3_points(
    p1: POINT2, p2: POINT2, p3: POINT2) -> Tuple[np.ndarray, float]: 
    '''Returns the centre and radius of a circle that passes the 
    3 given points or tuple of (None, None) if the points are colinear.'''
    
    p = np.array([p1[0:2], p2[0:2], p3[0:2]])
    
    m = np.array([
        np.concatenate((p[0] * 2, [1])),
        np.concatenate((p[1] * 2, [1])),
        np.concatenate((p[2] * 2, [1]))
        ])

    try:
        mi = np.linalg.inv(m)
    except np.linalg.LinAlgError:
        return (None, None)
    
    v1 = -np.sum(p **2, axis=1)
    
    abc = np.matmul(mi, v1)
    centre = -abc[0:2]
    radius = np.sqrt(np.sum(centre **2) - abc[2])
    
    return (centre, radius)

def find_a_b_c_from_point_tangent(p, t):
    '''Given a point and direction of a line (t) compute the parameter (a, b, c) for the line:
    described by ax + by = c. Returns [a, b, c], p (as an numpy array) and t but also  normalized 
    (in both length and direction).
    '''
    p = np.array(p)
    t = np.array(t)
    tn = t / _vlen(t)
     
    a = tn[1]
    b = -tn[0]
    c = np.linalg.det([p, tn])
    
    d = np.array([a, b, c])
    if a < 0:
        d = -d
    elif a == 0 and b < 0:
        d = -d
        
    return d, p, t

def find_2d_line_intersection(l1, l2):
    '''Finds the point of intersection of l1 and l2. l1 and l2 are 3x1 quantities
    defined by [a, b, c] where ax + by = c defines the line.
    [a, b] should be normalized (vector length = 1).
    Returns the point of intersection, 0 if the lines are parallel or 1 if the lines are
    identical.
    Derived from the use of Cramer's rule.:
    https://math.libretexts.org/Bookshelves/Precalculus/Book%3A_Precalculus_(OpenStax)/\
    09%3A_Systems_of_Equations_and_Inequalities/9.08%3A_Solving_Systems_with_Cramer's_Rule
    '''
    m = np.array([l1[0:2], l2[0:2]])
    d = np.linalg.det(m)
    mT = np.transpose(m)
    
    if np.abs(d) < EPSILON:
        # if the c values are the same then the normals are the same line meaning that
        # the lines are colinear. If the c values are the same, then the lines are identical.
        if np.abs(l1[2] - l2[2]) < EPSILON:
            # lines are identical.
            return ('identical')
        else:
            return ('parallel')
    else:
        cn = np.array([l1[2], l2[2]])
        return np.array([np.linalg.det([cn, mT[1]]) / d, np.linalg.det([mT[0], cn]) / d])

def solve_circle_tangent_point(p1, t1, p2):
    '''Returns the (centre, radius) tuple of the circle whose tangent is p1, t1 second
    point is p2.'''
    # The centre must lie in the perpendicular to the tangent.
    l1, p1, tn1 = find_a_b_c_from_point_tangent(p1, [-t1[1], t1[0]])
    
    # The second line is defined by keeping the centre equidistant from p1 and p2
    # i.e.
    # len(p1-C) == len(p2-c)
    a = 2 * (p2[0] - p1[0])
    b = 2 * (p2[1] - p1[1])
    c = p2[0]**2 - p1[0]**2 + p2[1]**2 - p1[1]**2
    
    l2 = np.array([a, b, c])
    l2 = l2 / (np.sign(a if a != 0 else b) * _vlen(l2[0:2]))
    
    centre = find_2d_line_intersection(l1, l2)
    if isinstance(centre[0], str):
        return (None, None)
    
    radius = np.sqrt(np.sum((centre - p1) ** 2))
    return (centre, radius)

def solve_circle_tangent_radius(p, t, r, side=True):
    '''Finds the centre of the circle described by tangent, radius and side of line.
    Returns (centre, radius)'''
    p = np.array(p)
    t = np.array(t)
    tn = _normalize(t)
    r_side = r if side else -r
    centre = p + r_side * np.array([-tn[1], t[0]])
    return (centre, r)

def solve_circle_points_radius(p1, p2, r, left=True):
    '''Finds the centre of the circle described by a start and end points, radius and placement
    of centre.
    Returns (centre, radius)'''
    p1 = np.array(p1)
    p2 = np.array(p2)
    pd = p2 - p1
    leng = _vlen(pd) / 2
    pdn = pd / (2 * leng)
    if leng > r:
        return (None, None)
    if np.abs(leng - r) < EPSILON:
        centre = (p1 + p2) / 2
        return (centre, r)
    opp_side = np.sqrt(r**2 - leng **2)
    if left:
        dire = np.array([-pdn[1], pdn[0]]) #+90 degrees
    else:
        dire = np.array([pdn[1], -pdn[0]]) #-90 degrees
    centre = (p1 + p2) / 2 + dire * opp_side
    return (centre, r)

def _less_than(a, b):
    return (a - b) < EPSILON

def _greater_than(a, b):
    return (a - b) > EPSILON

@datatree()
class CircularArc:
    start_angle: float  # Angles in radians
    sweep_angle: float  # Angles in radians
    radius: float
    centre: np.array
    
    def derivative(self, t):
        '''Returns the derivative (direction of the curve at t).'''
        angle = t * self.sweep_angle + self.start_angle
        # Derivative direction depends on sense of angle.
        d = 1 if self.sweep_angle < 0 else -1
        return np.array([np.sin(angle), -np.cos(angle)]) * d
    
    def normal2d(self, t):
        '''Returns the normal to the curve at t.'''
        ddt = self.derivative(t)
        return np.array([-ddt[1], ddt[0]])
    
    def extremes(self):
        result = [self.evaluate(0.0), self.evaluate(1.0)]
        swa = self.sweep_angle
        angle_dir = 1. if swa >= 0 else -1.
        
        sa = self.start_angle
        ea = sa + self.sweep_angle
        sai = sa * 2 / np.pi
        eai = ea * 2 / np.pi
        
        end_test = _less_than if angle_dir > 0 else _greater_than
        ai = np.ceil(sai) if angle_dir > 0 else np.floor(sai)
        if np.abs(ai - sai) < EPSILON:
            ai += angle_dir
        r = self.radius
        count = 0
        while end_test(ai, eai) and count < 4:
            angle = ai * (np.pi / 2)
            result.append(
                r * np.array([np.cos(angle), np.sin(angle) ]) + self.centre)
            count += 1
            ai += angle_dir

        return result
    
    def extents(self) -> np.array:
        return extentsof(self.extremes())

    def evaluate(self, t: float, offset: float=0.0) -> np.array:
        radius = self.radius + offset
        if radius < 0: 
            # Negative radius is invalid. This segment shrank away and no longer provides
            # a point in the path.
            raise OffsetOutOfRange(
                f'Arc radius={self.radius} offset={offset} new radius={radius} is negative.')
        angle = t * self.sweep_angle + self.start_angle
        return np.array([np.cos(angle), np.sin(angle)]) * radius + self.centre
    
    def azimuth_t(self, angle: Union[float, l.Angle]=0, t_end: bool=False, 
                  t_range: Tuple[float, float]=(0.0, 1.0)) -> Tuple[float, ...]:
        
        radians = l.angle(angle).radians()
        swa = self.sweep_angle * (t_range[1] - t_range[0])

        t = t_range[1] + radians / swa if t_end else t_range[0] + radians / swa

        if t < t_range[0] or t > t_range[1]:
            return ()
        
        return (t,)

def optional_arrayeq(ary1, ary2):
    if ary1 is None:
        return ary2 is None
    return np.array_equal(ary1, ary2)


class PathBuilderPrimitives(ABC):
    '''The public interface for path builder primitives. This is used for building
    constructions as well as the path segments. PathBuilder uses this interface as 
    well as the _ConstructionBuilder.'''
    
    @abstractmethod
    def construction(self) -> '_Construction':
        '''Returns a new construction builder.'''
        pass

    @abstractmethod
    def last_op(self) -> OpBase:
        '''Returns the last operation.'''
        pass
    
    @abstractmethod
    def add_op(self, op: OpBase) -> 'PathBuilderPrimitives':
        '''Adds an operation to the path.'''
        pass
    
    @abstractmethod
    def is_multi_path(self) -> bool:
        '''Returns True if the builder allows multiple paths.'''
        pass
    
    @abstractmethod
    def get_path_modifier(self) -> PathModifier:
        '''Returns the path modifier.'''
        pass

    @abstractmethod
    def get_op(self, name) -> Union[OpBase, None]:
        '''Returns the op with the given.'''
        pass
    
    @abstractmethod
    def build(self) -> Path:
        '''Returns the Path corresponding to this.'''
        pass

    @datatree(frozen=True)
    class _LineTo(OpBase):
        '''Line segment from current position.'''
        point: np.array=None,
        prev_op: OpBase=dtfield(
            default=None,
            repr=False, 
            hash=False, 
            compare=False)
        name: str=None
        direction_override: np.array=None
        direction_norm: np.array=None
        meta_data: object=None
        path_modifier: 'PathModifier'=dtfield(default=MISSING_PATH_MODIFIER)
        
        def __post_init__(self):
            assert self.point is not None, 'point must be set.'
            assert self.path_modifier is not MISSING_PATH_MODIFIER, 'path_modifier must be set.'
            if self.prev_op is None:
                assert self.prev_op is not None, 'prev_op must be set.'
            if self.direction_override is None:
                d = self.point - self.prev_op.lastPosition()
                if _vlen2(d) > EPSILON:
                    object.__setattr__(
                        self, 'direction_override', self.point - self.prev_op.lastPosition())
            if self.direction_override is not None and self.direction_norm is None:
                object.__setattr__(
                    self, 'direction_norm', _normalize(self.direction_override))
            
        def lastPosition(self):
            return self.point
        
        def populate(self, path_builder, start_indexes, map_builder, meta_data):
            should_segment = meta_data.segment_lines or \
                (self.meta_data.segment_lines if self.meta_data else False)
            if not should_segment:
                path_builder.append(self.point)
                map_builder.append(self, self.point, 1, 1.0)
                return
            
            # Use this object's meta_data if it has it.
            meta_data = self.meta_data if self.meta_data else meta_data
            
            n = _line_segments(self.prev_op.lastPosition(), self.point, meta_data)
            for i in range(1, n + 1):
                t = i / n
                point = self.base_position(t)
                path_builder.append(point)
                map_builder.append(self, point, n, t)
            
        def direction(self, t):
            return self.direction_override
        
        def direction_normalized(self, t):
            return self.direction_norm
        
        def normal2d(self, t, dims=[0, 1]):
            last_point = self.prev_op.lastPosition()
            return _normal_of_2d(last_point, self.direction(1) + last_point, dims)
        
        def extremes(self) -> np.array:
            p0 = self.prev_op.lastPosition()
            p1 = self.point
            return np.array((p0, p1))
        
        def extents(self):
            return extentsof(self.extremes())
            
        def base_position(self, t):
            # An override defines the reported tangent, not the segment endpoints.
            return self.prev_op.lastPosition() * (1 - t) + self.point * t
        
        def transform(self, m):
            params = self._as_non_defaults_dict()
            params['point'] = (m * to_gvector(self.point)).A[0:len(self.point)]
            if self.direction_override is not None:
                params['direction_override'] = \
                    (m.A @ to_3ddirection(self.direction_override))[0:len(self.point)]
            params.pop('direction_norm', None)
            return (self.__class__, params)
        
        def render_as_svg(self, svg_model):
            svg_model.lineto(self.point, self.name, self.trace)
            
        def __eq__(self, other):
            if self.__class__ != other.__class__:
                return False
            return (
                (self.point == other.point).all()
                and self.name == other.name)
            
        def __hash__(self):
            return hash((tuple(self.point.flatten()), self.name))

    @datatree(frozen=True)
    class _MoveTo(OpBase):
        '''Move to position.'''
        point: np.array=dtfield(None, compare=False)
        dir: np.array=None
        prev_op: object=dtfield(
            default=None,
            repr=False, 
            hash=False, 
            compare=False)
        name: str=None
        path_modifier: 'PathModifier'=dtfield(default=MISSING_PATH_MODIFIER)
        
        def __post_init__(self):
            assert self.point is not None, 'point must be set.'
            assert self.path_modifier is not MISSING_PATH_MODIFIER, 'path_modifier must be set.'
            self.point.setflags(write=False)
            if self.dir is not None:
                self.dir.setflags(write=False)
            if isinstance(self.prev_op, PathBuilderPrimitives._MoveTo):
                raise ValueError('Move to cannot be preceded by a move to.')
            
        def lastPosition(self):
            return self.point
        
        def populate(self, path_builder, start_indexes, map_builder, meta_data):
            start_indexes.append(len(path_builder))
            path_builder.append(self.point)
            map_builder.append(self, self.point, 1, 0)
            
        def direction(self, t):
            return self.dir
            
        def direction_normalized(self, t):
            return _normalize(self.direction(t))
        
        def normal2d(self, t, dims=[0, 1]):
            return _normalize(self.dir)
        
        def extremes(self):
            p = self.point
            return np.array((p, p))
        
        def extents(self):
            return np.array([self.point, self.point])
        
        def base_position(self, t):
            return self.point  # Move is associated only with the move point. 

        def transform(self, m):
            params = self._as_non_defaults_dict()
            params['point'] = (m * to_gvector(self.point)).A[0:len(self.point)]
            if self.dir is not None:
                params['dir'] = m.A @ to_3ddirection(self.dir)
            return (self.__class__, params)
        
        def apply_modifier(self, path_modifier: 'PathModifier', next_op: 'OpBase') -> 'OpBase':
            '''Returns a new operation with the modifier applied.'''
            if self.dir is not None:
                return replace(self, path_modifier=path_modifier)
            dir = next_op.direction_normalized(0)
            return replace(self, dir=dir, path_modifier=path_modifier)
        
        def is_move(self):
            return True
        
        def render_as_svg(self, svg_model):
            svg_model.moveto(self.point, self.name, self.trace)

        def __eq__(self, other):
            if self.__class__ != other.__class__:
                return False
            return (
                (self.point == other.point).all()
                and optional_arrayeq(self.dir, other.dir)
                and self.name == other.name)
            
        def __hash__(self):
            return hash((
                tuple(self.point.flatten()), 
                None if self.dir is None else tuple(self.dir.flatten()), 
                self.name))

    @datatree(frozen=True, provide_override_field=False)
    class _SplineToBase(OpBase):
        '''Cubic Bezier Spline to.'''
        points: np.array=None
        prev_op: object=dtfield(
            default=None,
            repr=False, 
            hash=False, 
            compare=False)
        name: str=None
        meta_data: object=None
        path_modifier: 'PathModifier'=dtfield(default=MISSING_PATH_MODIFIER)
        
        SPLINE_CLASS=None # Derived class must set this.
        
        def __post_init__(self):
            assert self.points is not None, 'points must be set.'
            assert self.path_modifier is not MISSING_PATH_MODIFIER, 'path_modifier must be set.'
            self.points.setflags(write=False)
            to_cat = [[self.prev_op.lastPosition()],  self.points]
            spline_points = np.concatenate(to_cat)
            object.__setattr__(self, 'spline', self.SPLINE_CLASS(spline_points))
            
        def __eq__(self, other):
            if self.__class__ != other.__class__:
                return False
            return (
                (self.points == other.points).all()
                and self.name == other.name
                and self.meta_data == other.meta_data
                and self.path_modifier == other.path_modifier)
            
        def populate(self, path_builder, start_indexes, map_builder, meta_data):
            if self.meta_data and self.meta_data.fn:
                meta_data = self.meta_data
    
            count = meta_data.fn
            if not count:
                count = 10
    
            for i in range(1, count + 1):
                t = float(i) / float(count)
                point = self.spline.evaluate(t)
                path_builder.append(point)
                map_builder.append(self, point, count, t)
    
        def direction(self, t):
            return -self.spline.derivative(t)
        
        def direction_normalized(self, t):
            return _normalize(self.direction(t))
        
        def normal2d(self, t, dims=[0, 1]):
            return self.spline.normal2d(t, dims)
        
        def extremes(self):
            return self.spline.extremes()
        
        def extents(self):
            return self.spline.extents()
        
        def base_position(self, t):
            if t < 0:
                return self.direction(0) * t + self.prev_op.lastPosition()
            elif t > 1:
                return self.direction(1) * (t - 1) + self.lastPosition()
            return self.spline.evaluate(t)
        
        def transform(self, m: l.GMatrix):
            points = list((m * to_gvector(p)).A[0:len(p)] for p in self.points)
            points = np.array(LIST_23X2_FLOAT(points))
            params = self._as_non_defaults_dict()
            params['points'] = points
            return (self.__class__, params)

        def azimuth_t(self, angle: Union[float, l.Angle]=0, t_end: bool=False, 
                    t_range: Tuple[float, float]=(0.0, 1.0)) -> Tuple[float, ...]:
            
            return self.spline.azimuth_t(angle, t_end, t_range)

        def __hash__(self):
            return hash((tuple(self.points.flatten()), self.name, self.meta_data))
        
    @datatree(frozen=True, chain_post_init=True)
    class _SplineTo(_SplineToBase):
        
        SPLINE_CLASS = CubicSpline

        def __hash__(self):
            return super().__hash__()
        
        def __eq__(self, other):
            return super().__eq__(other)
        
        def lastPosition(self):
            return self.points[2]

        def render_as_svg(self, svg_model):
            svg_model.splineto(self.points, self.name, self.trace)
        
    @datatree(frozen=True, chain_post_init=True)
    class _QuadraticSplineTo(_SplineToBase):
        
        SPLINE_CLASS = QuadraticSpline

        def __hash__(self):
            return super().__hash__()
        
        def __eq__(self, other):
            return super().__eq__(other)
        
        def lastPosition(self):
            return self.points[1]

        def render_as_svg(self, svg_model):
            svg_model.qsplineto(self.points, self.name, self.trace)
            
                    
        def populate(self, path_builder, start_indexes, map_builder, meta_data):
            if self.meta_data and self.meta_data.fn:
                meta_data = self.meta_data
    
            count = meta_data.fn
            if not count:
                count = 10
    
            for i in range(1, count + 1):
                t = float(i) / float(count)
                point = self.spline.evaluate(t)
                path_builder.append(point)
                map_builder.append(self, point, count, t)


    @datatree(frozen=True)
    class _ArcTo(OpBase):
        '''Draw a circular arc.'''
        end_point: np.array=None
        centre: np.array=None
        path_direction: bool=None
        prev_op: object=dtfield(
            default=None,
            repr=False, 
            hash=False, 
            compare=False)
        name: str=None
        meta_data: object=None
        path_modifier: 'PathModifier'=dtfield(default=MISSING_PATH_MODIFIER)
        
        def __post_init__(self):
            assert self.end_point is not None, 'end_point must be set.'
            assert self.centre is not None, 'centre must be set.'
            assert self.path_direction is not None, 'path_direction must be set.'
            assert self.path_modifier is not MISSING_PATH_MODIFIER, 'path_modifier must be set.'
            self.centre.setflags(write=False)
            self.end_point.setflags(write=False)
            start_point = self.prev_op.lastPosition()
            r_start = start_point - self.centre
            radius_start = _vlen(r_start)
            r_end = self.end_point - self.centre
            radius_end = _vlen(r_end)
            assert np.abs(radius_start - radius_end) < EPSILON, (
                f'start and end point radius should be the same. {radius_start} != {radius_end}')
            s_normal = r_start / radius_start
            e_normal = r_end / radius_start
            cos_s = s_normal[0]
            sin_s = s_normal[1]
            start_angle = np.arctan2(sin_s, cos_s)
            
            cos_e = e_normal[0]
            sin_e = e_normal[1]
            end_angle = np.arctan2(sin_e, cos_e)
           
            end_delta = end_angle - start_angle
 
            if self.path_direction:
                # Should be clockwise.
                if end_delta < 0:
                    end_delta = 2 * np.pi + end_delta
            else:
                # Should be anti-clockwise
                if end_delta > 0:
                    end_delta = -2 * np.pi + end_delta
                    
            object.__setattr__(self, 'arcto', CircularArc(
                start_angle, end_delta, radius_start, self.centre))
            
        def get_centre(self) -> np.array:
            return self.centre

        def azimuth_t(self, angle: Union[float, l.Angle]=0, t_end: bool=False, 
                    t_range: Tuple[float, float]=(0.0, 1.0)) -> Tuple[float, ...]:
            
            return self.arcto.azimuth_t(angle, t_end, t_range)
            
        def lastPosition(self):
            return self.end_point
        
        def _sweep_away(self):
            '''Returns true if the arc sweeps away from the previous point.'''
            d = self.direction(0)
            radial = self.prev_op.lastPosition() - self.centre
            cross = d[0] * radial[1] - d[1] * radial[0]
            return cross > 0
            
        def populate(self, path_builder, start_indexes, map_builder, meta_data):
            if self.meta_data and self.meta_data.fn:
                meta_data = self.meta_data
    
            count = meta_data.fn
            if not count:
                count = 10
                
            for i in range(1, count + 1):
                t = float(i) / float(count)
                # The offset is only applied to anchors. Offset to the path
                # is applied by against the polygon.
                point = self.arcto.evaluate(t, offset=0)
                path_builder.append(point)
                map_builder.append(self, point, count, t)
    
        def direction(self, t):
            return self.arcto.derivative(t)
        
        def direction_normalized(self, t):
            return _normalize(self.direction(t))
        
        def normal2d(self, t, dims=[0, 1]):
            return self.arcto.normal2d(t)
        
        def extremes(self):
            return self.arcto.extremes()
        
        def extents(self):
            return self.arcto.extents()
        
        def base_position(self, t):
            if t < 0:
                return self.direction(0) * t + self.prev_op.lastPosition()
            elif t > 1:
                return self.direction(1) * (t - 1) + self.end_point
            return self.arcto.evaluate(t)
        
        def transform(self, m):
            end_point = (m * to_gvector(self.end_point)).A[0:len(self.end_point)]
            centre = (m * to_gvector(self.centre)).A[0:len(self.centre)]
            params = {
                'end_point': end_point,
                'centre': centre,
                'meta_data': self.meta_data,
                'path_direction': (not self.path_direction
                                   if np.linalg.det(m.A[:2, :2]) < 0 else self.path_direction)}
            return (self.__class__, params)

        def render_as_svg(self, svg_model):
            svg_model.arcto1(
                self.arcto.radius,
                self.arcto.sweep_angle,
                self.path_direction,
                self.end_point,
                self.centre,
                self.name,
                self.trace)
            
        def __eq__(self, other):
            if self.__class__ != other.__class__:
                return False
            return (
                (self.end_point == other.end_point).all()
                and (self.centre == other.centre).all()
                and self.path_direction == other.path_direction
                and self.name == other.name
                and self.meta_data == other.meta_data)
        
        def __hash__(self):
            return hash(
                (tuple(self.end_point),
                 tuple(self.centre), 
                 self.path_direction, 
                 self.name, 
                 self.meta_data))

    def _add_op_map(self, op):
        if op.name:
            if op.name in self.name_map:
                raise DuplicateNameException(f'Duplicate name ({op.name!r}) is already used.')
            self.name_map[op.name] = op
            
       
    def move(self, point, name=None, direction=None) -> 'PathBuilderPrimitives':
        if not self.is_multi_path() and self.last_op() is not None:
            raise MoveNotAllowedException('Move is not allowed in non multi-path builder.')
        if direction is not None:
            direction = np.array(LIST_2_FLOAT(direction))
        return self.add_op(self._MoveTo(point=np.array(LIST_2_FLOAT(point)),
                                        dir=direction,
                                        prev_op=self.last_op(), name=name,
                                        path_modifier=self.get_path_modifier()))
                        
    def line(self, 
                   point: Union[np.array, Tuple[float, float], List[float]],
                   name: Any=None, 
                   metadata: core.ModelAttributes=None, 
                   direction_override=None,
                   _trace_level: int=4
                   ) -> 'PathBuilderPrimitives':
        '''A line from the current point to the given point is added.
        Args:
            point: The absolute end point of this line.
            name: The name of this node. Naming a node will make it an anchor.
            metadata: Provides parameters for rendering that override the renderer metadata.
            direction_override: The reported direction of the line. If None, the direction is
                calculated from the previous point.
        '''
        assert self.last_op(), "Cannot line to without starting point"

        if direction_override is not None:
            direction_override = np.array(LIST_2_FLOAT(direction_override))
    
        return self.add_op(self._LineTo(point=np.array(LIST_2_FLOAT(point)), 
                            prev_op=self.last_op(),
                            name=name,
                            meta_data=metadata,
                            direction_override=direction_override,
                            path_modifier=self.get_path_modifier(),
                            trace=_traceback(_trace_level)))
    
    def line_wop(self, prev_op_func: Callable[[OpBase], Tuple[float, float]], 
                 name=None, metadata=None, direction_override=None) -> 'PathBuilderPrimitives':
        '''A line from the current point to the point returned by calling prev_op_func
        with the most recent op.
        Args:
            prev_op_func: A function that takes the last operation and returns a point.
            name: The name of this node. Naming a node will make it an anchor.
            metadata: Provides parameters for rendering that override the renderer metadata.
            direction_override: The reported direction of the line. If None, the direction is
                calculated from the previous point.
        '''
        
        point = prev_op_func(self.last_op())
        return self.line(point, name, metadata, direction_override, _trace_level=5)

        
    def stroke(self,
               length: float,
               angle: float | l.Angle | None=None,
               xform: l.GMatrix | None=None, 
               abs_angle: float | l.Angle | None=None,
               name: Any=None,
               metadata: core.ModelAttributes=None) -> 'PathBuilderPrimitives':
        '''A line from the current point to a length away given
        by following the tangent from the previous op transformed by rotating
        by angle or a GMatrix transform.
        Args:
            length: The length of the line.
            angle: The angle to rotate the tangent by.
            xfom: A GMatrix transform to apply to the tangent.
            abs_angle: The absolute angle to rotate the tangent by (overrides angle and xform)
            name: The name of this node. Naming a node will make it an anchor.
            metadata: Provides parameters for rendering that override the renderer metadata.
        '''
        assert length >= 0, f"Cannot stroke with a negative length of {length}"
        assert len(self.ops) > 0, "Cannot line to without starting point"
        angle = l.angle(angle)
        abs_angle = None if abs_angle is None else l.angle(angle=abs_angle) 
        d_vector = to_gvector(self.last_op().direction_normalized(1.0))
        if abs_angle is not None:
            d_vector = abs_angle.rotZ * d_vector
        else:
            if angle is not None:
                d_vector = angle.rotZ * d_vector
            if xform is not None:
                d_vector = xform * d_vector
                
            if length > 0:
                d_vector = d_vector * length
                point = d_vector + to_gvector(self.last_op().lastPosition())
                point = point.A[:2]
            else:
                d_vector = d_vector * 0.001
                point = self.last_op().lastPosition()

        return self.add_op(self._LineTo(point=point, 
                                        prev_op=self.last_op(),
                                        name=name,
                                        direction_override=d_vector.A[:2],
                                        meta_data=metadata,
                                        path_modifier=self.get_path_modifier()))
            
    def relative_line(self,
               relative_pos,
               name=None,
               metadata=None) -> 'PathBuilderPrimitives':
        '''A line from the current point to the relative X,Y position given.'''
        point = (np.array(LIST_2_FLOAT(relative_pos)) 
                 + self.last_op().lastPosition())
        return self.add_op(self._LineTo(point=point[:2], 
                                        prev_op=self.last_op(), name=name,
                                        meta_data=metadata,
                                        path_modifier=self.get_path_modifier()))
        
    def _rotate(self, direction: l.GVector, angle: l.Angle | None, 
                xform: l.GMatrix | None) -> l.GVector:
        
        if xform:
            d_vector = xform * direction
        elif angle is not None:
            d_vector = angle.rotZ * direction
        else:
            d_vector = direction
        return d_vector
    
    def _rotate_n(self, 
                  direction: l.GVector, 
                  angle: Tuple[l.Angle | float | None, ...],
                  xform: tuple[l.GMatrix, ...], 
                  size: int) -> List[l.GVector]:
        d = size if size else max(len(angle), len(xform))
        directions = []
        for i in range(d):
            v_angle = angle[i] if len(angle) > i else None
            v_xform = xform[i] if len(xform) > i else None
            directions.append(self._rotate(direction, v_angle, v_xform))
        return directions

    
    def rspline(self, length_or_rpoint: float, cv_len: tuple[float, ...]=(1, 1), 
                angle: Tuple[l.Angle | float | None, ...]=(0, 0, 0),
                xform: tuple[l.GMatrix, ...]=(None, None, None), 
                name: Any=None, 
                metadata: core.ModelAttributes=None, 
                rel_len: tuple[float, ...]=None) -> 'PathBuilderPrimitives':
        '''Like [spline] but the control points are relative to the last point and direction.
        In a similar vein to [stroke], it will determine the end point by following the previous
        direction rotated by the given angle. The control point 1 and 2 angle is provided by
        degrees or radians.
        Args:
            length_or_rpoint: The length of the new control point (direct line length 
                    from the last position to control point 3) or a relative position
                    to the final point (control point 3).
            cv_len: If provided will force the length of the control point (1 an 2)
                    to be the given length. (length parameter is for control point 3)
                    Default is (1, 1)
            name: The name of this node. Naming a node will make it an anchor.
            metadata: Provides parameters for rendering that override the renderer metadata.
            angle: A 3 tuple that contains a rotation angle for control points 1, 2 and 3
                    respectively from the previous direction.
            xform: like angle but in a GMatrix transform, if provided it overrides any
                    angle values provided.
            rel_len: Forces control points to have relatively the same length as the
                    distance from the end points. If cv_len is set it is used as a multiplier.
        '''
        
        if isinstance(length_or_rpoint, numbers.Number):
            length = length_or_rpoint
            assert length > 0, f"Cannot rspline with zero or negative length: {length}"
            rpoint = None
        else:
            length = None
            rpoint = l.GVector(LIST_3_FLOAT(length_or_rpoint))

        assert len(self.ops) > 0, "Cannot rspline to without starting point"

        angles = LIST_3_ANGLE_OR_NONE(angle)
        if xform is None:
            xform = (None, None, None)
        
        direction = to_gvector(self.last_op().direction_normalized(1.0))
        directions = self._rotate_n(direction, angles, xform, 3)
        
        last_pos = to_gvector(self.last_op().lastPosition())
        points = [None, None, None]
        if rpoint:
            points[2] = rpoint + last_pos
        else:
            if length > 0:
                d_vector = directions[2] * length
            else:
                d_vector = directions[2] * 0.001
            points[2] = d_vector + last_pos
            
        for i in range(2):
            assert cv_len[i], f"Cannot rspline with zero cv_len[{i}]: {cv_len[i]}"
            
            d_vector = directions[i] * cv_len[i]
            if i == 1:
                points[i] = points[2] - d_vector
            else:
                # Control point 1 goes in the opposite direction to the previous direction.
                points[i] = last_pos + d_vector
        
        points_2d = list(p.A[:2] for p in points)

        return self.spline(points_2d, name, metadata, rel_len)
    
    def qspline(self, points, name=None, metadata=None) -> 'PathBuilderPrimitives':
        '''A quadratic spline from the current point to the given points.
        Points consists of a control point (points[0]) and an end point (points[1]).
        '''
        assert len(self.ops) > 0, "Cannot line to without starting point"
        points = np.array(LIST_2X2_FLOAT(points))
        return self.add_op(
            self._QuadraticSplineTo(
                points=points, 
                prev_op=self.last_op(), 
                name=name, 
                meta_data=metadata,
                path_modifier=self.get_path_modifier()))
        
    
    def spline(self, points, name: Any=None, metadata: core.ModelAttributes=None, 
               cv_len: tuple[float | None, float | None]=(None, None), 
               angle: Tuple[l.Angle | float | None, ...]=(0, 0), 
               rel_len=None) -> 'PathBuilderPrimitives':
        '''Adds a cubic Bezier spline node to the path.
        Args:
            points: Either 3 point list (first control point is the last point) or a 
                    2 point list and cv_len with the first element set to the distance 
                    the control point follows along the previous operations last direction.
            cv_len: If provided will force the length of the control point (1 an 2)
                    to be the given length from the respective start and end points.
            name: The name of this node. Naming a node will make it an anchor.
            metadata: Provides parameters for rendering that override the renderer metadata.
            angle: A 2 tuple that contains a rotation angle for control points 1 and 2
                    respectively.
            rel_len: Forces control points to have relatively the same length as the
                    distance from the end points. If cv_len is set it is used as a multiplier.
        '''
        assert len(self.ops) > 0, "Cannot line to without starting point"
        angles = LIST_2_ANGLE_OR_NONE(angle)
        cv_len = LIST_2_FLOAT_OR_NONE(cv_len) if cv_len else (None, None)
        points = np.array(LIST_23X2_FLOAT(points))
        if len(points) == 2:
            if cv_len[0] is None:
                raise InvalidSplineParametersException(
                    'Only 2 control points provided so the direction of the previous operation'
                    ' will be used but a size (in cv_len. This needs a control vector size.')
            if self.last_op().direction_normalized(1.0) is None:
                raise InvalidSplineParametersException(
                    'Only 2 control points provided so the direction of the previous operation'
                    ' will be used but the previous operation (move) does not provide direction.')
            cv0 = self.last_op().lastPosition()
            cv1 = self.last_op().direction_normalized(1.0) * cv_len[0] + cv0
            cv2 = points[0]
            cv3 = points[1]
        else:
            cv0 = self.last_op().lastPosition()
            cv1 = points[0]
            cv2 = points[1]
            cv3 = points[2]
        if rel_len is not None:
            d = np.sqrt(np.sum((cv0 - cv3)**2))
            cv_len = tuple(rel_len * d if v is None else v * d * rel_len for v in cv_len)
        cv1 = self.squeeze_and_rot(cv0, cv1, cv_len[0], angles[0])
        cv2 = self.squeeze_and_rot(cv3, cv2, cv_len[1], angles[1])
        
        points = np.array(LIST_3X2_FLOAT([cv1, cv2, cv3]))
        return self.add_op(self._SplineTo(points=points,
                                          prev_op=self.last_op(), 
                                          name=name, 
                                          meta_data=metadata,
                                          path_modifier=self.get_path_modifier()))
        
    def arc_tangent_radius_sweep(self,
                                 radius: float,
                                 sweep_angle: float | l.Angle=0,
                                 sweep_direction: bool=None,
                                 side: bool=False, 
                                 angle: float | l.Angle=0, 
                                 direction: tuple[float, float]=None, 
                                 name=None,
                                 metadata=None) -> 'PathBuilderPrimitives':
        '''Defines a circular arc starting at the previous operator's end point
        with the given direction and sweeping the given sweep angle.'''
        start = self.last_op().lastPosition()
        if direction is None:
            direction = self.last_op().direction_normalized(1.0)
        else:
            direction = _normalize(direction)
        
        angle = l.angle(angle)
        t_dir = (angle.rotZ * to_gvector(direction))
        direction = t_dir.A[0:len(direction)]
        centre, _ = solve_circle_tangent_radius(start, direction, radius, side)

        n_start = (start - centre) / radius
        cos_s = n_start[0]
        sin_s = n_start[1]
        
        sweep_angle = l.angle(sweep_angle)
        
        if isinstance(sweep_angle, l.AngleSinCos):
            sin_sweep, cos_sweep = sweep_angle.sinr_cosr()
            assert sweep_direction is not None, 'If sweep_angle sinr_cosr is specified a ' \
                'sweep_direction must also be specified.'
            path_direction = sweep_direction
        else:
            sin_sweep, cos_sweep = sweep_angle.sinr_cosr()
            path_direction = sweep_angle.degrees() >= 0
        
        cos_e = cos_s * cos_sweep - sin_s * sin_sweep
        sin_e = sin_s * cos_sweep + sin_sweep * cos_s
        last = np.array([cos_e * radius + centre[0], sin_e * radius + centre[1]])
        
        
        return self.add_op(self._ArcTo(
            end_point=last, 
            centre=centre,
            path_direction=path_direction, 
            prev_op=self.last_op(), 
            name=name, 
            meta_data=metadata, 
            path_modifier=self.get_path_modifier()))

    def arc_centre_sweep(self,
                         centre: tuple[float, float], 
                         sweep_angle: float | l.Angle=0,
                         name=None,
                         metadata=None) -> 'PathBuilderPrimitives':
        '''Defines a circular arc starting at the previous operator's end point
        and sweeping the given angle about the given centre.'''
        start = self.last_op().lastPosition()
        
        centre = np.array(centre)
        t_start = start - centre
        radius = _vlen(t_start)
        n_start = t_start / radius
        cos_s = n_start[0]
        sin_s = n_start[1]
        
        sweep_angle = l.angle(sweep_angle)
            
        sin_sweep, cos_sweep = sweep_angle.sinr_cosr()
        
        cos_e = cos_s * cos_sweep - sin_s * sin_sweep
        sin_e = sin_s * cos_sweep + sin_sweep * cos_s
        last = np.array([cos_e * radius + centre[0], sin_e * radius + centre[1]])
        
        path_direction = sweep_angle.degrees() >= 0
        
        return self.add_op(self._ArcTo(end_point=last, 
                                       centre=centre, 
                                       path_direction=path_direction, 
                                       prev_op=self.last_op(), 
                                       name=name, 
                                       meta_data=metadata,
                                       path_modifier=self.get_path_modifier()))
        
        
    def arc_points_radius(self, 
            end: POINT2, 
            radius: float, 
            is_left:bool =True, 
            direction: Union[bool, None] = None, 
            name:NAME =None,
            metadata:core.ModelAttributes=None) -> 'PathBuilderPrimitives':
        '''Defines a circular arc starting at the previous operator's end point
        and ending at "end" with the given radius.'''
        last = np.array(end)
        start = self.last_op().lastPosition()
        centre, _ = solve_circle_points_radius(start, last, radius, is_left)
        if centre is None:
            raise UnableToFitCircleWithGivenParameters(
                f'Unable to fit circle, radius={radius}, start={start} last={last}.')
        if direction is None:
            direction = not is_left
        return self.add_op(self._ArcTo(end_point=last,
                                       centre=centre,
                                       path_direction=direction,
                                       prev_op=self.last_op(), 
                                       name=name,
                                       meta_data=metadata,
                                       path_modifier=self.get_path_modifier()))
    
    def arc_points(self, middle, last, name=None, direction=None, 
                   metadata=None) -> 'PathBuilderPrimitives':
        '''Defines a circular arc starting at the previous operator's end point
        and passing through middle and ending at last.'''
        last = np.array(last)
        start = self.last_op().lastPosition()
        centre, radius = solve_circle_3_points(start, middle, last)
        n_points = np.array([start - centre, middle - centre, last - centre]) / radius
        start_angle = np.arctan2(n_points[0][1], n_points[0][0])
        middle_angle = np.arctan2(n_points[1][1], n_points[1][0])
        end_angle = np.arctan2(n_points[2][1], n_points[2][0])
        
        middle_delta = middle_angle - start_angle
        end_delta = end_angle - start_angle
        
        # The direction should mean that the middle position traversed before last position.
        path_direction = True
        if direction is not None:
            path_direction = direction
        elif middle_delta < 0:
            if end_delta < 0:
                if middle_delta < end_delta:
                    path_direction = False
            else: 
                end_delta = -2 * np.pi + end_delta      
                if middle_delta > end_delta:
                    path_direction = False
        else:
            if end_delta > 0:
                if middle_delta > end_delta:
                    path_direction = False
            else: 
                end_delta = 2 * np.pi + end_delta     
                if middle_delta > end_delta:
                    path_direction = False
        
        return self.add_op(self._ArcTo(end_point=last, 
                                       centre=centre,
                                       path_direction=path_direction,
                                       prev_op=self.last_op(),
                                       name=name,
                                       meta_data=metadata,
                                       path_modifier=self.get_path_modifier()))
    
    def arc_tangent_point(self, 
                          last: tuple[float, float], 
                          angle: l.Angle | float =0, 
                          direction: tuple[float, float] | None=None, 
                          name: Any=None, 
                          metadata: core.ModelAttributes=None) -> 'PathBuilderPrimitives':
        '''Defines a circular arc starting at the previous operator's end point
        and ending at last. The tangent (vector given by the direction parameter or
        if not provided by the last segment's direction vector) may be optionally
        rotated by the given angle (degrees or radians).'''
        last = np.array(last)
        start = self.last_op().lastPosition()
        if direction is None:
            direction = self.last_op().direction_normalized(1.0)
        else:
            direction = _normalize(np.array(direction))
        angle = l.angle(angle)
        t_dir = angle.rotZ * to_gvector(direction)
        direction = t_dir.A[0:len(direction)]
        centre, radius = solve_circle_tangent_point(start, direction, last)
        if centre is None:
            # This degenerates to a line.
            return self.line(last, name=name)
        n_start = (start - centre) / radius
        cos_s = n_start[0]
        sin_s = n_start[1]
        c_dir = l.GVector([-sin_s, cos_s, 0])
        
        path_direction = (t_dir.dot3D(c_dir) > 0)
        
        return self.add_op(self._ArcTo(
            end_point=last, 
            centre=centre, 
            path_direction=path_direction, 
            prev_op=self.last_op(), name=name, meta_data=metadata,
            path_modifier=self.get_path_modifier()))
        
    def arc_line_to_arc_centre_radius(self, 
            radius: float, 
            end_centre: np.array,
            end_radius: float,
            end_side: bool=False, 
            angle: Union[float, l.Angle]=0, 
            direction: np.array=None, 
            side: bool=False, # True is left side
            name: Any=None, 
            metadata=None) -> 'PathBuilderPrimitives':
        '''Defines 2 segments, a circular arc starting at the previous operator's end point
        with the given radius and a line that is tangent to the aforementioned arc and
        the arc defined by the end_centre and end_radius. The second arc is not added by this
        method, only the first arc and the tangent line between the two arcs.
        
        Note that the 
        
        Args:
            radius: The radius of the first arc.
            end_centre: The centre of the second arc (not added by this method).
            end_radius: The radius of the second arc (not added by this method).
            end_side: If True the arc will be on the left side of end_centre.
            angle: The angle to rotate the previous end point direction by.
            direction: If given, overrides the previous end point direction.
            side: If True the arc will be on the left side of the previous end point.
            name: The name of this node. Naming a node will make it an anchor but the
                name of the arc (first segment) is made as a tuple of this name and 'arc',
                i.e. ('arc', name) and similarly for the line, ('line', name).
            metadata: Provides parameters for rendering that overrides the metadata 
                provided by the renderer.
        '''
        
        angle = l.angle(angle)
    
    def squeeze_and_rot(self, point: tuple[float, float], control: tuple[float, float], cv_len: float, angle: l.Angle | None):
        if cv_len is None and not angle:
            return control
        gpoint = l.GVector(LIST_3_FLOAT(point))
        gcontrol = l.GVector(LIST_3_FLOAT(control))
        g_rel = (gcontrol - gpoint)
        if cv_len is not None and g_rel.length() > EPSILON:
            g_rel = g_rel.N * cv_len

        if angle:
            g_rel = angle.rotZ * g_rel
    
        return (gpoint + g_rel).A[0:len(point)]
    
    def at(self, name: Any, t: float, apply_offset: bool=True) -> np.ndarray:
        '''Returns the point on the path at the given t value.'''
        op: OpBase = self.get_op(name)
        if not op:
            raise NameNotFoundException(f'Name {name!r} not found.')
        return op.position(t, apply_offset)
    
    def direction_at(self, name: Any, t: float) -> np.ndarray:
        '''Returns the direction on the path at the given t value.'''
        op: OpBase = self.get_op(name)
        if not op:
            raise NameNotFoundException(f'Name {name!r} not found.')
        return op.direction_normalized(t)

@datatree(frozen=True)
class PathAnchor:
    args: tuple[Any, ...]
    kwargs: dict[str, Any]
    
    def apply_to_path(self, path: 'Path') -> l.GMatrix:
        return path.at(*self.args, **self.kwargs)
    
    @classmethod
    def anchor(cls, *args, **kwargs) -> 'PathAnchor':
        return cls(args, kwargs)
    
@datatree(frozen=True)
class Construction:
    ops: List[OpBase]=None
    
    def extremes(self) -> np.ndarray:
        itr = iter(self.ops)
        extnts = extentsof(next(itr).extremes())
        for op in itr:
            ops_extremes = op.extremes()
            cated = np.concatenate((ops_extremes, extnts))
            extnts = extentsof(cated)
        return extnts


@datatree(frozen=True)
class _Construction(PathBuilderPrimitives):
    
    pathBuilder: 'PathBuilder'
    ops: List[OpBase]=dtfield(default_factory=list, init=False)
    
    def construction(self) -> '_Construction':
        raise NotImplementedError('Cannot nest constructions.')
    
    def is_multi_path(self) -> bool:
        '''Constructions allow multiple paths.'''
        return True

    def last_op(self) -> OpBase:
        '''Returns the last operation.'''
        return self.ops[-1] if self.ops else None
    
    def get_path_modifier(self) -> PathModifier:
        '''Returns the path modifier.'''
        return self.pathBuilder.get_path_modifier()
    
    def add_op(self, op: OpBase) -> 'PathBuilderPrimitives':
        '''Adds an operation to the path.'''
        self.pathBuilder._add_op_map(op)
        self.ops.append(op)
        return self
    
    def add_op_with_params(self, op_parts, op_name=None, path_modifier=None, trace=None):
        params_dict = op_parts[1]
        params_dict['prev_op'] = self.last_op()
        params_dict['path_modifier'] = path_modifier
        
        if op_name:
            params_dict['name'] = op_name
        if trace:
            params_dict['trace'] = trace
        return self.add_op((op_parts[0])(**params_dict))
    
    def __enter__(self) -> '_Construction':
        return self
    
    def __exit__(self, exc_type, exc_value, traceback):
        discard: bool = exc_value is not None
        self.pathBuilder._end_construction(self, discard=discard)

        return None # Do not suppress exceptions.
    
    def extremes(self) -> np.ndarray:
        itr = iter(self.ops)
        extnts = extentsof(next(itr).extremes())
        for op in itr:
            ops_extremes = op.extremes()
            cated = np.concatenate((ops_extremes, extnts))
            extnts = extentsof(cated)
        return extnts
    
    def add_transformed(self, 
                  construction: Construction,
                  m: l.GMatrix, 
                  builder: 'PathBuilderPrimitives', 
                  suffix: Any=None, 
                  appender: Callable[[Any, Any], Any]=adder):
        '''Transforms the Ops in the priced construction with the given matrix
        into the given builder.'''
        
        for op in construction.ops:
            self.add_op_with_params(
                op.transform(m), 
                appender(op.name, suffix) if appender else op.name, 
                path_modifier=builder.get_path_modifier(),
                trace=op.trace)
            
    def get_op(self, name) -> OpBase | None:
        return self.pathBuilder.get_op(name)
    
    def build(self) -> Path:
        raise CannotBuildConstructionException("Not allowed to call build() on constructions.")
    

@datatree(provide_override_field=False)
class PathBuilder(PathBuilderPrimitives):
    '''Builds a Path from a series of points, lines, splines and arcs.'''
    ops: List[OpBase]=dtfield(default_factory=list, init=False)
    constructions: List[Construction]=dtfield(
        default_factory=list, init=False,
        doc='Constructions. These are not included in the path but are rendered in SVG.')
    name_map: Dict[Any, OpBase]=dtfield(default_factory=dict, init=False)
    
    construction_stack: List[_Construction]=dtfield(default_factory=list, init=False)
    
    multi: bool=False
    path_modifier: PathModifier=None
    reverse: bool=False
    
    def is_multi_path(self) -> bool:
        '''Returns True if the builder allows multiple paths.'''
        return self.multi
    
    def get_path_modifier(self) -> PathModifier:
        '''Returns the path modifier.'''
        return self.path_modifier
        
    def construction(self) -> _Construction:
        '''Returns a construction context manager used inside 'with' statements.'''
        c = _Construction(self)
        self.construction_stack.append(c)
        return c

    def _end_construction(self, c: _Construction, discard: bool):
        assert c == self.construction_stack[-1], 'Construction stack mismatch.'
        self.construction_stack.pop()
        if discard:
            # Remove the names from the name map. (Exception was raised.)
            for op in c.ops:
                self.name_map.pop(op.name, None)
        else:
            self.constructions.append(Construction(tuple(c.ops)))
            
    def add_op(self, op) -> 'PathBuilder':
        self._add_op_map(op)
        self.ops.append(op)
        return self
    
    def get_op(self, name) -> OpBase | None:
        return self.name_map.get(name, None)
    
    def add_op_with_params(self, op_parts, op_name=None, path_modifier=None, trace=None):
        params_dict = op_parts[1]
        params_dict['prev_op'] = self.last_op()
        params_dict['path_modifier'] = path_modifier
        
        if op_name:
            params_dict['name'] = op_name
        if trace:
            params_dict['trace'] = trace
        return self.add_op((op_parts[0])(**params_dict))

    def last_op(self):
        return self.ops[-1] if self.ops else None
 
    def get_node(self, name):
        return self.name_map.get(name, None)
    
    def build(self):
        return Path(
            tuple(self.ops), 
            frozendict(self.name_map), 
            path_modifier=self.get_path_modifier(),
            constructions=tuple(self.constructions),
            reverse=self.reverse)
    

def _section(rings):
    """OpenSCAD paths alternate solid and void at each nesting level."""
    if hasattr(m3d.CrossSection, 'even_odd'):
        return m3d.CrossSection.even_odd(list(rings))
    return m3d.CrossSection(list(rings), m3d.FillRule.EvenOdd)


def _indexed(rings):
    if len(rings) == 1:
        return (rings[0],)
    paths = []
    offset = 0
    for ring in rings:
        paths.append(tuple(range(offset, offset + len(ring))))
        offset += len(ring)
    return np.concatenate(rings), tuple(paths)


def _polygon(model, rings):
    if not rings:
        return None
    if len(rings) > 1:
        # Supply consistently wound contours to both OpenSCAD and Manifold.
        rings = _section(rings).to_polygons()
    return model.Polygon(*_indexed(rings)) if rings else None


class PathFactory(ABC):
    """Supply local outlines and exact sweep derivatives for either extrusion."""

    @abstractmethod
    def samples(self, attrs: core.ModelAttributes, *, twist=0, scale=(1, 1),
                slices=1) -> Iterable[float]:
        """Yield the ordered render parameters from 0 to 1, including both ends."""

    @abstractmethod
    def layer(self, r: float) -> tuple[float, Path]:
        """Return (height in mm or angle in degrees, local outline) for any r in [0, 1]."""

    @abstractmethod
    def derivative(self, r: float, name: Any, t: float) -> tuple[float, float, float]:
        """Return (dx/dr, dy/dr, dposition/dr) at fixed segment name and t before transforms."""

    def boundaries(self, r: float) -> dict[Any, tuple[Any, float]]:
        """Map stable feature keys to (segment name, t) at sampled outline vertices."""
        return {}


def _factory_boundaries(path, ring, selectors):
    """Resolve declared features against the cleaned, consistently wound outline."""
    indices = {}
    for key, selector in selectors.items():
        op, t = _surface_segment(path, selector)
        point = op.position(t)
        matches = np.flatnonzero(np.linalg.norm(ring - point, axis=1) <= EPSILON)
        if len(matches) != 1:
            raise ValueError(f"Boundary {key!r} must identify one retained outline vertex")
        indices[key] = int(matches[0])
    return indices


def _factory_layer(factory, r):
    if not 0 <= r <= 1:
        raise ValueError("Factory parameter r must be between 0 and 1")
    position, path = factory.layer(r)
    if not isinstance(path, Path) or not np.isfinite(position):
        raise ValueError("Factory layer must return a finite position and a Path")
    return float(position), path


def _factory_samples(shape, attrs):
    if shape.fn:
        attrs = attrs.with_fn(shape.fn)
    options = {}
    if isinstance(shape, LinearExtrude):
        options = dict(twist=shape.twist, scale=shape.scale, slices=shape.slices)
    values = tuple(shape.path.samples(attrs, **options))
    if (len(values) < 2 or values[0] != 0 or values[-1] != 1
            or not np.isfinite(values).all() or np.any(np.diff(values) <= 0)):
        raise ValueError("Factory samples must increase from 0 to 1 including both endpoints")
    return values


def _factory_mesh(shape, renderer, rotational):
    attrs = renderer.get_current_attributes()
    path_attrs = shape.select_path_attrs(renderer) if rotational else shape.get_path_attributes(renderer)
    rings, positions, boundaries = [], [], []
    for r in _factory_samples(shape, attrs):
        position, path = _factory_layer(shape.path, r)
        contours = path._contours(path_attrs)
        if len(contours) != 1:
            raise ValueError("Factory layers require a single outline")
        rings.append(_profile_ring(contours[0], position))
        positions.append(position)
        boundaries.append(_factory_boundaries(path, rings[-1], shape.path.boundaries(r)))
        renderer.add_path(path)

    extent = shape.angle if rotational else shape.h
    loop = rotational and abs(abs(extent) - 360) <= EPSILON
    if loop:
        first, last = rings[0], rings.pop()
        positions.pop()
        shift = np.argmin(np.linalg.norm(last - first[0], axis=1))
        if len(first) != len(last) or not np.allclose(
                first, np.roll(last, -shift, axis=0), rtol=0, atol=EPSILON):
            raise ValueError("Full turn requires matching factory outlines at the seam")
        last_keys = {key: (idx - shift) % len(last) for key, idx in boundaries.pop().items()}
        if last_keys != boundaries[0]:
            raise ValueError("Full turn requires matching factory boundaries at the seam")
    if rotational:
        steps = np.diff([*positions, extent] if loop else positions)
        if np.any(np.abs(steps) >= 180):
            raise ValueError("Factory must sample rotation in steps smaller than 180 degrees")
    return _layer_mesh(shape, rings, positions, extent, rotational, loop, boundaries)


class _DefaultExtent(int):
    """Keep the numeric constructor defaults distinguishable from explicit values."""


def _sweep_extent(path, profile, value, rotational):
    if isinstance(path, PathFactory):
        if profile is not None:
            raise ValueError("A PathFactory cannot be combined with a profile")
        start, _ = _factory_layer(path, 0)
        extent, _ = _factory_layer(path, 1)
    elif profile is None:
        return int(value) if isinstance(value, _DefaultExtent) else value
    else:
        if not isinstance(profile, Path) or len(profile.ops) < 2 or profile._modifies_contours():
            raise ValueError("Expected an open profile without contour modifiers")
        start, extent = profile.ops[0].lastPosition()[1], profile.ops[-1].lastPosition()[1]
        if profile.reverse:
            start, extent = extent, start
    if abs(start) > EPSILON or not np.isfinite(extent) or abs(extent) <= EPSILON:
        raise ValueError("Sweep must start at zero and have nonzero extent")
    if rotational and abs(extent) > 360 + EPSILON:
        raise ValueError("Sweep cannot exceed one turn")
    if value is not None and not isinstance(value, _DefaultExtent):
        explicit = l.angle(value).degrees() if rotational else value
        if not np.isclose(explicit, extent, atol=EPSILON, rtol=0):
            raise ValueError("Sweep endpoint conflicts with explicit angle or height")
    return float(extent)


def _profile_samples(shape, attrs):
    if shape.profile_fn is not None and (
            not isinstance(shape.profile_fn, numbers.Integral) or shape.profile_fn < 1):
        raise ValueError("profile_fn must be a positive integer")
    fn = shape.profile_fn or shape.fn
    points, starts, _ = shape.profile.build(attrs.with_fn(fn) if fn else attrs)
    if len(starts) != 1 or len(points) < 2 or not np.isfinite(points).all():
        raise ValueError("Expected one finite open profile")
    points = points.astype(float)
    points[0, 1] = 0
    steps = np.diff(points, axis=0)
    lengths = np.linalg.norm(steps, axis=1)
    if np.any(lengths <= EPSILON):
        raise ValueError("Duplicate consecutive profile samples")
    directions = steps / lengths[:, None]
    if np.any(np.linalg.norm(directions[1:] + directions[:-1], axis=1) <= EPSILON):
        raise ValueError("Profile retraces a segment")
    return points


def _refine_profile(points, segments):
    """Preserve every sampled corner while bounding the longest step."""
    step = abs(points[-1, 1]) / segments
    yield points[0]
    for a, b in zip(points, points[1:]):
        count = max(1, int(np.ceil(abs(b[1] - a[1]) / step - 1e-10)))
        if count > 1:
            yield from np.linspace(a, b, count + 1)[1:-1]
        yield b


def _area2(ring):
    x, y = (ring - ring[0]).T
    return np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))


def _smooth_offsets(path, attrs):
    """Exact parallel curves for tangent lines and arcs, including zero-radius joins."""
    ops = path.ops[1:]
    if path._modifies_contours() or not any(isinstance(op, PathBuilder._ArcTo) for op in ops):
        return None
    if not all(
            isinstance(op, (PathBuilder._LineTo, PathBuilder._ArcTo)) for op in ops):
        return None
    if _vlen(ops[-1].lastPosition() - path.ops[0].lastPosition()) > EPSILON:
        closing = PathBuilder._LineTo(point=path.ops[0].lastPosition(), prev_op=ops[-1],
                                      path_modifier=path.path_modifier)
        path = replace(path, ops=path.ops + (closing,))
        ops = path.ops[1:]
    if any(op.direction_normalized(1) is None for op in ops):
        return None
    if any(_vlen(a.direction_normalized(1) - b.direction_normalized(0)) > EPSILON
           for a, b in zip(ops, ops[1:] + ops[:1])):
        return None
    points, _, mapping = replace(path, reverse=False).polygon_with_maps(attrs)
    points = points[1:]  # The closing sample replaces the move.
    sign = np.sign(_area2(points))
    tangents = np.array([m.op.direction_normalized(m.t) for m in mapping[1:]])
    normals = sign * tangents[:, ::-1] * [1, -1]
    arcs = [op.arcto for op in ops if isinstance(op, PathBuilder._ArcTo)]

    def offset(distance):
        for arc in arcs:
            if arc.radius + sign * np.sign(arc.sweep_angle) * distance < -EPSILON:
                raise ValueError("Profile offset would invert an arc")
        ring = points + distance * normals
        keep = np.linalg.norm(ring - np.roll(ring, 1, axis=0), axis=1) > EPSILON
        return ring[keep]

    return offset


def _profile_ring(ring, position):
    """Validate a single simple outline and normalize winding for the tessellator."""
    if (len(ring) < 3 or not np.isfinite(ring).all()
            or np.any(np.linalg.norm(ring - np.roll(ring, 1, axis=0), axis=1) <= EPSILON)):
        raise ValueError(f"Degenerate profile outline at {position}")
    area = _area2(ring)
    section = _section([ring])
    if (abs(area) <= EPSILON**2 or section.num_contour() != 1
            or not np.isclose(abs(area), 2 * section.area(), rtol=1e-5, atol=EPSILON**2)):
        raise ValueError(f"Degenerate or self-intersecting profile outline at {position}")
    return ring if area > 0 else ring[::-1]


def _matching_strip(a, start_a, b, start_b):
    """Preserve corresponding corners when one ring is a scaled copy of the other."""
    if len(a) != len(b):
        return None
    # Polygon offsetting can cycle the first vertex. Remove translation and
    # uniform scale before matching, since nearest neighbours can cross corners.
    a = a - a.mean(axis=0)
    b = b - b.mean(axis=0)
    a /= np.linalg.norm(a)
    b /= np.linalg.norm(b)
    shift = np.argmin(np.linalg.norm(b - a[0], axis=1))
    if not np.allclose(a, np.roll(b, -shift, axis=0), rtol=0, atol=1e-8):
        return None
    i = np.arange(len(a))
    j = (i + shift) % len(b) + start_b
    i += start_a
    ni, nj = np.roll(i, -1), np.roll(j, -1)
    return np.vstack((np.column_stack((i, ni, j)), np.column_stack((ni, nj, j))))


def _profile_faces(rings, loop, reverse, boundaries=None):
    starts = np.cumsum([0] + [len(ring) for ring in rings[:-1]]).tolist()
    faces = []
    for i in range(len(rings) if loop else len(rings) - 1):
        j = (i + 1) % len(rings)
        args = rings[i], starts[i], rings[j], starts[j]
        pairs = []
        if boundaries is not None:
            a, b = boundaries[i], boundaries[j]
            pairs = [(a[key], b[key]) for key in a if key in b]
        strip = None if pairs else _matching_strip(*args)
        if strip is None:
            try:
                strip = _path_mesh.tesselate_between_paths(*args, boundaries=pairs)
            except AssertionError as error:
                raise ValueError("Cannot connect adjacent profile outlines") from error
        if len(strip) != len(rings[i]) + len(rings[j]):
            raise ValueError("Incompatible profile outlines")
        faces.extend(strip)
    if not loop:
        faces.extend(m3d.triangulate([rings[0].copy()])[:, ::-1])
        faces.extend(m3d.triangulate([rings[-1].copy()]) + starts[-1])
    faces = np.asarray(faces, dtype=int)
    return faces[:, ::-1] if reverse else faces


def _profile_mesh(shape, renderer, rotational):
    """Connect rings in outline coordinates, then place them in the sweep."""
    attrs = renderer.get_current_attributes()
    samples = _profile_samples(shape, attrs)
    extent = samples[-1, 1]
    loop = rotational and abs(abs(extent) - 360) <= EPSILON
    if rotational:
        path_attrs = shape.select_path_attrs(renderer)
        segments = max(4, int(np.ceil(abs(extent) * (shape.fn or attrs.fn or 16) / 360)))
        if loop and abs(samples[0, 0] - samples[-1, 0]) > EPSILON:
            raise ValueError("Full turn requires matching profile offsets at the seam")
    else:
        path_attrs = shape.get_path_attributes(renderer)
        segments = shape.slices if shape.twist else 1
        if segments < 1:
            raise ValueError("Profile requires positive slices")

    path = shape.path
    original, ranges, _ = path.polygons_with_map_ops(path_attrs)
    if ranges is not None or len(original) < 3:
        raise ValueError("Profile requires a single outline")
    base = path._clean_rings(original.copy(), None, path_attrs)
    if len(base) != 1:
        raise ValueError("Profile requires a single outline")
    _profile_ring(base[0], 0)
    smooth = _smooth_offsets(path, path_attrs)
    modifier = path.path_modifier or PathModifier()
    layers = list(_refine_profile(samples, segments))
    if loop:
        layers.pop()
    rings = []
    for distance, position in layers:
        if smooth:
            ring = smooth(distance)
        else:
            layer = replace(path, path_modifier=modifier.add_offset(distance))
            contours = layer._clean_rings(original.copy(), None, path_attrs)
            if len(contours) != 1:
                raise ValueError(f"Expected one outline after offset at {position}")
            ring = contours[0]
        rings.append(_profile_ring(ring, position))
    return _layer_mesh(shape, rings, [p for _, p in layers], extent, rotational, loop)


def _layer_mesh(shape, rings, positions, extent, rotational, loop, boundaries=None):
    """Stitch in the local plane, then transform each ring by its physical position."""
    if rotational:
        side = np.sign(rings[0][0, 0])
        if any(np.min(side * ring[:, 0]) <= EPSILON for ring in rings):
            raise ValueError("Sweep layers must stay strictly on one side of the axis")
    else:
        scales = 1 + np.asarray(positions)[:, None] / extent * (np.asarray(shape.scale) - 1)
        if not np.isfinite(scales).all() or np.min(scales) <= 0:
            raise ValueError("Sweep requires positive scale")
    reverse = extent * side > 0 if rotational else extent < 0
    faces = _profile_faces(rings, loop, reverse, boundaries)
    points = []
    for ring, position in zip(rings, positions):
        if rotational:
            a = np.deg2rad(position)
            x, y = ring.T
            points.append(np.column_stack((x * np.cos(a), x * np.sin(a), y)))
        else:
            r = position / extent
            a = np.deg2rad(-shape.twist * r)
            c, s = np.cos(a), np.sin(a)
            xy = (ring @ np.array([[c, s], [-s, c]])) * (1 + r * (np.asarray(shape.scale) - 1))
            points.append(np.column_stack((xy, np.full(len(xy), position))))
    points = np.vstack(points)
    a, b, c = points[faces].transpose(1, 0, 2)
    if np.any(np.linalg.norm(np.cross(b - a, c - a), axis=1) <= EPSILON**2):
        raise ValueError("Degenerate triangle in profiled extrusion")
    return points, faces


def _profile_at(samples, position):
    """Intersect the ordered polyline with a height or angle, including ledges."""
    hits = []
    for a, b in zip(samples, samples[1:]):
        if not min(a[1], b[1]) - EPSILON <= position <= max(a[1], b[1]) + EPSILON:
            continue
        if abs(b[1] - a[1]) <= EPSILON:
            raise ValueError("Ambiguous profile ledge. Specify profile=(segment, t)")
        slope = (b[0] - a[0]) / (b[1] - a[1])
        hits.append((a[0] + (position - a[1]) * slope, slope))
    if not hits:
        raise ValueError("Anchor outside the profile extent")
    if any(abs(offset - hits[0][0]) > EPSILON for offset, _ in hits):
        raise ValueError("Ambiguous profile position. Specify profile=(segment, t)")
    return hits[0]


def _surface_segment(path, selector):
    if not isinstance(selector, tuple) or len(selector) != 2:
        raise ValueError("Expected profile=(segment, t)")
    name, t = selector
    op = path.get_node(name)
    if op is None or isinstance(op, PathBuilder._MoveTo):
        raise ValueError(f"Expected a named drawing segment, got {name!r}")
    if not 0 <= t <= 1:
        raise ValueError("Surface segment parameter must be between 0 and 1")
    return op, t


def _inset_line_direction(path, op, t, winding, normal):
    """Follow the endpoints of an inset polygon edge as adjacent lines intersect."""
    if not all(isinstance(edge, PathBuilder._LineTo) for edge in path.ops[1:]):
        return normal
    vertices = np.array([edge.lastPosition() for edge in path.ops])
    if _vlen(vertices[0] - vertices[-1]) < EPSILON:
        vertices = vertices[:-1]
    i = next(k for k, edge in enumerate(path.ops[1:]) if edge is op)
    directions = np.roll(vertices, -1, axis=0) - vertices
    directions /= np.linalg.norm(directions, axis=1)[:, None]
    normals = winding * directions[:, ::-1] * [1, -1]
    # Concave corners grow a round join instead of trimming the straight edge.
    def endpoint(j, k):
        n, m = normals[j], normals[k]
        if winding * (n[0] * m[1] - n[1] * m[0]) <= 0:
            return normal
        return (n + m) / (1 + n @ m)

    return (1 - t) * endpoint(i - 1, i) + t * endpoint(i, (i + 1) % len(vertices))


def _surface_axes(origin, du, dv, orientation):
    """Keep X along the outline, choose outward Z, then complete a right-handed frame."""
    normal = np.cross(du, dv)
    if not orientation or not np.isfinite(normal).all() or _vlen(normal) < EPSILON:
        raise ValueError("Degenerate surface tangents")
    x = _normalize(du)
    z = np.sign(orientation) * _normalize(normal)
    frame = np.eye(4)
    frame[:3, :3] = np.column_stack((x, np.cross(z, x), z))
    frame[:3, 3] = origin
    return l.GMatrix(frame)


class ExtrudedShape(core.Shape):

    def _has_layers(self):
        return isinstance(self.path, PathFactory) or self.profile is not None

    def _layer_geometry(self, renderer, rotational):
        build = _factory_mesh if isinstance(self.path, PathFactory) else _profile_mesh
        return build(self, renderer, rotational)

    def _backend_path_extrusion(self, renderer, rotational):
        from ._path_extrusion import UnsupportedSweep, path_extrusion

        try:
            return path_extrusion(self, renderer, rotational=rotational)
        except UnsupportedSweep:
            return None

    def _anchor_path(self, r=None):
        if isinstance(self.path, PathFactory):
            return _factory_layer(self.path, 0 if r is None else r)[1]
        if r is not None:
            raise ValueError("r requires a PathFactory")
        return self.path

    def _factory_r(self, r, position):
        """Invert a unique physical position within the factory's sampled spans."""
        if r is not None:
            if position:
                raise ValueError("Use r alone to select the factory layer")
            return r
        values = _factory_samples(self, core.EMPTY_ATTRS)
        heights = [_factory_layer(self.path, u)[0] for u in values]
        matches = []
        for i, (a, b) in enumerate(zip(heights, heights[1:])):
            if not min(a, b) <= position <= max(a, b):
                continue
            lo, hi = values[i:i + 2]
            if a == b:
                raise ValueError("Ambiguous factory position. Select a layer with r")
            if position == a:
                matches.append(lo)
            elif position == b:
                matches.append(hi)
            else:
                for _ in range(48):
                    mid = (lo + hi) / 2
                    if (_factory_layer(self.path, mid)[0] < position) == (a < b):
                        lo = mid
                    else:
                        hi = mid
                matches.append((lo + hi) / 2)
        if not matches:
            raise ValueError("Position outside factory sweep")
        if len(set(matches)) != 1:
            raise ValueError("Ambiguous factory position. Select a layer with r")
        return matches[0]

    def _planar_anchor(self, op, t, apply_offset):
        from ._path_extrusion import anchor_frame

        frame = anchor_frame(self.path, op, t, distance=op.get_offset() if apply_offset else 0.)
        if frame is not None:
            return frame[0], frame[1]
        return op.position(t, apply_offset=apply_offset), op.direction_normalized(np.clip(t, 0, 1))

    def _anchor_azimuth(self, r, name, angle, t_end, t_range):
        from ._path_extrusion import anchor_azimuth

        path = self._anchor_path(r)
        roots = anchor_azimuth(path, name, angle, t_end, t_range)
        return path.azimuth_t(name, angle, t_end, t_range) if roots is None else roots

    def _factory_parameters(self, name, t, r, position, profile, apply_offset):
        if profile is not None or not apply_offset:
            raise ValueError("Factory anchors use the supplied layer geometry and r")
        r = self._factory_r(r, position)
        position, path = _factory_layer(self.path, r)
        if isinstance(name, OpBase):
            name = name.name
        from ._path_extrusion import anchor_frame

        op, t = _surface_segment(path, (name, t))
        frame = anchor_frame(path, op, t, distance=op.get_offset(), on_boundary=True)
        if frame is None:
            point, tangent = path.at_node_t(name, t)
            attrs = core.EMPTY_ATTRS.with_fn(self.path_fn or self.fn or 10)
            winding = np.sign(_area2(replace(path, reverse=False).points(attrs)))
        else:
            point, tangent, _, winding = frame
        derivative = np.asarray(self.path.derivative(r, name, t), dtype=float)
        if derivative.shape != (3,) or not np.isfinite(derivative).all():
            raise ValueError("Factory derivative must supply finite dx/dr, dy/dr and dposition/dr")
        return point, tangent, derivative[:2], position, derivative[2], winding

    def _offset_point(self, op, t, offset):
        from ._path_extrusion import anchor_frame

        frame = anchor_frame(self.path, op, t, distance=op.get_offset() + offset,
                             on_boundary=True, trim_line=True)
        if frame is not None:
            return frame

        # Operation tangents follow construction order, even for Path.reverse.
        attrs = core.EMPTY_ATTRS.with_fn(self.path_fn or self.fn or 10)
        winding = np.sign(_area2(replace(self.path, reverse=False).points(attrs)))
        tangent = op.direction_normalized(np.clip(t, 0, 1))
        normal = winding * np.array([tangent[1], -tangent[0]])
        distance = op.get_offset() + offset
        if distance < 0 and isinstance(op, PathBuilder._LineTo):
            normal = _inset_line_direction(self.path, op, t, winding, normal)
        if isinstance(op, PathBuilder._ArcTo):
            if op.arcto.radius + winding * np.sign(op.arcto.sweep_angle) * distance <= EPSILON:
                raise ValueError("Surface anchor on a collapsed arc")
        return op.base_position(t) + normal * distance, tangent, normal, winding

    def _profile_position(self, op, t, position):
        from ._path_extrusion import open_profile_at_position

        section = open_profile_at_position(self, position)
        if section is None:
            offset, slope = _profile_at(_profile_samples(self, core.EMPTY_ATTRS), position)
            do, dp = slope, 1.
        else:
            offset, (do, dp) = section
        point, _, normal, _ = self._offset_point(op, t, offset)
        return point, normal * do, dp

    def _surface_parameters(self, op, t, profile):
        if self.profile is None:
            raise ValueError("The extrusion has no profile")
        if isinstance(op, PathBuilder._MoveTo) or not 0 <= t <= 1:
            raise ValueError("Expected an outline segment with parameter between 0 and 1")
        from ._path_extrusion import open_profile_frame

        segment, u = _surface_segment(self.profile, profile)
        frame = open_profile_frame(self, segment, u)
        if frame is None:
            offset, position = segment.base_position(u)
            direction = segment.direction_normalized(u)
        else:
            (offset, position), direction = frame
        if self.profile.reverse:
            direction = -direction
        do, dp = direction
        point, tangent, normal, winding = self._offset_point(op, t, offset)
        return point, tangent, normal * do, position, dp, winding

    def has_anchor(self, name):
        return name in self.anchorscad.anchors or name in self._anchor_path().name_map
    
    def anchor_names(self):
        return tuple(self.anchorscad.anchors.keys()) + tuple(self._anchor_path().name_map.keys())
    
    def at(self, anchor_name, *args, **kwds):
        spec = self.anchorscad.get(anchor_name)
        if spec:
            func = spec[0]
            try:
                return func(self, *args, **kwds)
            except TypeError as ex:
                raise IncorrectAnchorArgsException(
                    f'{ex}\nAttempted to call {anchor_name} on {self.__class__.__name__}'
                    f' with args={args!r} kwds={kwds!r}') from ex
        else:
            return self.node(anchor_name, *args, forward=False, **kwds)
            
    def to_3d_from_2d(self, vec_2d, h=0):
        return l.IDENTITY * l.GVector([vec_2d[0], vec_2d[1], h])
    
    @core.anchor('Anchor to the path for a given operation.')
    def node(self, path_node_name, *args, op='edge', forward=True, **kwds):
        if op == 'edge':
            return self.edge(path_node_name, *args, **kwds)
        
        op = self.path.name_map.get(path_node_name)
        if core.Shape.has_anchor(self, op) and forward:
            return self.at(op, path_node_name, *args, forward=False, **kwds)
        raise UnknownOperationException(
            f'Undefined anchor operation {op!r} for node {path_node_name!r}.')
        
    def eval_z_vector(self, h):
        return l.GVector([0, 0, h])

@datatree
class PolyhedronBuilderContext:
    points: tuple
    path: tuple=None
    
    def __post_init__(self):
        path = tuple(range(len(self.points))) if self.path is None else tuple(self.path)
        if len(path) > 1 and np.array_equal(self.points[path[0]], self.points[path[-1]]):
            path = path[:-1]
        unique_indexes = sorted(set(path))
        if len(unique_indexes) < 3:
            raise TooFewPointsInPath()
        self.vec_points = tuple(to_gvector(self.points[i]) for i in unique_indexes)
        reverse_map = {p: i for i, p in enumerate(unique_indexes)}
        self.vec_path = tuple(reverse_map[p] for p in path)


def quad(prev_offs, curr_offs, pi, pj, direction):
    i, j = (pi, pj) if direction else (pj, pi)
    return (
        prev_offs + j,
        curr_offs + j,  
        curr_offs + i,
        prev_offs + i,
        )
    
    
@datatree
class PolyhedronBuilder:
    ctxt: PolyhedronBuilderContext
    points: List[Tuple[float]] = dtfield(default_factory=list, init=False)
    faces: List[Tuple[int, ...]] = dtfield(default_factory=list, init=False)
        
    def add_transformed(self, tansform):
        new_points = list(tansform * p for p in self.ctxt.vec_points)
        offset = len(self.points)
        self.points.extend(new_points)
        return offset
        
    def add_end_face(self, offset, reverse):
        face = tuple(offset + p for 
                     p in (reversed(self.ctxt.vec_path) 
                           if reverse 
                           else self.ctxt.vec_path))
        self.faces.append(face)
        
    def add_sequence(self, transforms, direction):
        t0 = transforms[0]
        offset0 = self.add_transformed(t0)
        prev_offs = offset0
        for t in transforms[1:]:
            next_offset = self.add_transformed(t)
            self.join_layers(prev_offs, next_offset, direction)
            prev_offs = next_offset
        return offset0, next_offset

    def join_layers(self, prev_offs, next_offset, direction):
        path = self.ctxt.vec_path
        path_end = len(path) - 1
        for i in range(path_end):
            self.faces.append(
                quad(prev_offs, next_offset, path[i], path[i + 1], direction))
        # Add the last quad only if it's not empty.
        if path[path_end] != path[0]:
            self.faces.append(
                quad(prev_offs, next_offset, path[path_end], path[0], direction))
        
    def make_two_ended(self, transforms, direction=True):
        first_offs, last_offs = self.add_sequence(transforms, direction)
        # A zero terminal scale maps the cap to a point or line. A rotation
        # sweep has two nonzero basis columns even when one lies along Z.
        basis = transforms[-1].A[:3, :2]
        if np.linalg.matrix_rank(basis) < 2:
            self._close_collapsed_layer(last_offs)
        else:
            self.add_end_face(last_offs, not direction)
        self.add_end_face(first_offs, direction)

    def _close_collapsed_layer(self, offset):
        """Weld the apex or ridge and share each ridge edge between both sides."""
        tip = self.points[offset:]
        xyz = np.array([p.A3 for p in tip])
        axis = np.ptp(xyz, axis=0).argmax()
        _, first, inverse = np.unique(xyz[:, axis], return_index=True, return_inverse=True)
        self.points[offset:] = [tip[i] for i in first]

        # Each final side quad runs from the previous layer along the top
        # edge and back. Split at every intervening vertex to avoid T-junctions
        # when the two sides of a ridge have different subdivisions.
        sides = len(self.ctxt.vec_path)
        triangles = []
        for a, b, c, d in self.faces[-sides:]:
            left = offset + int(inverse[b - offset])
            right = offset + int(inverse[c - offset])
            step = 1 if left < right else -1
            for j in range(left, right, step):
                triangles.append((a, j, j + step))
            triangles.append((a, right, d))
        self.faces[-sides:] = triangles

    def make_loop(self, transforms, direction):
        first_offs, last_offs = self.add_sequence(transforms, direction)
        self.join_layers(last_offs, first_offs, direction)
        
    def get_points_3d(self):
        return tuple(p.A3 for p in self.points)
    
    @classmethod
    def create_builders_from_paths(cls, points_paths):
        points = points_paths[0]
        paths = None if len(points_paths) == 1 else points_paths[1]
        
        builders = []
        # paths can be a single path or be a collection of paths.
        if paths is None or len(paths) == 0:
            builders.append(cls(
                PolyhedronBuilderContext(
                    points,
                    tuple(i for i in range(len(points))))))
        else:
            if isinstance(paths[0], Iterable):
                for path in paths:
                    builders.append(cls(
                        PolyhedronBuilderContext(points, path)))
            else:
                builders.append(cls(
                    PolyhedronBuilderContext(points, path)))

        return builders


class _ExtrusionPolyhedron(posc.Polyhedron):
    """Keep outward mesh normals internally and use OpenSCAD winding for SCAD."""
    def collect_args(self, code_dumper):
        if not code_dumper.DUMPS_OPENSCAD:
            return super().collect_args(code_dumper)
        scad = copy(self)
        scad.faces = [face[::-1] for face in self.faces]
        return posc.Polyhedron.collect_args(scad, code_dumper)


def _polyhedron(model, points, faces):
    factory = _ExtrusionPolyhedron if model is posc else model.Polyhedron
    return factory(points=points, faces=faces)


def _swept_model(model, rings, transforms, direction, loop=False):
    """Build each connected component with its own voids before combining them."""
    def sweep(ring):
        # The builder expects a counterclockwise profile for a positive sweep.
        x, y = ring.T
        x, y = x - x[0], y - y[0]
        if np.dot(x, np.roll(y, -1)) < np.dot(y, np.roll(x, -1)):
            ring = ring[::-1]
        builder = PolyhedronBuilder(PolyhedronBuilderContext(ring))
        if loop:
            builder.make_loop(transforms, direction)
        else:
            builder.make_two_ended(transforms, direction)
        return _polyhedron(model, builder.get_points_3d(), builder.faces)

    if len(rings) == 1:
        return sweep(rings[0])
    solids = []
    if rings:
        for component in _section(rings).decompose():
            outer, *holes = component.to_polygons()
            body = sweep(outer)
            if holes:
                body = model.Difference()(body, *(sweep(hole) for hole in holes))
            solids.append(body)
    return solids[0] if len(solids) == 1 else model.Union()(*solids)


class PathGenerator:
    '''Interface for a path generator. The PathGenerator controls the tesselation
    resolution along the path.'''
    
    def get_r_generator(self, metadata):
        '''Returns an iterable for the 'r' value, a value between 0 and 1 that
        describes how far along the extrusion the path is.'''
        raise NotImplementedError
    
    def get_polygons_at(self, r):
        '''Returns the 'polygons' (the result of Path.polygons()) for a given r
        where r is between 0 and 1.'''
        raise NotImplementedError


@datatree
class BasicPathGenerator(PathGenerator):
    '''Provides an isomorphic path.'''
    path: Path
    polygons: tuple=dtfield(init=False)
    
    def get_r_generator(self, metadata):
        rings = self.path._contours(metadata)
        self.polygons = _indexed(rings) if rings else (np.empty((0, 2)), ())
        if len(self.polygons) == 1:
            self.polygons = self.polygons + (None,)
        fn = metadata.fn
        return (i / fn for i in range(fn + 1))
    
    def get_polygons_at(self, r):
        return self.polygons


@datatree
class Polyhedron2BuilderContext:
    path_generator: PathGenerator
    metadata: object
    
    def get_paths(self):
        return ((r,) + self.path_generator.get_polygons_at(r) 
                for r 
                in self.path_generator.get_r_generator(self.metadata))



@datatree
class Polyhedron2Builder:
    ctxt: Polyhedron2BuilderContext
    xform_function: FunctionType
    
    def __post_init__(self):
        self.points = []
        self.index_paths = []
        self.faces = []
    
    def make_open(self):
        self.make_body()
        self.faces.append(self.index_paths[0])
        self.faces.append(list(reversed(self.index_paths[-1])))
        
    def make_closed(self):
        self.make_body()
        self.make_face(self.index_paths[-1], self.index_paths[0])
        
    def make_body(self):
        for r, points, paths in self.ctxt.get_paths():
            if not paths:
                paths = (tuple(range(len(points))),)
                
            if len(paths) != 1:
                raise MultiplePathPolygonBuilderNotImplemented()
            
            offset_indexes = len(self.points)
            self.index_paths.append(
                tuple(i + offset_indexes for i in paths[0]))
                
            xform = self.xform_function(r)
            self.points.extend(xform * p for p in points)
            
            if len(self.index_paths) > 1:
                self.make_face_from_last_polys()
                
    def make_face_from_last_polys(self):
        self.make_face(self.index_paths[-2], self.index_paths[-1])

    def make_face(self, path1, path2):
        face = list(path1)
        face.extend(list(reversed(path2)))
        face.append(path1[-1])
        self.faces.append(face)

class LinearExtrudeTransformGenerator:
    scale: List[float]=(1.0, 1.0)
    twist_degrees: float=None
    twist_radians: float=None
    
    def __call__(self, r):
        return (l.tranZ(self.h * r) 
                * l.scale((1 + (self.scale[0] - 1) * r, 
                           1 + (self.scale[1] - 1) * r, 
                           1))) 


class RotateExtrudeTransformGenerator:
    scale: List[float]=(1.0, 1.0)
    twist_degrees: float=None
    twist_radians: float=None
    
    def __call__(self, r):
        return (l.tranZ(self.h * r) 
                * l.scale((1 + (self.scale[0] - 1) * r, 
                           1 + (self.scale[1] - 1) * r, 
                           1))) 


def test():
    SCALE = 2
    path = (PathBuilder(multi=True)
            .move([0, 0])
            .line([100 * SCALE, 0], 'linear')
            .spline([[150 * SCALE, 100 * SCALE], [20 * SCALE, 100 * SCALE]],
                     name='curve', cv_len=(0.5,0.4), angle=(90,), rel_len=0.8)
            .line([0, 100 * SCALE], 'linear2')
            .line([0, 0], 'linear3')
            
            .move([10, 10])
            .line([11, 10])
            .line([11, 11])
            .move([20, 10])
            .line([21, 10])
            .line([21, 11])
            .build())
    
    pg = BasicPathGenerator(path)
    md = core.EMPTY_ATTRS.with_fn(10)
    p2bc = Polyhedron2BuilderContext(pg, md)
    for r, points, paths in p2bc.get_paths():
        print(f'r={r}, points={points}, paths={paths}') 


def _twisted_groove_example():
    angles = np.deg2rad([-77, 43, 163])
    a, b, c = 300 * np.column_stack((np.cos(angles), np.sin(angles)))
    outline = (PathBuilder().move(a).line(b, 'front').line(c, 'back').line(a, 'left').build())
    profile = (PathBuilder().move((0, 0)).line((0, 135), 'lower')
               .line((-40 + 15 * np.sqrt(3), 135), 'lip')
               .arc_centre_sweep((-40, 150), -300, name='groove')
               .line((0, 165), 'shelf').line((0, 300), 'upper').build())
    # Section through the groove so both sides of the undercut are visible.
    cut = core.surface_args('front', .5, profile=('groove', .1), post=l.rotY(90))
    return core.ExampleParams(
        description='Twisted triangular section with two groove anchors at the same height.',
        shape_args=core.args(outline, profile=profile, twist=90, slices=360,
                             path_fn=16, profile_fn=60, cut_planes=(cut,)),
        anchors=(core.surface_args('front', .5, profile=('groove', .1)),
                 core.surface_args('front', .5, profile=('groove', .3))))


def _recessed_elbow_example():
    outline = (PathBuilder().move((180, 0))
               .arc_centre_sweep((130, 0), 180, name='crown')
               .arc_centre_sweep((130, 0), 180, name='base').build())
    profile = (PathBuilder().move((0, 0)).line((0, -35), 'start')
               .line((-20, -45), 'entry').line((-20, -65), 'recess')
               .line((0, -75), 'exit').line((0, -110), 'end').build())
    return core.ExampleParams(
        description='Negative sweep with anchors on the two shoulders of a recess.',
        shape_args=core.args(outline, profile=profile, fn=180, path_fn=40),
        anchors=(core.surface_args('crown', .2, profile=('entry', .5)),
                 core.surface_args('crown', .2, profile=('exit', .5))))


@core.shape
@datatree
class LinearExtrude(ExtrudedShape):
    '''Generates a linear extrusion of a given Path.'''
    path: Path | PathFactory=dtfield(doc='The outline or layer factory to extrude.')
    h: float=dtfield(_DefaultExtent(100), doc='The height of the extrusion.')
    twist: float=dtfield(0.0, doc='The twist of the extrusion in degrees.')
    slices: int=dtfield(4, doc='The number of slices to use for the extrusion if twist is applied.')
    scale: float=dtfield((1.0, 1.0), doc='The scale of the extrusion in X and Y.')
    fn: int=dtfield(None, doc='The number of facets to use for the extrusion.')
    path_fn: int=dtfield(None, doc='The number of facets to use for the extrusion.')
    use_polyhedrons: bool=dtfield(None, doc='If true will use polyhedrons to generate the extrusion.')
    cut_planes: tuple=dtfield(
        (),
        doc='Optional cut half-spaces as surface_args (path segment names use edge '
            'anchors). Pass post= in the anchor kwds for a local tilt (e.g. rotX '
            'around the edge). Anchor +Z is the plane normal; material is kept on '
            'the -Z side. When edge +Z points into the extrusion (legacy path '
            'winding), negative tilts clip the volume aggressively.',
    )
    cut_planes_debug: bool=dtfield(
        False,
        doc='If true with cut_planes set, render only the clip polyhedron (no extrusion).',
    )
    
    profile: Path=dtfield(None, doc='Open path of (signed offset, height).')
    profile_fn: int=dtfield(None, doc='Sampling resolution for the profile.')

    def __post_init__(self):
        self.h = _sweep_extent(self.path, self.profile, self.h, False)

    _SCALE=2
    
    EXAMPLE_SHAPE_ARGS=core.args(
        PathBuilder(reverse=True)
            .move([0, 0])
            .line([100 * _SCALE, 0], 'linear')
            .spline([[150 * _SCALE, 100 * _SCALE], [20 * _SCALE, 100 * _SCALE]],
                     name='curve', cv_len=(0.5,0.4), angle=(90,), rel_len=0.8)
            .line([0, 100 * _SCALE], 'linear2')
            .line([0, 0], 'linear3')
            .build(),
        h=80,
        fn=30,
        twist=45,
        slices=10,
        scale=(1, 0.3),
        use_polyhedrons=True
        )

    EXAMPLE_ANCHORS=(
                core.surface_args('edge', 'linear', 0.5),
                core.surface_args('linear2', 0.5, 10),
                core.surface_args('linear2', 0, 40),
                core.surface_args('linear2', 1, 40),
                core.surface_args('linear3', 0.5, 20, None, True, True),
                core.surface_args('curve', 0, 40),
                core.surface_args('curve', 0.1, rh=0.9),
                core.surface_args('curve', 0.2, 40),
                core.surface_args('curve', 0.3, 40),
                core.surface_args('curve', 0.4, 40),
                core.surface_args('curve', 0.5, 40, None, True, True),
                core.surface_args('curve', 0.6, 40, None, True, True),
                core.surface_args('curve', 0.7, 40, None, True, True),
                core.surface_args('curve', 0.8, 40, None, True, True),
                core.surface_args('curve', 0.9, 40, None, True, True),
                core.surface_args('curve', 1, 40, None, True, True),
                core.surface_args('azimuth', 'curve', az_angle=45, rh=0.05),
                core.surface_args('linear2', 0.1, rh=0.9),
                core.surface_args('linear2', 0.5, 0.9, True, True),
                core.surface_args('linear2', 1.0, rh=0.9),
                )
        
    EXAMPLES_EXTENDED={
        'example2': core.ExampleParams(
            shape_args=core.args(
                PathBuilder(reverse=True)
                    .move([0, 0])
                    .line([50 * _SCALE, 0], 'linear1')
                    .line([50 * _SCALE, 50 * _SCALE], 'linear2')
                    .line([0, 50 * _SCALE], 'linear3')
                    .line([0, 0], 'linear4')
                    .build(),
                h=50,
                ),
            anchors=(
                core.surface_args('linear1', 0, 0),
                core.surface_args('linear1', 0.5, 25 * _SCALE),
                core.surface_args('linear2', 0, 0),
                core.surface_args('linear2', 1, 0),
                )),
        'example3': core.ExampleParams(
            shape_args=core.args(
                PathBuilder()
                    .move([0, 0])
                    .line([50 * _SCALE, 0], 'linear1')
                    .arc_tangent_point([0, 50 * _SCALE], name='curve', angle=90)
                    .line([0, 0], 'linear4')
                    .build(),
                h=50,
                fn=80,
                #slices=20,
                #twist=90,
                #use_polyhedrons=False
                ),
            anchors=(
                core.surface_args('linear1', 0, 0),
                core.surface_args('linear1', 0.5, 25 * _SCALE),
                core.surface_args('curve', 0, 0),
                core.surface_args('curve', 0.6, 0),
                core.surface_args('curve', 1, 0),
                core.surface_args('curve', 0, 50),
                core.surface_args('curve', 0.6, 50),
                core.surface_args('curve', 1, 50),
                core.surface_args('linear4', 0, 0),
                core.surface_args('linear4', 1, 0),
                )),
        'example4': core.ExampleParams(
            shape_args=core.args(
                PathBuilder()
                    .move([_SCALE * 50, 0])
                    .qspline([(100 * _SCALE, 100 * _SCALE), (0, _SCALE * 50)], name='curve')
                    .line([_SCALE * 50, 0], 'linear1')
                    .build(),
                h=50,
                fn=80,
                #use_polyhedrons=False
                ),
            anchors=(
                core.surface_args('linear1', 0, 0),
                core.surface_args('linear1', 0.5, 25 * _SCALE),
                core.surface_args('curve', 0, 0),
                core.surface_args('curve', 0.6, 0),
                core.surface_args('curve', 1, 0),
                )),
        'example5': core.ExampleParams(
            shape_args=core.args(
                PathBuilder()
                    .move([5 * _SCALE, 0])
                    .line([50 * _SCALE, 0], 'linear1')
                    .arc_tangent_point([55 * _SCALE, 5 * _SCALE], name='curve1')
                    .line([55 * _SCALE, 50 * _SCALE], 'linear2')
                    .arc_tangent_point([50 * _SCALE, 55 * _SCALE], name='curve2')
                    .line([5 * _SCALE, 55 * _SCALE], 'linear3')
                    .arc_tangent_point([0 * _SCALE, 50 * _SCALE], name='curve3')
                    .line([0 * _SCALE, 5 * _SCALE], 'linear4')
                    .arc_tangent_point([5 * _SCALE, 0 * _SCALE], name='curve4')
                    .build(),
                h=55,
                fn=64,
                #slices=20,
                #twist=90,
                #use_polyhedrons=False
                ),
            anchors=(
                core.surface_args('centre_of', 'curve1', 0, normal_segment='linear3'),
                core.surface_args('centre_of', 'curve2', 0),
                core.surface_args('centre_of', 'curve3', 0),
                core.surface_args('centre_of', 'curve4', 0)
                )),
        'example7': core.ExampleParams(
            shape_args=core.args(
                PathBuilder()
                    .move([_SCALE * 50, 0])
                    .spline([
                        (100 * _SCALE, 100 * _SCALE), 
                        (100 * _SCALE, 100 * _SCALE), 
                        (0, _SCALE * 50)], name='curveX')
                    .line([_SCALE * 50, 0], 'linear1')
                    .build(),
                h=40 * _SCALE,
                fn=80,
                #use_polyhedrons=False
                ),
            anchors=(
                core.surface_args('linear1', 0.5, 0),
                # core.surface_args('linear1', 0.5, 25 * _SCALE),
                core.surface_args('curveX', 0, 0),
                core.surface_args('curveX', 0.1, 0),
                core.surface_args('curveX', 0.2, 0),
                core.surface_args('curveX', 0.3, 0),
                core.surface_args('curveX', 0.4, 0),
                core.surface_args('curveX', 0.5, 0),
                core.surface_args('curveX', 0.6, 0),
                core.surface_args('curveX', 1, 0),
                core.surface_args('curveX', 1, 120),
                core.surface_args('azimuth', 'curveX', az_angle=0, rh=1),
                core.surface_args('azimuth', 'curveX', az_angle=2, rh=1 ),
                core.surface_args('azimuth', 'curveX', az_angle=20, rh=1),
                core.surface_args('azimuth', 'curveX', az_angle=30, rh=1),
                core.surface_args('azimuth', 'curveX', az_angle=40, rh=1),
                core.surface_args('azimuth', 'curveX', az_angle=140, rh=1),
                )),
        'example8': core.ExampleParams(
            shape_args=core.args(
                PathBuilder()
                    .move([_SCALE * 50, 0])
                    .spline([
                        (100 * _SCALE, 100 * _SCALE),
                        (100 * _SCALE, 100 * _SCALE),
                        (0, _SCALE * 50)], name='curveX')
                    .line([_SCALE * 50, 0], 'linear1')
                    .build(),
                h=40 * _SCALE,
                fn=80,
                cut_planes=(
                    # core.surface_args(
                    #     'linear1', 0.5, 0,
                    #     post=l.rotX(l.angle(degrees=100)),
                    # ),
                    core.surface_args(
                        'curveX', 0.1, 0,
                        post=l.rotX(l.angle(degrees=120)),
                    ),
                ),
                use_polyhedrons=True,
                cut_planes_debug=False,
                ),
            anchors=(
                core.surface_args('linear1', 0.5, 0),
                core.surface_args('curveX', 0, 0),
                core.surface_args('curveX', 0.1, 0),
                core.surface_args('curveX', 0.2, 0),
                core.surface_args('curveX', 0.3, 0),
                core.surface_args('curveX', 0.4, 0),
                core.surface_args('curveX', 0.5, 0),
                core.surface_args('curveX', 0.6, 0),
                core.surface_args('curveX', 1, 0),
                core.surface_args('curveX', 1, 120),
                core.surface_args('azimuth', 'curveX', az_angle=0, rh=1),
                core.surface_args('azimuth', 'curveX', az_angle=2, rh=1),
                core.surface_args('azimuth', 'curveX', az_angle=20, rh=1),
                core.surface_args('azimuth', 'curveX', az_angle=30, rh=1),
                core.surface_args('azimuth', 'curveX', az_angle=40, rh=1),
                core.surface_args('azimuth', 'curveX', az_angle=140, rh=1),
                )),
        'example9': core.ExampleParams(
            shape_args=core.args(
                PathBuilder()
                    .move([10, 0])
                    .line([0, 10], 'l1')
                    .line([20, 10], 'l2')
                    .line([10, 0], 'l3')
                    .build(),
                h=5,
                fn=32,
                cut_planes=(
                    core.surface_args(
                        'l2', 0.5, 0,
                        post=l.rotX(l.angle(degrees=10)),
                    ),
                ),
                ),
            anchors=(
                # core.surface_args('l1', 0.5, 0),
                # core.surface_args('l1', 0.5, 2.5),
                # core.surface_args('l2', 0.5, 0),
                # core.surface_args('l3', 0.5, 0),
                )),
        'example9_cutter': core.ExampleParams(
            shape_args=core.args(
                PathBuilder()
                    .move([10, 0])
                    .line([0, 10], 'l1')
                    .line([20, 10], 'l2')
                    .line([10, 0], 'l3')
                    .build(),
                h=5,
                fn=32,
                cut_planes=(
                    core.surface_args(
                        'l2', 0.5, 0,
                        post=l.rotX(l.angle(degrees=45)),
                    ),
                ),
                cut_planes_debug=True,
                ),
            anchors=(
                core.surface_args(
                    'l2', 0.5, 0,
                    post=l.rotX(l.angle(degrees=45)),
                ),
            )),
        'twisted_groove': _twisted_groove_example(),
        }

    def render(self, renderer):
        if not isinstance(self.path, PathFactory):
            renderer.add_path(self.path)
        if self.profile is not None:
            renderer.add_path(self.profile)
        if not self.cut_planes:
            return self._render_body(renderer)
        node = self._backend_path_extrusion(renderer, rotational=False) if self._has_layers() else None
        if self.cut_planes_debug:
            return renderer.add(self._cut_polyhedron_model(renderer, node))
        renderer.push(
            core.ModeShapeFrame.INTERSECT,
            l.IDENTITY,
            renderer.get_current_attributes(),
            'clip',
            self.__class__.__name__,
        )
        try:
            renderer.add(self._cut_polyhedron_model(renderer, node))
            if node is None:
                return self._render_body(renderer)
            renderer.add(node)
            return renderer
        finally:
            renderer.pop()

    def _render_body(self, renderer):
        if self._has_layers() or self.use_polyhedrons or (self.use_polyhedrons is None and
            renderer.get_current_attributes().use_polyhedrons):
            return self.render_as_polyhedron(renderer)
        return self.render_as_linear_extrude(renderer)

    def _extrusion_bbox_points(self, renderer, node=None) -> np.ndarray:
        if node is not None:
            from pythonopenscad.m3dapi import M3dRenderer

            manifold = node.renderObj(M3dRenderer()).get_solid_manifold()
            return np.asarray(manifold.bounding_box()).reshape(2, 3)
        if self._has_layers():
            return self._layer_geometry(renderer, rotational=False)[0]
        polygons = self.path._contours(self.get_path_attributes(renderer))
        if self.twist and polygons:
            # Native extrusion may tessellate between our explicit layers.
            # Rotation preserves radius and linear scaling is bounded by its endpoints.
            radius = max(np.linalg.norm(p, axis=1).max() for p in polygons)
            radius *= max(1, *np.abs(self.scale))
            return np.array([[-radius, -radius, 0], [radius, radius, self.h]])
        points = []
        for transform in self.generate_transforms():
            for poly in polygons:
                for pt in poly:
                    v = transform * l.GVector((float(pt[0]), float(pt[1]), 0.0))
                    points.append(v.A[:3])
        return np.array(points, dtype=float)

    def _bbox_cut_planes(self, renderer, node=None) -> tuple[l.GMatrix, ...]:
        points = self._extrusion_bbox_points(renderer, node)
        if not points.size:
            return ()
        min_pt = points.min(axis=0)
        max_pt = points.max(axis=0)
        size = max_pt - min_pt
        post = l.translate(min_pt.tolist())
        box = core.Box(size.tolist())
        return tuple(
            face_to_cut_plane(post * box.face_centre(face), z_outward=True)
            for face in ('front', 'back', 'left', 'right', 'base', 'top')
        )

    def _cut_plane_from_anchor(self, anchor: core.AnchorArgs) -> l.GMatrix:
        '''Build a clip half-space from a path edge anchor.

        Uses the anchor +Z axis as the plane normal (same as coordinate anchors).
        polyhedron_from_planes keeps material on -Z. When path winding is correct,
        +Z points away from the surface and an untilted plane is redundant; when
        +Z points into the extrusion, -Z is outside and tilts remove the body.
        '''
        frame = core.apply_at_args(
            self,
            *anchor.args_[1][0],
            **anchor.args_[1][1],
        )
        return face_to_cut_plane(frame, z_outward=True)

    def _cut_polyhedron_model(self, renderer, node=None):
        planes = list(self._bbox_cut_planes(renderer, node))
        if not planes:
            return renderer.model.Union()
        for anchor in self.cut_planes:
            if not isinstance(anchor, core.AnchorArgs):
                raise core.IllegalParameterException(
                    f'cut_planes entries must be AnchorArgs, got {anchor!r}.')
            planes.append(self._cut_plane_from_anchor(anchor))
        try:
            mesh = polyhedron_from_planes(planes)
        except EmptyPolyhedron:
            return renderer.model.Union()
        return _polyhedron(renderer.model, mesh.vertices.tolist(), mesh.faces)
        
    def get_path_attributes(self, renderer):
        metadata = renderer.get_current_attributes()            
        if self.path_fn:
            metadata = metadata.with_fn(self.path_fn)  
        elif self.fn:
            metadata = metadata.with_fn(self.fn)
            
        if self.twist or self.scale != (1, 1):
            metadata = metadata.with_segment_lines(True)
        return metadata

    def render_as_linear_extrude(self, renderer):
        polygon = _polygon(renderer.model, self.path._contours(self.get_path_attributes(renderer)))
        if polygon is None:
            return renderer.add(renderer.model.Union())
        params = core.fill_params(
            self, 
            renderer, 
            ('fn',), 
            exclude=('path', 'profile', 'profile_fn', 'use_polyhedrons', 'path_fn', 'cut_planes', 'cut_planes_debug'),
            xlation_table={'h': 'height'})
        return renderer.add(renderer.model.linear_extrude(**params)(polygon))
    
    def generate_transforms(self):
        '''Generates a list of transforms for the given set of parameters.'''
        slices = self.slices if self.twist != 0 else 1
        sx = (self.scale[0] - 1) / slices
        sy = (self.scale[1] - 1) / slices
        rot = self.twist / slices
        return (l.IDENTITY,) + tuple(
            l.tranZ(self.h * i / slices) 
              * l.scale([1 + sx * i, 1 + sy * i, 1])
                * l.rotZ(-rot * i)
            for i in range(1, slices + 1))

    def render_as_polyhedron(self, renderer):
        node = self._backend_path_extrusion(renderer, rotational=False)
        if node is not None:
            renderer.add(node)
            return renderer
        if self._has_layers():
            points, faces = self._layer_geometry(renderer, rotational=False)
            renderer.add(_polyhedron(renderer.model, points.tolist(), faces.tolist()))
            return renderer
        rings = self.path._contours(self.get_path_attributes(renderer))
        renderer.add(_swept_model(renderer.model, rings, self.generate_transforms(), self.h > 0))
        return renderer
    
    def _z_radians_scale_align(self, rel_h, twist_vector):
        xelipse_max = self.scale[0] * rel_h + (1 - rel_h)
        yelipse_max = self.scale[1] * rel_h + (1 - rel_h)
        eliplse_angle = np.arctan2(xelipse_max * twist_vector.y, yelipse_max * twist_vector.x)
        circle_angle = np.arctan2(twist_vector.y, twist_vector.x)
        return eliplse_angle - circle_angle
        
    def _surface_frame(self, op, t, h, apply_offset, profile=None):
        """Differentiate both paths before constructing the local tangent frame."""
        if profile is not None:
            point, tangent, drift, h, dh, winding = self._surface_parameters(op, t, profile)
        else:
            point, tangent = self._planar_anchor(op, t, apply_offset)
            if self.profile is not None and apply_offset:
                point, drift, dh = self._profile_position(op, t, h)
            else:
                drift, dh = np.zeros(2), 1.
            winding = np.sign(self.h)
        return self._linear_frame(point, tangent, drift, h, dh, winding)

    def _linear_frame(self, point, tangent, drift, h, dh, winding):
        r = h / self.h
        rate = -np.deg2rad(self.twist)
        c, s = np.cos(rate * r), np.sin(rate * r)
        rotation = np.array([[c, -s], [s, c]])
        delta = np.asarray(self.scale) - 1
        scale = 1 + r * delta
        xy = rotation @ point
        du = scale * (rotation @ tangent)
        # Differentiate scale and rotation with respect to the profile parameter.
        dv = scale * (rotation @ drift) + dh / self.h * (
            delta * xy + scale * rate * np.array([-xy[1], xy[0]]))
        return _surface_axes(np.r_[scale * xy, h], np.r_[du, 0], np.r_[dv, dh],
                             winding * self.h)

    @core.anchor('Anchor to the path edge and surface.')
    def edge(self, 
             path_node_name, 
             t:float =0, 
             h:float =0, 
             rh:float | None =None, 
             ex_end: bool=False,
             linear_compat: bool=False,
             align_twist:bool =False, 
             align_scale:bool =False, 
             apply_offset:bool =True,
             *, profile: tuple[Any, float] | None = None, r: float | None = None) -> l.GMatrix:
        '''Anchors to the edge and surface of the linear extrusion.
        Args:
            r: Factory layer parameter in [0, 1].
            profile: Select (profile segment name, t) for an outward surface frame
                instead of specifying a sweep position.
            path_node_name: The path node name to attach to.
            t: 0 to 1 being the beginning and end of the segment. Numbers out of 0-1
               range will depart the path linearly.
            h: The absolute height of the anchor location.
            rh: The relative height (0-1).
            align_twist: Align the anchor for the twist factor.
            align_scale: Align for taper. Set both align_twist and align_scale
                to True for a tangent frame on the continuous surface. X follows
                the contour in model-local XY and Z is the surface normal.
                A collapsed contour has no unique tangent.
            apply_offset: If True and the Path has an offset, then the offset will be
                           applied to the position. This provides an easy way to align
                           the anchor to the base Path of the extrusion.
        '''
        if r is not None and (rh is not None or ex_end or linear_compat):
            raise ValueError("Use r alone to select the factory layer")
        if profile is not None and (h or rh is not None or ex_end or linear_compat or not apply_offset):
            raise ValueError("Use profile alone to select the sweep position")
        if linear_compat:
            ex_end = not ex_end
        if rh is not None:
            h = h + rh * self.h
        if ex_end:
            h = self.h - h
        if isinstance(self.path, PathFactory):
            return self._linear_frame(*self._factory_parameters(
                path_node_name, t, r, h, profile, apply_offset))
        if r is not None:
            raise ValueError("r requires a PathFactory")
        if isinstance(path_node_name, OpBase):
            op = path_node_name
        else:
            op = self.path.name_map.get(path_node_name)
        if not op:
            raise UnknownOperationException(f'Could not find {path_node_name}')
        if profile is not None or (align_twist and align_scale):
            return self._surface_frame(op, t, h, apply_offset, profile)
        normal_t = 0 if t < 0 else 1 if t > 1 else t
        axis_point, plane_dir = self._planar_anchor(op, normal_t, apply_offset)
        if self.profile is not None and apply_offset:
            local, _, _ = self._profile_position(op, t, h)
            axis_point = local
        elif t != normal_t or (self.profile is None and not apply_offset and op.get_offset()):
            local, _ = self._planar_anchor(op, t, apply_offset or self.profile is None)
        else:
            local = axis_point
        pos = self.to_3d_from_2d(local, h)
        twist_vector = self.to_3d_from_2d(axis_point, 0)
        twist_radius = twist_vector.length()
        x_direction = self.to_3d_from_2d([plane_dir[0], -plane_dir[1]])
        z_direction = self.eval_z_vector(1)
        y_direction = z_direction.cross3D(x_direction)
        orientation = l.GMatrix.from_zyx_axis(x_direction, y_direction, z_direction) * l.rotX(90)
        
        # The twist angle is simply a rotation about Z depending on height.
        rel_h = h / self.h
        twist_angle = self.twist * rel_h
        twist_rot = l.rotZ(-twist_angle)
        
        twist_align = l.IDENTITY
        z_to_centre = l.IDENTITY
        if align_twist:
            # Aligning to the twist requires rotation about a axis perpendicular to the
            # axis of the twist (which is at (0, 0, h).
            z_to_centre = l.rot_to_V(twist_vector, [0, 0, 1])
            twist_align = l.rotZ(
                radians=np.arctan2(self.twist * np.pi / 180 * twist_radius , self.h))

        # The scale factors are for the x and y axii.
        scale = l.scale(
            tuple(self.scale[i] * rel_h + (1 - rel_h) for i in range(2)) + (1,))
        
        scale_zalign = l.IDENTITY
        scale_xalign = l.IDENTITY
        if align_scale:
            # Scaling adjustment along the Z plane is equivalent to a z rotation 
            # of the difference of the angle of a circle and the scaleg cirle.
            scale_zalign = l.rotY(radians=self._z_radians_scale_align(rel_h, twist_vector)) 
            
            scaled_vector = scale * twist_vector
            scale_xalign = l.rotZ(radians=-np.arctan2(
                twist_vector.length() - scaled_vector.length(), rel_h * self.h)) 
                      
        twisted = (twist_rot * l.translate(pos) * z_to_centre.I 
                   * twist_align * z_to_centre * orientation * scale_zalign * scale_xalign)
        
        result = scale * twisted 

        # Descaling the matrix so the co-ordinates don't skew.
        result = result.descale()
        return result
    
    @core.anchor('Anchor to the path edge projected to surface by path op index.')
    def path_op(self, 
                path_op_index:int =1, 
                t:float =0, 
                h:float =0, 
                rh:float | None =None, 
                ex_end: bool=False,
                linear_compat: bool=False,
                align_twist:bool =False, 
                align_scale:bool =False, 
                apply_offset:bool =True) -> l.GMatrix:
        if isinstance(self.path, PathFactory):
            raise ValueError("Use a named factory segment instead of a path index")
        return self.edge(
            path_node_name=self.path.ops[path_op_index], 
            t=t, 
            h=h, 
            rh=rh, 
            ex_end=ex_end,
            linear_compat=linear_compat,
            align_twist=align_twist, 
            align_scale=align_scale, 
            apply_offset=apply_offset)
    
    @core.anchor('Centre of segment.')
    def centre_of(self, segment_name, t=0, rh=0, normal_segment=None, angle=0) -> l.GMatrix:
        '''Returns a transformation to the centre of the given segment (arc) with the
        direction aligned to the coordinate system. The rh parameter is the 
        relative height (0-1) of the arc centre. The normal_segment is the name of the
        segment to align the normal to. If not given the normal will be aligned to the
        segment given by segment_name at the given t value.'''

        angle = l.angle(angle)
        if isinstance(self.path, PathFactory):
            raise ValueError("Factory layers support named edge and azimuth anchors")
        centre_2d = self.path.get_centre_of(segment_name)
        if centre_2d is None:
            raise UnknownOperationException(f'Segment has no "centre" property: {segment_name}')
        
        op = self.path.name_map.get(normal_segment if normal_segment else segment_name)
        if not op:
            raise UnknownOperationException(f'Could not find normal segment name "{normal_segment}"')
        normal = op.normal2d(t)
        
        return (l.translate([centre_2d[0], centre_2d[1], rh * self.h])
                * l.rotZSinCos(-normal[1], -normal[0])
                * l.ROTY_180
                * l.ROTZ_90
                * angle.rotZ)
        
    @core.anchor('Azimuth to segment start.')
    def azimuth(self, segment_name, az_angle: Union[float, l.Angle]=0, t_index: int=0, 
                t_end: bool=False, h=0, rh=None, align_twist=False, align_scale=False, 
                t_range: Tuple[float, float]=(0.0, 1.0), apply_offset=True,
                *, r: float | None = None) -> l.GMatrix:
        '''Returns a transformation to the point on the given curve segment (cubic, quadratic, 
        or arc) where the normal forms the specified azimuth from the start of the given t_range.
        This allows anchors to be located by angle along the curve segment.'''
        
        if isinstance(self.path, PathFactory):
            if r is not None and rh is not None:
                raise ValueError("Use r alone to select the factory layer")
            r = self._factory_r(r, h + (rh or 0) * self.h)
            h, rh = 0, None
        azimuth_t = self._anchor_azimuth(r, segment_name, az_angle, t_end, t_range)

        if not azimuth_t or len(azimuth_t) < t_index + 1:
            params_str = f'az_angle={az_angle} t_index={t_index} t_end={t_end} t_range={t_range}'
            if azimuth_t:
                # Requesting the second root but it's not there.
                raise AzimuthNotPossibleOnSegment(
                    f'Requested t_index not available for "{segment_name}" with {params_str}')
            raise AzimuthNotPossibleOnSegment(
                f'Azimuth not possible for segment "{segment_name}" with {params_str}')
            
        t = azimuth_t[t_index]
        return self.edge(segment_name, t, h, rh, align_twist=align_twist,
                         align_scale=align_scale, apply_offset=apply_offset, r=r)
        

@core.shape
@datatree
class RotateExtrude(ExtrudedShape):
    '''Generates a circular/arc extrusion of a given Path.'''
    path: Path | PathFactory=core.dtfield(doc='The outline or layer factory to extrude.')
    angle: l.Angle | float=core.dtfield(_DefaultExtent(360), doc='The sweep angle to extrude.')
    convexity: int=core.dtfield(10, doc='Openscad convexity parameter.')
    path_fn: int=None
    fn: int=None
    fa: float=None
    fs: float=None
    use_polyhedrons: bool=core.dtfield(
        True, doc='Use polyhedrons instead of rotate_extrude.')

    profile: Path=dtfield(None, doc='Open path of (signed offset, angle in degrees).')
    profile_fn: int=dtfield(None, doc='Sampling resolution for the profile.')

    def __post_init__(self):
        self.angle = _sweep_extent(self.path, self.profile, self.angle, True)

    _SCALE=1.0
    
    EXAMPLE_SHAPE_ARGS=core.args(
        PathBuilder(reverse=True)
            .move([0, 0])
            .line([110 * _SCALE, 0], 'linear')
            .arc_tangent_point([10 * _SCALE, 100 * _SCALE], name='curve', angle=120)
            .line([0, 100 * _SCALE], 'linear2')
            .line([0, 0], 'linear3')
            .build(),
        angle=120,
        fn=80,
        use_polyhedrons=True
        )

    EXAMPLE_ANCHORS=(
                core.surface_args('edge', 'linear', 0.5),
                core.surface_args('linear2', 0.5, 10),
                core.surface_args('linear2', 0, 40),
                core.surface_args('linear2', 1, 40),
                core.surface_args('linear3', 0.5, 20),
                core.surface_args('curve', 0, 45),
                core.surface_args('curve', 0.1, 40),
                core.surface_args('curve', 0.2, 40),
                core.surface_args('curve', 0.3, 40),
                core.surface_args('curve', 0.4, 40),
                core.surface_args('curve', 0.5, 40),
                core.surface_args('curve', 0.6, 40),
                core.surface_args('curve', 0.7, 40),
                core.surface_args('curve', 0.8, 40),
                core.surface_args('curve', 0.9, 40),
                core.surface_args('curve', 1, 70),
                core.surface_args('linear2', 0.1, 0.9),
                core.surface_args('linear2', 0.5, 0.9),
                core.surface_args('linear2', 1.0, 0.9),
                core.surface_args('centre_of', 'curve', 0),
                )
    
    EXAMPLES_EXTENDED={
        'example2': core.ExampleParams(
            shape_args=core.args(
                PathBuilder()
                    .move([0, 0])
                    .line([110 * _SCALE, 0], 'linear')
                    .line([25 * _SCALE, 25 * _SCALE], 'linear1')
                    .arc_tangent_point([10 * _SCALE, 100 * _SCALE], name='curve', angle=-40)
                    .line([0, 100 * _SCALE], 'linear2')
                    .line([0, 0], 'linear3')
                    .build(),
                angle=120,
                fn=80,
                ),
            anchors=(
                core.surface_args('linear', 0.5),
                core.surface_args('linear', 1),
                core.surface_args('linear1', 0.5),
                core.surface_args('linear1', 1),
                core.surface_args('curve', 0.2),
                core.surface_args('curve', 1),)),
        'example4': core.ExampleParams(
            shape_args=core.args(
                PathBuilder(reverse=True)
                    .move([_SCALE * 50, 0])
                    .qspline([(100 * _SCALE, 100 * _SCALE), (0, _SCALE * 50)], name='curve')
                    .line([_SCALE * 50, 0], 'linear1')
                    .build(),
                angle=120,
                fn=80,
                #use_polyhedrons=False
                ),
            anchors=(
                core.surface_args('linear1', 0.5, 0),
                # core.surface_args('linear1', 0.5, 25 * _SCALE),
                core.surface_args('curve', 0, 0),
                core.surface_args('curve', 0.1, 0),
                core.surface_args('curve', 0.2, 0),
                core.surface_args('curve', 0.3, 0),
                core.surface_args('curve', 0.4, 0),
                core.surface_args('curve', 0.5, 0),
                core.surface_args('curve', 0.6, 0),
                core.surface_args('curve', 1, 0),
                core.surface_args('curve', 1, 120),
                core.surface_args('azimuth', 'curve', az_angle=10, angle=120),
                core.surface_args('azimuth', 'curve', az_angle=20, angle=120),
                core.surface_args('azimuth', 'curve', az_angle=30, angle=120),
                core.surface_args('azimuth', 'curve', az_angle=40, angle=120),
                core.surface_args('azimuth', 'curve', az_angle=50, angle=120),
                core.surface_args('azimuth', 'curve', az_angle=0, angle=121),
                core.surface_args('azimuth', 'curve', az_angle=-5, t_end=True, angle=120),
                )),
        'example7': core.ExampleParams(
            shape_args=core.args(
                PathBuilder(reverse=True)
                    .move([_SCALE * 50, 0])
                    .spline([
                        (100 * _SCALE, 100 * _SCALE), 
                        (100 * _SCALE, 100 * _SCALE), 
                        (0, _SCALE * 50)], name='curve')
                    .line([_SCALE * 50, 0], 'linear1')
                    .build(),
                angle=120,
                fn=80,
                #use_polyhedrons=False
                ),
            anchors=(
                core.surface_args('linear1', 0.5, 0),
                # core.surface_args('linear1', 0.5, 25 * _SCALE),
                core.surface_args('curve', 0, 0),
                core.surface_args('curve', 0.1, 0),
                core.surface_args('curve', 0.2, 0),
                core.surface_args('curve', 0.3, 0),
                core.surface_args('curve', 0.4, 0),
                core.surface_args('curve', 0.5, 0),
                core.surface_args('curve', 0.6, 0),
                core.surface_args('curve', 1, 0),
                core.surface_args('curve', 1, 120),
                core.surface_args('azimuth', 'curve', az_angle=0, angle=120),
                core.surface_args('azimuth', 'curve', az_angle=2, angle=120),
                core.surface_args('azimuth', 'curve', az_angle=20, angle=120),
                core.surface_args('azimuth', 'curve', az_angle=30, angle=120),
                core.surface_args('azimuth', 'curve', az_angle=40, angle=120),
                core.surface_args('azimuth', 'curve', az_angle=140, angle=120),
                core.surface_args('azimuth', 'curve', az_angle=-1, t_end=True, angle=120),
                )),
        'arc_azimuth': core.ExampleParams(
            shape_args=core.args(
                PathBuilder(reverse=True)
                    .move([0, _SCALE * -25])
                    .line([_SCALE * 25, _SCALE * -25], 'linear1')
                    .arc_tangent_point([_SCALE * 25, _SCALE * -50], name='curve1')
                    .arc_tangent_point([_SCALE * 25, _SCALE * 50], angle=180, name='curve2')
                    .arc_tangent_point([_SCALE * 25, _SCALE * 25], angle=180, name='curve3')
                    .line([0, _SCALE * 25], 'linear2')
                    .line([0, _SCALE * -25], 'linear3')
                    .build(),
                angle=120,
                fn=80,
                #use_polyhedrons=False
                ),
            anchors=(
                core.surface_args('linear1', 0.5, 0),
                core.surface_args('azimuth', 'curve1', az_angle=l.angle(-45), angle=120),
                core.surface_args('azimuth', 'curve1', az_angle=45, t_end=True, angle=120),
                core.surface_args('azimuth', 'curve2', az_angle=45, angle=120),
                core.surface_args('azimuth', 'curve2', az_angle=-45, t_end=True, angle=120),
                )),
        'arc_azimuth2': core.ExampleParams(
            shape_args=core.args(
                PathBuilder(reverse=True)
                    .move([0, _SCALE * 25])
                    .line([_SCALE * 25, _SCALE * 25], 'linear1')
                    .arc_tangent_point([_SCALE * 25, _SCALE * 50], name='curve1')
                    .arc_tangent_point([_SCALE * 25, _SCALE * -50], angle=180, name='curve2')
                    .arc_tangent_point([_SCALE * 25, _SCALE * -25], angle=180, name='curve3')
                    .line([0, _SCALE * -25], 'linear2')
                    .line([0, _SCALE * 25], 'linear3')
                    .build(),
                angle=120,
                fn=80,
                #use_polyhedrons=False
                ),
            anchors=(
                core.surface_args('linear1', 0.5, 0),
                # core.surface_args('azimuth', 'curve1', az_angle=45, angle=120),
                # core.surface_args('azimuth', 'curve1', az_angle=-45, t_end=True, angle=120),
                # core.surface_args('azimuth', 'curve2', az_angle=-45, angle=120),
                # core.surface_args('azimuth', 'curve2', az_angle=45, t_end=True, angle=120),
                )),
        'offset_ex': core.ExampleParams(
            description='An example of using the offset modifier with a Path containing a '
                        'variety of primitive segments.',
            shape_args=core.args(
                PathBuilder(
                    path_modifier=PathModifier(trim_negx=True).round().add_offset(_SCALE * 8),
                    reverse=True)
                    .move([5 * _SCALE, _SCALE * -25])
                    .line([_SCALE * 25, _SCALE * -25], 'linear1')
                    .arc_tangent_point([_SCALE * 25, _SCALE * -50], name='curve1')
                    .spline(
                        ([_SCALE * 50, _SCALE * -50], [_SCALE * 5, _SCALE * 50], [_SCALE * 25, _SCALE * 50]), 
                        angle=(0, 180), rel_len=0.5, name='curve2')
                    .qspline(([_SCALE * 55, _SCALE * 45], [_SCALE * 25, _SCALE * 25]), name='curve3')
                    .line([5 * _SCALE, _SCALE * 25], 'linear2')
                    .line([5 * _SCALE, _SCALE * -25], 'linear3')
                    .build(),
                angle=120,
                fn=80,
                #use_polyhedrons=False
                ),
            anchors=(
                core.surface_args('linear1', 0.5, 0),
                core.surface_args('azimuth', 'curve1', az_angle=l.angle(-45), angle=120),
                core.surface_args('azimuth', 'curve1', az_angle=45, t_end=True, angle=120),
                core.surface_args('azimuth', 'curve2', az_angle=45, angle=120),
                core.surface_args('azimuth', 'curve2', az_angle=-45, t_end=True, angle=120),
                core.surface_args('curve3', 0.5),
                )),
        'recessed_elbow': _recessed_elbow_example(),
        }
    
    def select_attrs(self, renderer):
        meta_data = renderer.get_current_attributes()
        if self.path_fn:
            return meta_data.with_fn(self.path_fn)
        elif self.fn:
            return meta_data.with_fn(self.fn)
        return meta_data
    
    def select_path_attrs(self, renderer):
        meta_data = self.select_attrs(renderer)
        if self.path_fn:
            meta_data = meta_data.with_fn(self.path_fn)  
        elif self.fn:
            meta_data = meta_data.with_fn(self.fn)
        return meta_data
    
    def render(self, renderer):
        if not isinstance(self.path, PathFactory):
            renderer.add_path(self.path)
        if self.profile is not None:
            renderer.add_path(self.profile)
        if self._has_layers() or self.use_polyhedrons or (self.use_polyhedrons is None and
            renderer.get_current_attributes().use_polyhedrons):
            return self.render_as_polyhedron(renderer)
        else:
            return self.render_rotate_extrude(renderer)

    def render_rotate_extrude(self, renderer):
        polygon = _polygon(renderer.model, self.path._contours(self.select_path_attrs(renderer)))
        if polygon is None:
            return renderer.add(renderer.model.Union())
        params = core.fill_params(
            self, 
            renderer, 
            tuple(core.ARGS_XLATION_TABLE.keys()), 
            exclude=('path', 'profile', 'profile_fn', 'path_fn', 'degrees', 'radians', 'use_polyhedrons'))

        params['angle'] = l.angle(self.angle).degrees() # Openscad uses degrees for angle.
        
        return renderer.add(renderer.model.rotate_extrude(**params)(polygon))
    
    # def bounding_box(self, points: np.array):
    #     '''Returns the bounding box of the given set of points.'''
    #     min_v = np.min(points, axis=1)[0]
    #     max_v = np.max(points, axis=1)[0]
    #     return (min_v[0], min_v[1], max_v[0], max_v[1])
    
    def generate_transforms(self, renderer):
        '''Generates a list of transforms for the given set of parameters.'''
        fn = self.select_attrs(renderer).fn
        segments = fn if fn else 16

        rotations = l.angle(self.angle).radians() / (np.pi * 2)
        if np.abs(rotations) > 1:
            rotations = np.sign(rotations)
        
        segments = int(np.abs(rotations) * segments)
        if segments < 4:
            segments = 4
            
        rot = np.pi * 2 * rotations / segments
        return rotations, (l.ROTX_90,) + tuple(
            l.rotZ(radians=rot * i) * l.ROTX_90
            for i in range(1, segments + 1))
        
    def render_as_polyhedron(self, renderer):
        node = self._backend_path_extrusion(renderer, rotational=True)
        if node is not None:
            renderer.add(node)
            return renderer
        if self._has_layers():
            points, faces = self._layer_geometry(renderer, rotational=True)
            renderer.add(_polyhedron(renderer.model, points.tolist(), faces.tolist()))
            return renderer
        rings = self.path._contours(self.select_path_attrs(renderer))
        if not rings:
            return renderer.add(renderer.model.Union())
        min_x = min(np.min(ring[:, 0]) for ring in rings)
        max_x = max(np.max(ring[:, 0]) for ring in rings)
        if min_x < 0 < max_x:
            raise ValueError("Cannot extrude a shape that spans the Y axis.")
        rotations, transforms = self.generate_transforms(renderer)
        if not rotations:
            return renderer.add(renderer.model.Union())
        loop = abs(rotations) == 1
        # make_loop closes the seam. Do not sweep the starting layer twice.
        if loop:
            transforms = transforms[:-1]
        # The angular tangent reverses on the other side of the axis.
        direction = (rotations < 0) != (min_x < 0)
        renderer.add(_swept_model(renderer.model, rings, transforms, direction, loop))
        return renderer

    def to_3d_from_2d(self, vec_2d, angle: float | l.Angle=0.):
        angle = l.angle(angle)
        return angle.rotZ * l.ROTX_90 * l.GVector([vec_2d[0], vec_2d[1], 0])
    
    def _z_radians_scale_align(self, rel_h, twist_vector):
        xelipse_max = self.scale[0] * rel_h + (1 - rel_h)
        yelipse_max = self.scale[1] * rel_h + (1 - rel_h)
        eliplse_angle = np.arctan2(xelipse_max * twist_vector.y, yelipse_max * twist_vector.x)
        circle_angle = np.arctan2(twist_vector.y, twist_vector.x)
        return eliplse_angle - circle_angle

    def _rotated_frame(self, point, tangent, drift, angle, da, winding):
        radians = np.deg2rad(angle)
        c, s = np.cos(radians), np.sin(radians)
        radial = np.array([c, s, 0])
        up = np.array([0, 0, 1])
        origin = point[0] * radial + point[1] * up
        du = tangent[0] * radial + tangent[1] * up
        dv = drift[0] * radial + drift[1] * up + point[0] * np.deg2rad(da) * np.array([-s, c, 0])
        return _surface_axes(origin, du, dv, -winding * self.angle * point[0])

    @core.anchor('Anchor to the path edge projected to surface.')
    def edge(self,
             path_node_name: Any,
             t: float=0, 
             angle: l.Angle | float=0,
             ex_end: bool=False,
             linear_compat: bool=False,
             apply_offset: bool=True,
             *, profile: tuple[Any, float] | None = None, r: float | None = None) -> l.GMatrix:
        '''Anchors to the edge projected to the surface of the rotated extrusion.
        Args:
            r: Factory layer parameter in [0, 1].
            profile: Select (profile segment name, t) for an outward surface frame
                instead of specifying a sweep position.
            path_node_name: The path node name to attach to.
            t: 0 to 1 being the beginning and end of the segment. Numbers out of 0-1
               range will depart the path linearly.
            angle: The angle along the rotated extrusion.
            ex_end: If True, then the anchor will be at the end of the extrusion.
            apply_offset: If True and the Path has an offset, then the offset will be
                    applied to the position. This provides an easy way to align
                    the anchor to the base Path of the extrusion.
        '''
        angle: l.Angle = l.angle(angle)
        if isinstance(self.path, PathFactory):
            if (r is not None and ex_end) or linear_compat:
                raise ValueError("Use r alone to select the factory layer")
            position = self.angle - angle.degrees() if ex_end else angle.degrees()
            return self._rotated_frame(*self._factory_parameters(
                path_node_name, t, r, position, profile, apply_offset))
        if r is not None:
            raise ValueError("r requires a PathFactory")
        op: OpBase | None = None
        if isinstance(path_node_name, OpBase):
            op = path_node_name
        elif path_node_name in self.path.name_map:
            op = self.path.name_map.get(path_node_name)
        if op is None:
            raise PathElelementNotFound(f'Could not find {path_node_name}')
        if profile is not None:
            if angle.degrees() or ex_end or linear_compat or not apply_offset:
                raise ValueError("Use profile alone to select the sweep position")
            return self._rotated_frame(*self._surface_parameters(op, t, profile))
        from ._path_extrusion import anchor_frame

        frame = anchor_frame(self.path, op, t, distance=op.get_offset() if apply_offset else 0.)
        if frame is None:
            normal, pos = op.normal2d(t), op.position(t, apply_offset=apply_offset)
        else:
            pos, tangent, _, _ = frame
            # Ordinary rotational anchors use the construction-left normal.
            normal = np.array([-tangent[1], tangent[0]])
        if ex_end:
            self_angle = l.angle(self.angle)
            ref_angle = self_angle - angle
        else:
            ref_angle = angle
        if self.profile is not None and apply_offset:
            position = self.angle - angle.degrees() if ex_end else angle.degrees()
            pos, _, _ = self._profile_position(op, t, position)
        if linear_compat:
            return (ref_angle.rotZ
                     * l.ROTX_90  # Projection from 2D Path to 3D space
                     * l.translate([pos[0], pos[1], 0])
                     * l.ROTY_90  
                     * l.rotXSinCos(normal[1], -normal[0])
                     * l.ROTZ_90)
            
        return (ref_angle.rotZ
                     * l.ROTX_90  # Projection from 2D Path to 3D space
                     * l.translate([pos[0], pos[1], 0])
                     * l.ROTY_90  
                     * l.rotXSinCos(normal[1], -normal[0]))
        
    @core.anchor('Anchor to the path edge projected to surface by path op index.')
    def path_op(self, 
                path_op_index: int =1, 
                t: float=0, 
                angle: l.Angle | float=0.0, 
                ex_end: bool=False,
                linear_compat: bool=False,
                apply_offset: bool=True) -> l.GMatrix:
        '''Anchors to the edge projected to the surface of the rotated extrusion.
        Args:
            path_op_index: The index of the path op to anchor to.
            t: 0 to 1 being the beginning and end of the segment. Numbers out of 0-1
               range will depart the path linearly.
            angle: The angle along the rotated extrusion.
            apply_offset: If True and the Path has an offset, then the offset will be
                    applied to the position. This provides an easy way to align
                    the anchor to the base Path of the extrusion.
        '''
        if isinstance(self.path, PathFactory):
            raise ValueError("Use a named factory segment instead of a path index")
        return self.edge(
            path_node_name=self.path.ops[path_op_index],
            t=t, 
            angle=angle, 
            ex_end=ex_end,
            linear_compat=linear_compat,
            apply_offset=apply_offset)
        
    @core.anchor('Centre of the extrusion arc.')
    def centre(self):
        return l.IDENTITY
    
    @core.anchor('Centre of segment.')
    def centre_of(self, segment_name: Any, t: float=0, angle: l.Angle | float=0, normal_segment: Any=None) -> l.GMatrix:
        '''Returns a transformation to the centre of the given segment (arc) with the
        direction aligned to the coordinate system.'''

        if isinstance(self.path, PathFactory):
            raise ValueError("Factory layers support named edge and azimuth anchors")
        centre_2d = self.path.get_centre_of(segment_name)
        if centre_2d is None:
            raise UnknownOperationException(f'Segment has no "centre" property: {segment_name}')
        
        op = self.path.name_map.get(normal_segment if normal_segment else segment_name)
        if not op:
            raise UnknownOperationException(f'Could not find normal segment name "{normal_segment}"')
        normal = op.normal2d(t)
        angle = l.angle(angle)
        return (angle.rotZ
                * l.ROTX_90  # Projection from 2D Path to 3D space
                * l.translate([centre_2d[0], centre_2d[1], 0])
                * l.rotZSinCos(-normal[1], -normal[0]))
        
    @core.anchor('Azimuth to segment start.')
    def azimuth(self, segment_name, az_angle: Union[float, l.Angle]=0,  t_index: int=0,
                t_end: bool=False, angle: float | l.Angle=0, 
                t_range: Tuple[float, float]=(0.0, 1.0), apply_offset=True,
                *, r: float | None = None) -> l.GMatrix:
        '''Returns a transformation to the point on the given curve segment (cubic, quadratic, 
        or arc) where the normal forms the specified azimuth from the start of the given t_range.
        This allows anchors to be located by angle along the curve segment.'''
        
        if isinstance(self.path, PathFactory):
            r = self._factory_r(r, l.angle(angle).degrees())
            angle = 0
        azimuth_t = self._anchor_azimuth(r, segment_name, az_angle, t_end, t_range)

        if not azimuth_t or len(azimuth_t) < t_index + 1:
            params_str = f'az_angle={az_angle} t_index={t_index} t_end={t_end} t_range={t_range}'
            if azimuth_t:
                # Requesting the second root but it's not there.
                raise AzimuthNotPossibleOnSegment(
                    f'Requested t_index not available for "{segment_name}" with {params_str}')
            raise AzimuthNotPossibleOnSegment(
                f'Azimuth not possible for segment "{segment_name}" with {params_str}')
            
        t = azimuth_t[t_index]
        return self.edge(segment_name, t, angle, apply_offset=apply_offset, r=r)
        

# Uncomment the line below to default to writing OpenSCAD files
# when anchorscad_main is run with no --write or --no-write options.
MAIN_DEFAULT=core.ModuleDefault(all=2, write_stl_mesh_files=False)

if __name__ == "__main__":
    #test()
    core.anchorscad_main(False)
    
