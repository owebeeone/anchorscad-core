"""Fit checks for the snap together Raspberry Pi Pico case."""
from functools import lru_cache

import anchorscad as ad
import numpy as np
import pytest
from anchorscad_models.cases.pico.pico_case import (
    PicoCase, PicoCaseBase, PicoCaseLid)
from anchorscad_models.cases.pico.pico_outline import PicoBoard, PicoHeaders
from anchorscad_models.fastners.cantilever_snap import CantileverSnapArm
from manifold3d import Manifold
from pythonopenscad.m3dapi import M3dRenderer


def solid(shape):
    attrs = ad.ModelAttributes(material=ad.Material('test'))
    part, = ad.render(shape.solid('shape').at(), initial_attrs=attrs).parts.values()
    return part.renderObj(M3dRenderer()).get_solid_manifold()


@lru_cache
def base():
    return solid(PicoCaseBase())


@lru_cache
def board():
    return solid(PicoBoard())


def overlap(a, b):
    return (a ^ b).volume()


def test_board_matches_datasheet():
    outline = PicoBoard()
    assert board().bounding_box() == pytest.approx((-25.5, -10.5, -1, 26.8, 10.5, 2.8), abs=0.04)
    holes = [outline.at(('mount_hole', i), 'base').get_translation() for i in range(4)]
    assert sorted((h.x, h.y) for h in holes) == [
        pytest.approx(p) for p in ((-23.5, -5.7), (-23.5, 5.7), (23.5, -5.7), (23.5, 5.7))]


def test_board_has_its_pin_holes():
    outline = PicoBoard()
    pins = {n: outline.at(('pin', n), 'base').get_translation() for n in range(1, 44)}
    assert {n: (pins[n].x, pins[n].y) for n in (1, 20, 21, 40, 41, 42, 43)} == {
        1: pytest.approx((24.13, 8.89)), 20: pytest.approx((-24.13, 8.89)),
        21: pytest.approx((-24.13, -8.89)), 40: pytest.approx((24.13, -8.89)),
        41: pytest.approx((-23.9, 2.54)), 42: pytest.approx((-23.9, 0)),
        43: pytest.approx((-23.9, -2.54))}
    # A header pin goes through every hole, and through nothing else.
    pin = Manifold.cylinder(6, 0.45, center=True)
    for p in pins.values():
        assert overlap(pin.translate((p.x, p.y, 0)), board()) == pytest.approx(0, abs=1e-6)
        assert overlap(pin.translate((p.x + 1.27, p.y, 0)), board()) > 0.1


def test_board_sits_in_base_and_clips_hold_it():
    assert overlap(base(), board()) == pytest.approx(0, abs=1e-6)
    assert overlap(base(), board().translate((0, 0, 0.3))) > 0.1


def steepest_overhang(shape, above):
    '''The largest angle from vertical of a face that looks down, higher than above.'''
    mesh = shape.to_mesh()
    corners = mesh.vert_properties[:, :3][mesh.tri_verts]
    corners = corners[corners[:, :, 2].min(axis=1) > above]
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    down = -normals[:, 2] / np.linalg.norm(normals, axis=1)
    return np.degrees(np.arcsin(down.max()))


def test_catches_are_30_degrees_from_horizontal():
    snap = PicoCaseLid().snap_node().arm_path()
    clip = PicoCaseBase().clip_node().arm_path()
    for path in (snap, clip):
        dx, dy = path.get_node('catch').position(1) - path.get_node('catch').position(0)
        assert np.degrees(np.arctan2(abs(dy), abs(dx))) == pytest.approx(30)
    tip = snap.get_node('tip')
    assert tip.position(1)[0] > tip.position(0)[0]


def test_printed_catch_overhangs_from_vertical():
    # The upper part of the board clips is all there is above the board's underside.
    assert steepest_overhang(base(), -0.9) == pytest.approx(60, abs=0.1)
    # The lid prints upside down, so its snaps are at the top.
    for headroom in (4, 6, 20):
        lid = solid(PicoCaseLid(headroom=headroom)).rotate((180, 0, 0))
        assert steepest_overhang(lid, 0.1) == pytest.approx(60, abs=0.1)


@pytest.mark.parametrize('headroom', (4, 6, 20))
def test_lid_fits_the_same_base_at_any_height(headroom):
    shape = PicoCaseLid(headroom=headroom)
    lid = solid(shape)
    assert len(lid.decompose()) == 1
    assert lid.bounding_box()[5] == pytest.approx(headroom + 2)
    assert overlap(lid, base()) == pytest.approx(0, abs=1e-6)
    assert overlap(lid, board()) == pytest.approx(0, abs=1e-6)
    # The hooks stop the lid lifting.
    assert overlap(lid.translate((0, 0, 0.6)), base()) > 1


