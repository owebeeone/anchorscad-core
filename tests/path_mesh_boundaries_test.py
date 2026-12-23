"""Cyclic feature correspondences on pairs of differently sampled rings."""

import numpy as np
import pytest

from anchorscad.path_mesh import tesselate_between_paths


def ring(n, phase=0):
    theta = 2 * np.pi * np.arange(n) / n + phase
    return np.column_stack((np.cos(theta), np.sin(theta)))


@pytest.mark.parametrize("offsets", [(0, 19), (20, 0)])
@pytest.mark.parametrize(
    "pairs",
    [
        [(2, 14), (15, 15)],  # Thirteen edges opposite just one.
        [(3, 8), (7, 16), (17, 4)],
        [(1, 13)],
    ],
)
def test_constrained_strip(pairs, offsets):
    a, b = offsets
    faces = tesselate_between_paths(ring(19), a, ring(20, 0.6), b, boundaries=pairs)
    assert len(faces) == 39
    edges = {(i, j) for tri in faces for i, j in zip(tri, tri[1:] + tri[:1])}
    assert len(edges) == 3 * len(faces)
    for i, j in pairs:
        assert (a + i, b + j) in edges and (b + j, a + i) in edges
    for i in range(19):
        assert (a + i, a + (i + 1) % 19) in edges
    for j in range(20):
        assert (b + (j + 1) % 20, b + j) in edges


@pytest.mark.parametrize(
    "pairs",
    [
        [(0, 0), (1, 0)],
        [(0, 0), (0, 1)],
        [(0, 0), (1, 2), (2, 1)],
        [(-1, 0)],
        [(0, 5)],
        [(0, 1.5)],
    ],
)
def test_bad_boundaries(pairs):
    with pytest.raises(ValueError):
        tesselate_between_paths(ring(4), 0, ring(5), 4, boundaries=pairs)
