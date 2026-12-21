'''
Build a convex polyhedron as the intersection of half-spaces defined by planes.

Each plane is a GMatrix whose XY plane is the boundary; the solid lies on the
-Z side (below the XY plane). +Z is outward.
'''

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence

import anchorscad_lib.linear as l
import numpy as np

DEFAULT_EPSILON = 1e-9


class PolyhedronFromPlanesError(Exception):
    '''Base error for polyhedron_from_planes.'''


class EmptyPolyhedron(PolyhedronFromPlanesError):
    '''Plane constraints have no common interior.'''


class UnboundedPolyhedron(PolyhedronFromPlanesError):
    '''Plane constraints do not enclose a finite volume.'''


class InvalidPolyhedron(PolyhedronFromPlanesError):
    '''A mesh could not be formed from the plane constraints.'''


@dataclass(frozen=True)
class PlanePolyhedron:
    vertices: np.ndarray
    faces: tuple[tuple[int, ...], ...]
    active_plane_indices: tuple[int, ...]
    inactive_plane_indices: tuple[int, ...]


def polyhedron_from_planes(
        planes: Sequence[l.GMatrix],
        *,
        epsilon: float = DEFAULT_EPSILON,
        validate: bool = False) -> PlanePolyhedron:
    '''Return the convex polyhedron inside all plane half-spaces.

    Args:
        planes: Input planes; indices are preserved in the result metadata.
        epsilon: Tolerance for inside/on-plane tests and vertex deduplication.
        validate: If True, run post-build invariant checks.

    Raises:
        EmptyPolyhedron: No common interior.
        UnboundedPolyhedron: No finite enclosed volume.
        InvalidPolyhedron: Vertices exist but faces do not form a closed mesh.
    '''
    if len(planes) < 4:
        raise UnboundedPolyhedron(
            f'At least 4 planes are required, got {len(planes)}.')

    merge_inactive: set[int] = set()
    working: list[tuple[int, l.GMatrix]] = []

    for index, plane in enumerate(planes):
        if index in merge_inactive:
            continue
        merged = False
        for wi, (kept_index, kept_plane) in enumerate(working):
            relation = _coplanar_relation(kept_plane, plane, epsilon)
            if relation == 'duplicate':
                merge_inactive.add(index)
                merged = True
                break
        if not merged:
            working.append((index, plane))

    redundant_inactive: set[int] = set()
    active: list[tuple[int, l.GMatrix]] = []
    vertices: list[np.ndarray] = []
    vertex_keys: dict[tuple[int, int, int], int] = {}

    for plane_index, plane in working:
        if plane_index in merge_inactive:
            continue
        active.append((plane_index, plane))
        _add_vertices_for_plane(
            plane_index, plane, active, vertices, vertex_keys, epsilon)

    active_planes = [plane for _, plane in active]
    vertices[:] = [
        vertex for vertex in vertices
        if _is_inside_all(vertex, active_planes, epsilon)
    ]
    vertex_keys.clear()
    for index, vertex in enumerate(vertices):
        vertex_keys[_vertex_key(vertex, epsilon)] = index

    if not vertices:
        raise EmptyPolyhedron('No vertices satisfy all plane constraints.')

    faces, face_plane_indices = _build_faces(vertices, active, epsilon)
    if not faces:
        raise EmptyPolyhedron('No enclosed volume from the plane constraints.')

    active_plane_indices = tuple(face_plane_indices)
    face_inactive = {
        index for index, _ in active if index not in active_plane_indices}
    inactive_plane_indices = tuple(sorted(merge_inactive | face_inactive | redundant_inactive))

    result = PlanePolyhedron(
        vertices=np.array(vertices, dtype=float),
        faces=faces,
        active_plane_indices=active_plane_indices,
        inactive_plane_indices=inactive_plane_indices,
    )

    if validate:
        _validate_result(result, planes, epsilon)

    return result


def face_to_cut_plane(face_anchor: l.GMatrix, *, z_outward: bool = False) -> l.GMatrix:
    '''Convert a shape anchor to a cut plane (inside=-Z, +Z outward).

    Args:
        face_anchor: Anchor GMatrix for the face plane.
        z_outward: If True, the anchor +Z axis already points outward and is
            used as-is. If False, +Z points inward and is flipped.
    '''
    if z_outward:
        return face_anchor
    return face_anchor * l.ROTX_180


def _coplanar_relation(
        kept: l.GMatrix,
        candidate: l.GMatrix,
        epsilon: float) -> str | None:
    kept_normal = _plane_normal(kept)
    candidate_normal = _plane_normal(candidate)
    alignment = kept_normal.dot3D(candidate_normal)
    if abs(abs(alignment) - 1.0) > epsilon * 10.0:
        return None
    kept_offset = kept_normal.dot3D(kept.get_translation())
    candidate_offset = candidate_normal.dot3D(candidate.get_translation())
    if alignment < 0.0:
        if abs(candidate_offset + kept_offset) <= epsilon:
            return 'duplicate'
        return None
    if abs(candidate_offset - kept_offset) <= epsilon:
        return 'duplicate'
    return None


def _plane_normal(plane: l.GMatrix) -> l.GVector:
    return l.GVector(plane.A.T[2][:3]).N


def _point_matrix(position: np.ndarray) -> l.GMatrix:
    return l.GMatrix(l.translate(position.tolist()))


def _vertex_position(vertex: l.GMatrix) -> np.ndarray:
    return np.array(vertex.get_translation().A[:3], dtype=float)


def _distance_to_plane(position: np.ndarray, plane: l.GMatrix) -> float:
    return l.distance_between_point_plane(_point_matrix(position), plane)


