"""Regression checks for models now supplied by Core alone."""
import pytest


def test_board_hole_extends_through_board():
    from anchorscad_models.cases.outline_tools import DELTA, OutlineHoleSpec

    spec = OutlineHoleSpec(1.5, 3, None)
    assert spec.mount_hole(5, {}).h == pytest.approx(10 + DELTA)


def test_pi_base_screws_are_optional_and_match_all_four_supports():
    from anchorscad_models.cases.rpi.rpi5 import RaspberryPi5Case, RaspberryPi5WithSSD

    assert not RaspberryPi5Case.example()[1].base_mount_screw_hole
    _, case = RaspberryPi5WithSSD.example()
    assert case.base_mount_screw_hole
    assert case.base_screw_hole_size_name == "M2.5"
    for i in range(4):
        support = case.maker.at(("support", i), "base").get_translation()
        top = case.maker.at(("base_screw_hole", i), "top").get_translation()
        assert top.x == pytest.approx(support.x)
        assert top.y == pytest.approx(support.y)
        assert top.z == pytest.approx(support.z + 0.3)


@pytest.mark.parametrize("through", [6, 10])
def test_tapped_and_through_screw(through):
    import anchorscad as ad
    from anchorscad_models.screws.CountersunkScrew import CountersunkScrew
    from anchorscad_models.screws.dims import SHAFT_MAP, HEAD_MAP
    from pythonopenscad.m3dapi import M3dRenderer

    assert SHAFT_MAP["M2.5"].thru_d == 2.7
    assert HEAD_MAP["9g"].head_top_d == 9.5
    assert HEAD_MAP["9g-a"].head_top_d == 11.5
    screw = CountersunkScrew(10, through, "9g-a", as_solid=True, fn=32)
    maker = screw.solid("screw").at("top")
    assert screw.at("top").get_translation().z == pytest.approx(-10)
    assert screw.at("tap_shaft", "base").get_translation().z == pytest.approx(0)
    volumes = []
    for poly in (False, True):
        attrs = ad.ModelAttributes(material=ad.DEFAULT_EXAMPLE_MATERIAL, use_polyhedrons=poly)
        shape, = ad.render(maker, initial_attrs=attrs).parts.values()
        mesh = shape.renderObj(M3dRenderer()).get_solid_manifold()
        assert mesh.volume() > 0
        volumes.append(mesh.volume())
    assert volumes[0] == pytest.approx(volumes[1])


def test_examples_retained_from_both_distributions():
    from anchorscad_models.components.switches.toggle import RockerSwitchKCD3CaseLowProfile
    from anchorscad_models.gridfinity.simple_grid_box import SimpleGridBox
    from anchorscad_models.homewares.curtain_end import CurtainEndCap

    assert "ice_cubes" in SimpleGridBox.examples()
    assert "large" in RockerSwitchKCD3CaseLowProfile.examples()
    assert CurtainEndCap.example("preview")[1].fn == 64
    assert CurtainEndCap.example()[1].fn == 128


@pytest.mark.parametrize("model, expected", [
    ("LegExtension", {"default": 86150.99}),
    ("BanisterBracket", {"left": 96900.60, "right": 66503.60}),
])
def test_original_screw_direction_in_core_models(model, expected):
    """Reversing the screw axis still gives valid solids, but changes the cuts."""
    import anchorscad as ad
    from anchorscad_models.homewares.banister_bracket import BanisterBracket
    from anchorscad_models.homewares.leg_extension import LegExtension
    from pythonopenscad.m3dapi import M3dRenderer

    cls = {"LegExtension": LegExtension, "BanisterBracket": BanisterBracket}[model]
    attrs = ad.ModelAttributes(material=ad.DEFAULT_EXAMPLE_MATERIAL)
    parts = ad.render(cls.example()[0], initial_attrs=attrs).parts
    for name, volume in expected.items():
        shape = parts[name, "physical"]
        solid = shape.renderObj(M3dRenderer()).get_solid_manifold()
        assert solid.volume() == pytest.approx(volume, rel=1e-4)
