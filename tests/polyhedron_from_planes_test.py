'''Tests for polyhedron_from_planes.'''

from __future__ import annotations

import unittest

import anchorscad_lib.linear as l
import numpy as np
from anchorscad.core import Box, Cone, Sphere

from anchorscad.polyhedron_from_planes import (
    DEFAULT_EPSILON,
    EmptyPolyhedron,
    InvalidPolyhedron,
    UnboundedPolyhedron,
    face_to_cut_plane,
    polyhedron_from_planes,
)
from tests.polyhedron_test_utils import (
    assert_mesh_invariants,
    assert_vertices_near,
    box_cut_planes,
    hexagonal_prism_cut_planes,
    hexagonal_prism_vertices,
    octahedron_cut_planes,
    cube_planes_from_sphere,
    cube_vertices_from_sphere,
    octahedron_vertices,
    regular_tetrahedron_vertices,
    tetrahedron_cone_cut_planes,
)

try:
    import manifold3d as m3d
except ImportError:
    m3d = None


class PolyhedronFromPlanesTest(unittest.TestCase):

    def test_face_to_cut_plane_uses_negative_z_inside(self):
        box = Box([2.0, 2.0, 2.0])
        cut_plane = face_to_cut_plane(box.face_centre('front'), z_outward=True)
        inside = l.GMatrix(l.translate([1.0, 0.5, 1.0]))
        outside = l.GMatrix(l.translate([1.0, -0.5, 1.0]))
        self.assertLess(
            l.distance_between_point_plane(inside, cut_plane), 0.0)
        self.assertGreater(
            l.distance_between_point_plane(outside, cut_plane), 0.0)

    def test_box_from_box_face_anchors(self):
        planes = box_cut_planes([2.0, 2.0, 2.0])
        result = polyhedron_from_planes(planes, validate=True)
        expected = np.array([
            [0.0, 0.0, 0.0],
            [2.0, 0.0, 0.0],
            [2.0, 2.0, 0.0],
            [0.0, 2.0, 0.0],
            [0.0, 0.0, 2.0],
            [2.0, 0.0, 2.0],
            [2.0, 2.0, 2.0],
            [0.0, 2.0, 2.0],
        ], dtype=float)
        self.assertEqual(len(result.vertices), 8)
        self.assertEqual(len(result.faces), 6)
        self.assertEqual(result.active_plane_indices, (0, 1, 2, 3, 4, 5))
        self.assertEqual(result.inactive_plane_indices, ())
        assert_vertices_near(self, result.vertices, expected)
        assert_mesh_invariants(self, result, planes)

    def test_tetrahedron_from_cone_base_anchors(self):
        planes = tetrahedron_cone_cut_planes()
        result = polyhedron_from_planes(planes, validate=True)
        expected = regular_tetrahedron_vertices()
        self.assertEqual(len(result.vertices), 4)
        self.assertEqual(len(result.faces), 4)
        self.assertEqual(result.active_plane_indices, (0, 1, 2, 3))
        self.assertEqual(result.inactive_plane_indices, ())
        assert_vertices_near(self, result.vertices, expected, epsilon=1e-5)
        assert_mesh_invariants(self, result, planes)

    def test_octahedron_from_analytic_planes(self):
        scale = 2.0
        planes = octahedron_cut_planes(scale)
        result = polyhedron_from_planes(planes, validate=True)
        self.assertEqual(len(result.vertices), 6)
        self.assertEqual(len(result.faces), 8)
        assert_vertices_near(self, result.vertices, octahedron_vertices(scale))
        assert_mesh_invariants(self, result, planes)

    def test_cube_from_sphere_surface_anchors(self):
        r = 2.0
        planes = cube_planes_from_sphere(r=r)
        result = polyhedron_from_planes(planes, validate=False)
        self.assertEqual(len(planes), 6)
        self.assertEqual(len(result.vertices), 8)
        self.assertEqual(len(result.faces), 6)
        assert_vertices_near(
            self, result.vertices, cube_vertices_from_sphere(r=r), epsilon=1e-5)
        assert_mesh_invariants(self, result, planes)

    def test_hexagonal_prism_from_cylinder_anchors(self):
        h = 4.0
        r = 2.0
        planes = hexagonal_prism_cut_planes(h=h, r=r)
        result = polyhedron_from_planes(planes, validate=False)
        self.assertEqual(len(planes), 8)
        self.assertEqual(len(result.vertices), 12)
        self.assertEqual(len(result.faces), 8)
        assert_vertices_near(
            self, result.vertices, hexagonal_prism_vertices(h=h, r=r), epsilon=1e-5)
        assert_mesh_invariants(self, result, planes)

    def test_cone_base_anchor_plane_orientation(self):
        cone = Cone(h=10.0, r_base=3.0, r_top=0.0)
        cut_plane = face_to_cut_plane(cone.base(), z_outward=True)
        on_base = l.GMatrix(l.translate([1.0, 0.0, 0.0]))
        above_base = l.GMatrix(l.translate([1.0, 0.0, 0.5]))
        below_base = l.GMatrix(l.translate([1.0, 0.0, -0.5]))
        self.assertAlmostEqual(
            l.distance_between_point_plane(on_base, cut_plane), 0.0, places=6)
        self.assertLess(
            l.distance_between_point_plane(above_base, cut_plane), 0.0)
        self.assertGreater(
            l.distance_between_point_plane(below_base, cut_plane), 0.0)

    def test_sphere_surface_anchor_plane_orientation(self):
        sphere = Sphere(r=5.0)
        cut_plane = face_to_cut_plane(sphere.surface((0, 0, 0)), z_outward=True)
        outside = l.GMatrix(l.translate([6.0, 0.0, 0.0]))
        inside = l.GMatrix(l.translate([4.0, 0.0, 0.0]))
        self.assertGreater(
            l.distance_between_point_plane(outside, cut_plane), 0.0)
        self.assertLess(
            l.distance_between_point_plane(inside, cut_plane), 0.0)

    def test_redundant_outer_plane_is_inactive(self):
        planes = list(box_cut_planes([2.0, 2.0, 2.0]))
        outer_front = planes[0] * l.translate([0.0, -5.0, 0.0])
        planes.append(outer_front)
        result = polyhedron_from_planes(planes, validate=True)
        self.assertIn(6, result.inactive_plane_indices)
        self.assertEqual(len(result.vertices), 8)

    def test_coplanar_duplicate_plane_is_inactive(self):
        planes = list(box_cut_planes([2.0, 2.0, 2.0]))
        planes.append(planes[0])
        result = polyhedron_from_planes(planes, validate=True)
        self.assertIn(6, result.inactive_plane_indices)
        self.assertEqual(len(result.vertices), 8)

    def test_conflicting_planes_raise_empty(self):
        planes = [plane * l.ROTX_180 for plane in box_cut_planes([2.0, 2.0, 2.0])]
        with self.assertRaises(EmptyPolyhedron):
            polyhedron_from_planes(planes)

    def test_too_few_planes_raise_unbounded(self):
        planes = box_cut_planes([2.0, 2.0, 2.0])[:3]
        with self.assertRaises(UnboundedPolyhedron):
            polyhedron_from_planes(planes)

    def test_wedge_from_box_and_angled_plane(self):
        planes = list(box_cut_planes([4.0, 4.0, 4.0]))
        cut = face_to_cut_plane(
            l.GMatrix(l.translate([2.0, 0.0, 2.0]))
            * l.rotY(l.angle(30)),
            z_outward=True,
        )
        planes.append(cut)
        result = polyhedron_from_planes(planes, validate=False)
        self.assertEqual(len(planes), 7)
        self.assertEqual(result.active_plane_indices, (0, 1, 2, 3, 4, 6))
        self.assertIn(5, result.inactive_plane_indices)
        self.assertGreater(len(result.vertices), 4)
        assert_mesh_invariants(self, result, planes)

    def test_tetrahedron_cone_anchors_match_known_volume(self):
        planes = tetrahedron_cone_cut_planes()
        result = polyhedron_from_planes(planes, validate=True)
        edge = np.linalg.norm(
            regular_tetrahedron_vertices()[0] - regular_tetrahedron_vertices()[1])
        expected_volume = edge ** 3 / (6.0 * np.sqrt(2.0))
        actual_volume = _polyhedron_volume(result.vertices, result.faces)
        self.assertAlmostEqual(actual_volume, expected_volume, delta=1e-3)


