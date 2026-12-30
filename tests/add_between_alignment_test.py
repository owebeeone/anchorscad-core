"""Check add_between roll and span numerically, independent of SCAD formatting."""

import numpy as np
import pytest

import anchorscad as ad
import anchorscad_lib.linear as l


@pytest.mark.parametrize("normal", [l.X_AXIS, l.Z_AXIS, -l.Z_AXIS, l.Y_AXIS])
def test_add_between_vertical_plane_alignment(normal):
    maker = ad.Cone(h=10, r_base=2).solid("reference").at("base")
    options = {} if normal == l.X_AXIS else {"align_plane": normal}
    maker.add_between(
        ad.at_spec("reference", "top"), ad.at_spec("reference", "base"),
        ad.lazy_shape(ad.Cone, "h", other_args=ad.args(r_base=1)).solid("link"),
        ad.at_spec("top"), ad.at_spec("base"), **options)
    for name in ("top", "base"):
        np.testing.assert_allclose(maker.at("link", name).get_translation().A,
                                   maker.at("reference", name).get_translation().A, atol=1e-12)
    axis = maker.at("link", "top").get_rotation() * l.X_AXIS
    plane = maker.at("reference", "top").get_rotation() * normal
    assert axis.dot3D(plane) == pytest.approx(0, abs=1e-12)
    if normal != l.X_AXIS:
        unrolled = l.rot_to_V(l.Z_AXIS, -l.Z_AXIS) * l.X_AXIS
        np.testing.assert_allclose(axis.A, unrolled.A, atol=1e-12)


@pytest.mark.parametrize("reverse_targets", [False, True])
@pytest.mark.parametrize("reverse_shape", [False, True])
@pytest.mark.parametrize("normal", [None, l.X_AXIS])
def test_named_endpoints_with_rotated_and_offset_anchors(reverse_targets, reverse_shape, normal):
    source = ad.Box([8, 9, 10]).solid("box").at("centre")
    targets = [ad.at_spec("box", "centre", post=transform) for transform in (
        l.translate([3, 4, 7]) * l.rotY(40), l.translate([7, -2, 4]) * l.rotX(25))]
    if reverse_targets:
        targets.reverse()
    names = ["base", "top"] if reverse_shape else ["top", "base"]
    offset = l.tranX(2)
    # Orient the anchor frames differently without changing their points.
    anchors = [ad.at_spec(name, post=offset * rot) for name, rot in
               zip(names, (l.rotY(15), l.rotX(35)))]
    result = ad.Box([1, 1, 1]).solid("destination").at("centre")
    returned = source.add_between(
        *targets, ad.lazy_shape(ad.Cone, "h", other_args=ad.args(r_base=3, r_top=1)).solid("link"),
        *anchors, align_plane=normal, target_maker=result)
    assert returned is result
    assert "link" not in source.entries
    for name, target in zip(names, targets):
        actual = result.at("link", name) * offset
        np.testing.assert_allclose(actual.get_translation().A,
                                   target.apply(source).get_translation().A, atol=1e-12)
    if normal is not None:
        plane = targets[0].apply(source).get_rotation() * normal
        axis = result.at("link", "top").get_rotation() * l.X_AXIS
        assert abs(axis.dot3D(plane)) < 1e-12


def test_override_uses_selected_location_without_reversing_span():
    maker = ad.Cone(h=10, r_base=2).solid("reference").at("base")
    maker.add_between(
        ad.at_spec("reference", "top"), ad.at_spec("reference", "base"),
        ad.lazy_shape(ad.Cone, "h", other_args=ad.args(r_base=2)).solid("link"),
        ad.at_spec("top"), ad.at_spec("base"), shape_add_at=ad.at_spec("centre"))
    np.testing.assert_allclose(maker.at("link", "centre").get_translation().A,
                               maker.at("reference", "top").get_translation().A, atol=1e-12)
    for name in ("reference", "link"):
        delta = maker.at(name, "top").get_translation() - maker.at(name, "base").get_translation()
        np.testing.assert_allclose(delta.A[:3], [0, 0, -10], atol=1e-12)


@pytest.mark.parametrize("coincident", ["shape", "target"])
def test_coincident_endpoints_are_rejected_before_placement(coincident):
    from anchorscad.core import IllegalParameterException

    maker = ad.Cone(h=10, r_base=2).solid("reference").at("base")
    with pytest.raises(IllegalParameterException, match=f"distinct {coincident} points"):
        maker.add_between(
            ad.at_spec("reference", "top"),
            ad.at_spec("reference", "top" if coincident == "target" else "base"),
            ad.lazy_shape(ad.Cone, "h", other_args=ad.args(r_base=2)).solid("link"),
            ad.at_spec("top"), ad.at_spec("top" if coincident == "shape" else "base"))
    assert "link" not in maker.entries
