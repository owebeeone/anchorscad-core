import numpy as np
import pytest
import anchorscad as ad


def default_example():
    args, kwargs = ad.LinearExtrude.EXAMPLE_SHAPE_ARGS
    return ad.LinearExtrude(*args, **kwargs)


def assert_surface(shape, segment, t, h, frame):
    # Independent numerical tangents of the continuous sweep used by generate_transforms.
    def point(u, z):
        p = shape.path.name_map[segment].position(u)
        r = z / shape.h
        scale = 1 + r * (np.asarray(shape.scale) - 1)
        a = np.deg2rad(-r * shape.twist)
        c, s = np.cos(a), np.sin(a)
        return np.r_[scale * (np.array([[c, -s], [s, c]]) @ p), z]

    origin = point(t, h)
    dx = point(t + 1e-5, h) - point(t - 1e-5, h)
    dh = point(t, h + 1e-4) - point(t, h - 1e-4)
    axes = frame.A[:3, :3]
    x, y, z = axes.T
    np.testing.assert_allclose(frame.A[:3, 3], origin, atol=1e-9)
    np.testing.assert_allclose(x, dx / np.linalg.norm(dx), atol=1e-8)
    np.testing.assert_allclose(axes.T @ axes, np.eye(3), atol=1e-10)
    np.testing.assert_allclose(np.cross(x, y), z, atol=1e-10)
    assert abs(z @ dh / np.linalg.norm(dh)) < 1e-8
    assert y[2] > 0


@pytest.mark.parametrize("t,h", [(0.5, 40), (0.2, 0), (0.7, 80), (0.8, 24)])
def test_twisted_curve(t, h):
    shape = default_example()
    frame = shape.edge("curve", t, h, None, True, True, align_twist=True, align_scale=True)
    assert_surface(shape, "curve", t, h, frame)
    np.testing.assert_allclose(shape.path_op(2, t, rh=h/shape.h, align_twist=True,
                                            align_scale=True).A, frame.A, atol=1e-10)


def test_default_unchanged():
    shape = default_example()
    frame = shape.edge("curve", 0.5, 40, None, True, True)
    np.testing.assert_allclose(frame.A[:3, 1], [0, 0, 1], atol=1e-10)
    np.testing.assert_allclose(frame.A[:3, 0], [-0.27831741, 0.96048916, 0], atol=1e-8)


@pytest.mark.parametrize("twist,scale", [(0, (1, 1)), (-90, (1, 1)), (0, (2, 0.3)), (120, (2, 0.4))])
def test_sloping_edge(twist, scale):
    path = ad.PathBuilder().move([1, 2]).line([4, 7], "side").line([1, 7]).line([1, 2]).build()
    shape = ad.LinearExtrude(path, h=10, scale=scale, twist=twist)
    frame = shape.edge("side", 0.3, 3, ex_end=True, align_twist=True, align_scale=True)
    assert_surface(shape, "side", 0.3, 7, frame)


def test_azimuth_alignment_does_not_change_height():
    shape = default_example()
    frame = shape.azimuth("curve", 45, h=16, align_twist=True, align_scale=True)
    t = shape.path.azimuth_t("curve", 45, False, (0., 1.))[0]
    assert_surface(shape, "curve", t, 16, frame)


def test_tilted_model_keeps_x_in_its_own_plane():
    frame = default_example().edge("curve", 0.5, 40, align_twist=True, align_scale=True)
    placement = ad.rotX(50) * ad.rotZ(15)
    world_x = (placement * frame).A[:3, 0]
    assert abs(world_x @ placement.A[:3, 2]) < 1e-10
    assert abs(world_x[2]) > 0.1
