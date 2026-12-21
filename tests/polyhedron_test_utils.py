'''Test helpers for polyhedron_from_planes.'''

from __future__ import annotations

import itertools

import anchorscad_lib.linear as l
import numpy as np
from anchorscad.core import Box, Cone, Cylinder, Sphere

from anchorscad.polyhedron_from_planes import face_to_cut_plane


def box_cut_planes(size, centre=(0.0, 0.0, 0.0)) -> tuple[l.GMatrix, ...]:
    '''Return six cut planes from a Box using face_centre anchors.'''
    box = Box(size)
    post = l.translate(centre)
    return tuple(
        face_to_cut_plane(post * box.face_centre(face), z_outward=True)
        for face in ('front', 'back', 'left', 'right', 'base', 'top')
    )


def regular_tetrahedron_vertices() -> np.ndarray:
    '''Regular tetrahedron with centroid at the origin.'''
    return np.array([
        [1.0, 1.0, 1.0],
        [1.0, -1.0, -1.0],
        [-1.0, 1.0, -1.0],
        [-1.0, -1.0, 1.0],
    ], dtype=float)


def regular_tetrahedron_faces() -> tuple[tuple[int, int, int], ...]:
    return (
        (0, 1, 2),
        (0, 1, 3),
        (0, 2, 3),
        (1, 2, 3),
    )


def _face_geometry(
        vertices: np.ndarray,
        face: tuple[int, int, int]) -> tuple[np.ndarray, np.ndarray]:
    v0, v1, v2 = vertices[list(face)]
    centroid = (v0 + v1 + v2) / 3.0
    normal = np.cross(v1 - v0, v2 - v0)
    normal = normal / np.linalg.norm(normal)
    if np.dot(normal, centroid) < 0.0:
        normal = -normal
    return centroid, normal


def tetrahedron_cone_cut_planes(
        cone_h: float = 10.0,
        cone_r: float = 4.0) -> tuple[l.GMatrix, ...]:
    '''Build four cut planes from Cone base anchors, one per tetrahedron face.'''
    vertices = regular_tetrahedron_vertices()
    planes = []
    for face in regular_tetrahedron_faces():
        centroid, outward = _face_geometry(vertices, face)
        orient = l.rot_to_V(l.Z_AXIS, l.GVector(outward.tolist()))
        cone = Cone(h=cone_h, r_base=cone_r, r_top=0.0, fn=6)
        post = l.translate(centroid.tolist()) * orient
        planes.append(face_to_cut_plane(post * cone.base()))
    return tuple(planes)


def octahedron_cut_planes(scale: float = 1.0) -> tuple[l.GMatrix, ...]:
    '''Eight planes for a regular octahedron centred at the origin.'''
    planes = []
    for signs in itertools.product((1, -1), repeat=3):
        sx, sy, sz = signs
        normal = np.array([sx, sy, sz], dtype=float)
        unit = normal / np.linalg.norm(normal)
        point = np.zeros(3)
        for i, s in enumerate((sx, sy, sz)):
            if s > 0:
                point[i] = scale
                break
        else:
            point[0] = -scale
        orient = l.rot_to_V(l.Z_AXIS, l.GVector(unit.tolist()))
        planes.append(face_to_cut_plane(
            l.GMatrix(l.translate(point.tolist())) * orient,
            z_outward=True,
        ))
    return tuple(planes)


def octahedron_vertices(scale: float = 1.0) -> np.ndarray:
    return np.array([
        [scale, 0.0, 0.0],
        [-scale, 0.0, 0.0],
        [0.0, scale, 0.0],
        [0.0, -scale, 0.0],
        [0.0, 0.0, scale],
        [0.0, 0.0, -scale],
    ], dtype=float)


def cube_planes_from_sphere(r: float = 1.0) -> tuple[l.GMatrix, ...]:
    '''Six tangent planes from Sphere surface anchors at the axis points.

    Axis tangent planes bound a cube with half-edge *r*, not an octahedron.
    '''
    sphere = Sphere(r=r)
    axis_angles = (
        (0, 0, 0),
        (180, 0, 0),
        (90, 0, 0),
        (-90, 0, 0),
        (0, 0, -90),
        (0, 0, 90),
    )
    return tuple(
        face_to_cut_plane(sphere.surface(angles), z_outward=True)
        for angles in axis_angles
    )


def cube_vertices_from_sphere(r: float = 1.0) -> np.ndarray:
    '''Vertices of the cube bounded by :func:`cube_planes_from_sphere`.'''
    return np.array([
        [sx * r, sy * r, sz * r]
        for sx in (1, -1)
        for sy in (1, -1)
        for sz in (1, -1)
    ], dtype=float)


def hexagonal_prism_cut_planes(
        h: float = 4.0,
        r: float = 2.0,
        sides: int = 6) -> tuple[l.GMatrix, ...]:
    '''Base, top, and side planes for a regular prism.

    Caps come from Cylinder anchors; flat side planes are built from face
    geometry because rim surface anchors are radial at vertices.
    '''
    cyl = Cylinder(h=h, r=r, fn=sides)
    planes = [
        face_to_cut_plane(cyl.base(), z_outward=True),
        face_to_cut_plane(cyl.top(), z_outward=True),
    ]
    inradius = r * np.cos(np.pi / sides)
    for i in range(sides):
        angle = np.pi / sides + 2.0 * np.pi * i / sides
        normal = np.array([np.cos(angle), np.sin(angle), 0.0])
        point = normal * inradius
        orient = l.rot_to_V(l.Z_AXIS, l.GVector(normal.tolist()))
        planes.append(face_to_cut_plane(
            l.GMatrix(l.translate(point.tolist())) * orient,
            z_outward=True,
        ))
    return tuple(planes)


def hexagonal_prism_vertices(h: float = 4.0, r: float = 2.0, sides: int = 6) -> np.ndarray:
    angles = [2.0 * np.pi * i / sides for i in range(sides)]
    bottom = [
        [r * np.cos(a), r * np.sin(a), 0.0]
        for a in angles
    ]
    top = [
        [r * np.cos(a), r * np.sin(a), h]
        for a in angles
    ]
    return np.array(bottom + top, dtype=float)


def assert_vertices_near(
        testcase,
        actual: np.ndarray,
        expected: np.ndarray,
        epsilon: float = 1e-6) -> None:
    testcase.assertEqual(len(actual), len(expected))
    unmatched = [np.asarray(vertex, dtype=float) for vertex in actual]
    for want in expected:
        want = np.asarray(want, dtype=float)
        match_index = None
        for index, got in enumerate(unmatched):
            if np.allclose(got, want, atol=epsilon, rtol=0.0):
                match_index = index
                break
        testcase.assertIsNotNone(
            match_index,
            f'Expected vertex {want.tolist()} not found in {actual!r}.')
        del unmatched[match_index]


def assert_mesh_invariants(testcase, result, planes, epsilon: float = 1e-9) -> None:
    testcase.assertGreaterEqual(len(result.vertices), 4)
    testcase.assertGreaterEqual(len(result.faces), 4)
    testcase.assertGreater(len(result.active_plane_indices), 0)
    for vertex in result.vertices:
        for index in result.active_plane_indices:
            distance = l.distance_between_point_plane(
                l.GMatrix(l.translate(vertex.tolist())),
                planes[index],
            )
            testcase.assertLessEqual(distance, epsilon)