@unittest.skipUnless(m3d is not None, 'manifold3d not installed')
class PolyhedronFromPlanesM3dTest(unittest.TestCase):

    def test_m3d_cube_mesh_yields_six_planes(self):
        cube = m3d.Manifold.cube([2.0, 2.0, 2.0])
        mesh = cube.to_mesh()
        planes = _planes_from_mesh(mesh)
        self.assertEqual(len(planes), 6)


def _polyhedron_volume(vertices: np.ndarray, faces) -> float:
    volume = 0.0
    for face in faces:
        v0 = vertices[face[0]]
        for i in range(1, len(face) - 1):
            v1 = vertices[face[i]]
            v2 = vertices[face[i + 1]]
            volume += np.dot(v0, np.cross(v1, v2)) / 6.0
    return abs(volume)


def _triangle_plane(
        vertices: np.ndarray,
        tri: np.ndarray,
        mesh_centroid: np.ndarray,
        epsilon: float = DEFAULT_EPSILON) -> l.GMatrix:
    p0, p1, p2 = vertices[tri]
    normal = np.cross(p1 - p0, p2 - p0)
    length = np.linalg.norm(normal)
    if length <= epsilon:
        raise InvalidPolyhedron('Degenerate triangle in mesh.')
    normal = normal / length
    centroid = (p0 + p1 + p2) / 3.0
    if np.dot(normal, mesh_centroid - centroid) > 0.0:
        normal = -normal
    outward = l.rot_to_V(l.Z_AXIS, l.GVector(normal.tolist()))
    return face_to_cut_plane(
        l.GMatrix(l.translate(centroid.tolist())) * outward,
        z_outward=True,
    )


def _merge_mesh_planes(
        planes: list[l.GMatrix],
        mesh_centroid: np.ndarray,
        epsilon: float = DEFAULT_EPSILON) -> list[l.GMatrix]:
    from anchorscad.polyhedron_from_planes import _coplanar_relation

    merged: list[l.GMatrix] = []
    for plane in planes:
        if any(
                _coplanar_relation(existing, plane, epsilon) == 'duplicate'
                for existing in merged):
            continue
        merged.append(plane)
    return merged


def _planes_from_mesh(mesh) -> tuple[l.GMatrix, ...]:
    vertices = np.array(mesh.vert_properties, dtype=float)
    mesh_centroid = vertices.mean(axis=0)
    planes: list[l.GMatrix] = []
    for tri in mesh.tri_verts:
        planes.append(_triangle_plane(vertices, tri, mesh_centroid))
    return tuple(_merge_mesh_planes(planes, mesh_centroid))


if __name__ == '__main__':
    unittest.main()