def test_headers_fit_in_a_deeper_case():
    above, below = solid(PicoHeaders()), solid(PicoHeaders(below=True))
    for headers in (above, below):
        assert len(headers.decompose()) == 3
        assert overlap(headers, board()) == pytest.approx(0, abs=1e-6)
    assert overlap(above, base()) == pytest.approx(0, abs=1e-6)
    assert overlap(above, solid(PicoCaseLid(headroom=8.5))) == pytest.approx(0, abs=1e-6)
    assert overlap(below, solid(PicoCaseBase(underside=8.5))) == pytest.approx(0, abs=1e-6)
    assert overlap(below, solid(PicoCaseLid())) == pytest.approx(0, abs=1e-6)


def test_headers_are_black_and_gold_and_leave_the_case_alone():
    def meshes(case):
        parts = ad.render(case.solid('case').at()).parts
        return {name: part.renderObj(M3dRenderer()).get_solid_manifold()
                for (name, _), part in parts.items()}

    _, case = PicoCase.example('headers_above')
    shown, plain = meshes(case), meshes(PicoCase(headroom=8.5, lift=20))
    colours = {tuple(row) for row in shown['headers'].to_mesh().vert_properties[:, 6:9].round(2)}
    assert sorted(colours) == [pytest.approx((0, 0, 0)), pytest.approx((1, 0.84, 0), abs=0.01)]
    for name in ('base', 'lid', 'board'):
        assert shown[name].volume() == pytest.approx(plain[name].volume(), abs=1e-3)


@pytest.mark.parametrize('shape', (PicoCaseBase(), PicoCaseLid()), ids=('base', 'lid'))
def test_rim_and_hook_slopes_from_vertical(shape):
    mesh = solid(shape).to_mesh()
    corners = mesh.vert_properties[:, :3][mesh.tri_verts]
    normals = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
    size = np.linalg.norm(normals, axis=1)
    angle = np.degrees(np.arcsin(np.abs(normals[:, 2]) / size))
    # Large faces only, to leave out the fillet at the root of the snaps.
    sloped = (size / 2 > 1) & (angle > 1) & (angle < 89)
    # In print orientation the hooks are above the seam and the rim is below it.
    is_lid = isinstance(shape, PicoCaseLid)
    direction = -1 if is_lid else 1
    hook = (direction * corners[:, :, 2]).min(axis=1) > (-0.9 if not is_lid else 0.1)
    catches = sloped & hook & (direction * normals[:, 2] < 0)
    leads = sloped & hook & ~catches
    rim = sloped & ~hook
    assert catches.any() and np.allclose(angle[catches], 60, atol=0.1)
    assert rim.any() and np.allclose(angle[rim], 30, atol=0.1)
    # The lid lead-in is limited by the arm thickness. The clip lead-in stays steep.
    assert leads.any() and angle[leads].max() < (43.3 if is_lid else 30.1)


def test_usb_plug_goes_all_the_way_in():
    # The shell of the plug and its body, with the body touching the socket.
    plug = (Manifold.cube((6, 6.9, 1.9), True).translate((24, 0, 1.4))
            + Manifold.cube((20, 11, 7), True).translate((36.85, 0, 1.4)))
    assert overlap(plug, base()) == pytest.approx(0, abs=1e-6)
    assert overlap(plug, solid(PicoCaseLid())) == pytest.approx(0, abs=1e-6)


def test_snaps_have_room_to_bend_without_overstrain():
    lid, base_shape = PicoCaseLid(), PicoCaseBase()
    arm, clip = lid.snap_node(), base_shape.clip_node()
    assert arm.strain < 0.012
    assert clip.strain < 0.016
    assert lid.side_gap > arm.fit + arm.thickness + arm.engagement
    assert base_shape.side_gap > clip.fit + clip.thickness + clip.overlap


def test_lid_snap_can_be_replaced():
    @ad.shape
    @ad.datatree
    class PlainArm(CantileverSnapArm):
        tag: str='plain'

    @ad.shape
    @ad.datatree
    class OtherLid(PicoCaseLid):
        snap_node: ad.Node=ad.ShapeNode(PlainArm, prefix='snap_')

    @ad.shape
    @ad.datatree
    class OtherCase(PicoCase):
        lid_node: ad.Node=ad.ShapeNode(OtherLid)

    lid = OtherCase(headroom=9, snap_width=7).lid_node()
    assert isinstance(lid.snap_node(), PlainArm)
    assert (lid.snap_node().width, lid.snap_node().roof_height) == (7, 9)
    assert solid(lid).volume() > 0


def test_case_has_three_parts():
    _, case = PicoCase.example('open')
    parts = ad.render(case.solid('case').at()).parts
    assert {name for name, _ in parts} == {'base', 'lid', 'board'}