def _is_inside(position: np.ndarray, plane: l.GMatrix, epsilon: float) -> bool:
    return _distance_to_plane(position, plane) <= epsilon


def _all_inside(
        vertices: Sequence[np.ndarray],
        plane: l.GMatrix,
        epsilon: float) -> bool:
    return all(_is_inside(vertex, plane, epsilon) for vertex in vertices)


def _all_outside(
        vertices: Sequence[np.ndarray],
        plane: l.GMatrix,
        epsilon: float) -> bool:
    return all(_distance_to_plane(vertex, plane) > epsilon for vertex in vertices)


def _vertex_key(position: np.ndarray, epsilon: float) -> tuple[int, int, int]:
    scale = 1.0 / epsilon
    return tuple(int(round(coord * scale)) for coord in position)


def _add_vertex(
        position: np.ndarray,
        vertices: list[np.ndarray],
        vertex_keys: dict[tuple[int, int, int], int],
        epsilon: float) -> None:
    key = _vertex_key(position, epsilon)
    if key not in vertex_keys:
        vertex_keys[key] = len(vertices)
        vertices.append(position)


def _add_vertices_for_plane(
        new_index: int,
        new_plane: l.GMatrix,
        active: list[tuple[int, l.GMatrix]],
        vertices: list[np.ndarray],
        vertex_keys: dict[tuple[int, int, int], int],
        epsilon: float) -> None:
    if len(active) < 3:
        return
    active_planes = [plane for _, plane in active]
    new_pos = len(active_planes) - 1
    for ai in range(len(active_planes)):
        for bi in range(ai + 1, len(active_planes)):
            for ci in range(bi + 1, len(active_planes)):
                if new_pos not in (ai, bi, ci):
                    continue
                candidate = _vertex_from_planes(
                    active_planes[ai],
                    active_planes[bi],
                    active_planes[ci],
                )
                if candidate is None:
                    continue
                if not _is_inside_all(candidate, active_planes, epsilon):
                    continue
                _add_vertex(candidate, vertices, vertex_keys, epsilon)


def _vertex_from_planes(
        plane_a: l.GMatrix,
        plane_b: l.GMatrix,
        plane_c: l.GMatrix) -> np.ndarray | None:
    edge = l.plane_intersect(plane_a, plane_b)
    if edge is None:
        return None
    vertex = l.plane_line_intersect(plane_c, edge)
    if vertex is None:
        return None
    return _vertex_position(vertex)


def _is_inside_all(
        position: np.ndarray,
        planes: Sequence[l.GMatrix],
        epsilon: float) -> bool:
    return all(_is_inside(position, plane, epsilon) for plane in planes)


def _build_faces(
        vertices: Sequence[np.ndarray],
        active: Sequence[tuple[int, l.GMatrix]],
        epsilon: float) -> tuple[tuple[tuple[int, ...], ...], tuple[int, ...]]:
    faces: list[tuple[int, ...]] = []
    face_plane_indices: list[int] = []
    for plane_index, plane in active:
        on_plane = [
            index
            for index, vertex in enumerate(vertices)
            if abs(_distance_to_plane(vertex, plane)) <= epsilon
        ]
        if len(on_plane) < 3:
            continue
        face = _order_face_vertices(vertices, on_plane, plane)
        if len(face) >= 3:
            faces.append(face)
            face_plane_indices.append(plane_index)
    return tuple(faces), tuple(face_plane_indices)


def _order_face_vertices(
        vertices: Sequence[np.ndarray],
        indices: Sequence[int],
        plane: l.GMatrix) -> tuple[int, ...]:
    plane_inverse = plane.I
    local_points = []
    for index in indices:
        local = plane_inverse * l.GVector(vertices[index].tolist())
        local_points.append((index, float(local.x), float(local.y)))
    centre_x = sum(point[1] for point in local_points) / len(local_points)
    centre_y = sum(point[2] for point in local_points) / len(local_points)
    local_points.sort(
        key=lambda item: np.arctan2(
            item[2] - centre_y,
            item[1] - centre_x,
        ))
    ordered = tuple(item[0] for item in local_points)
    if len(ordered) >= 3:
        v0 = np.asarray(vertices[ordered[0]], dtype=float)
        v1 = np.asarray(vertices[ordered[1]], dtype=float)
        v2 = np.asarray(vertices[ordered[2]], dtype=float)
        face_normal = np.cross(v1 - v0, v2 - v0)
        plane_outward = np.array(_plane_normal(plane).A[:3], dtype=float)
        if np.dot(face_normal, plane_outward) < 0.0:
            ordered = tuple(reversed(ordered))
    return ordered


def _validate_result(
        result: PlanePolyhedron,
        planes: Sequence[l.GMatrix],
        epsilon: float) -> None:
    active_planes = [planes[index] for index in result.active_plane_indices]
    for vertex in result.vertices:
        if not _is_inside_all(vertex, active_planes, epsilon):
            raise InvalidPolyhedron('Vertex lies outside an active plane.')

    edge_counts: dict[tuple[int, int], int] = {}
    for face in result.faces:
        if len(face) < 3:
            raise InvalidPolyhedron(f'Degenerate face: {face!r}.')
        for i, start in enumerate(face):
            end = face[(i + 1) % len(face)]
            edge = (start, end) if start < end else (end, start)
            edge_counts[edge] = edge_counts.get(edge, 0) + 1

    if edge_counts and any(count != 2 for count in edge_counts.values()):
        raise InvalidPolyhedron('Mesh edges are not manifold.')

    vertex_count = len(result.vertices)
    face_count = len(result.faces)
    edge_count = len(edge_counts)
    euler = vertex_count - edge_count + face_count
    if euler != 2:
        raise InvalidPolyhedron(
            f'Expected closed convex mesh (Euler=2), got {euler}.')
