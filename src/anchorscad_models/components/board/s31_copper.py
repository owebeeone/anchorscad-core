"""Adapted from WYRED wyred-3d/src/wyred_3d/copper.py for the ESP32-S31.

Flat sheets cut from many small outlines: the copper, pads and drilled board.

A board has thousands of track pieces, so they are merged in 2D first and added to
AnchorSCAD as one solid for each sheet.
"""

from __future__ import annotations

import math
from typing import Any, Dict, Iterable, Sequence

import anchorscad as ad
import numpy as np
from manifold3d import CrossSection, JoinType, OpType

THICKNESS = 0.035   # mm, ordinary 1 oz copper
COATING = 0.02      # mm, the solder mask over board and copper
PRINT = 0.02        # mm, white printing on top of the coating
ROUND = 16          # sides used for a full circle


def outline(loops: Sequence[Sequence[Sequence[float]]]) -> CrossSection:
    return CrossSection.non_zero([np.asarray(p, dtype=float) for p in loops])


def merge(shapes: Iterable[CrossSection]) -> CrossSection:
    shapes = list(shapes)
    return CrossSection.batch_boolean(shapes, OpType.Add) if shapes else CrossSection()


def track(x0: float, y0: float, x1: float, y1: float, width: float) -> CrossSection:
    """A line with round ends."""
    points, r = [], width / 2
    turn = math.atan2(y1 - y0, x1 - x0)
    for (x, y), start in (((x1, y1), turn - math.pi / 2), ((x0, y0), turn + math.pi / 2)):
        for i in range(ROUND // 2 + 1):
            a = start + math.pi * i / (ROUND // 2)
            points.append((x + r * math.cos(a), y + r * math.sin(a)))
    return outline([points])


def pad(p: Dict[str, Any]) -> CrossSection:
    """A pad's copper: a rectangle with rounded corners, down to a full circle."""
    (w, h), r = p["size"], p["radius"]
    flat = CrossSection.square((max(w - 2 * r, 1e-4), max(h - 2 * r, 1e-4)), True)
    if r > 0:
        flat = flat.offset(r, JoinType.Round, quality=32)
    return flat.rotate(p["angle"]).translate(p["at"])


def drills(scene: Dict[str, Any]) -> CrossSection:
    """Every hole through the board, plated or not."""
    found = [CrossSection.circle(v["drill"] / 2, ROUND).translate(v["at"])
             for v in scene["copper"]["vias"] if v["drill"]]
    found += [CrossSection.circle(h["diameter"] / 2, 48).translate(h["at"])
              for h in scene["holes"]]
    for part in scene["components"].values():
        for p in part["pads"]:
            if p["drill"]:
                w, h = p["drill"]
                found.append(pad({"size": (w, h), "radius": min(w, h) / 2,
                                  "angle": p["angle"], "at": p["at"]}))
    return merge(found)


def pads(scene: Dict[str, Any], side: str) -> CrossSection:
    return merge(pad(p) for part in scene["components"].values() for p in part["pads"]
                 if side in p["copper"] and p["plated"])


def wiring(scene: Dict[str, Any], face: Dict[str, Any]) -> CrossSection:
    """Tracks, filled areas and via rings on one layer, without the pads."""
    found = []
    found += [track(*t) for t in face["tracks"]]
    for area in face["areas"]:
        shape = outline([area["points"]])
        found.append(shape.offset(area["grow"], JoinType.Round, quality=16)
                     if area["grow"] else shape)
    found += [CrossSection.circle(v["diameter"] / 2, ROUND).translate(v["at"])
              for v in scene["copper"]["vias"]]
    return merge(found)


def coating(scene: Dict[str, Any], side: str) -> CrossSection:
    """The solder mask, with KiCad's own openings. Without KiCad's 3D export, everything
    but the pads is covered."""
    loops = scene["coating"][side]
    if loops:
        return outline(loops)
    return outline([scene["outline"]]) - pads(scene, side)


def printing(scene: Dict[str, Any], side: str) -> CrossSection:
    """The white lettering and part outlines, kept off the bare metal of the pads."""
    loops = scene["printing"][side]
    return outline(loops) - pads(scene, side) if loops else CrossSection()


def inner(scene: Dict[str, Any], layer: Dict[str, Any]) -> CrossSection:
    """An inner layer's copper, with the rings of plated through pins."""
    return merge([wiring(scene, layer)] + [
        pad(p) for part in scene["components"].values() for p in part["pads"]
        if p["drill"] and p["plated"] and len(p["copper"]) == 2])


@ad.shape
@ad.datatree
class Sheet(ad.Shape):
    """A 2D outline of any number of pieces, given a thickness."""

    section: object = ad.dtfield(default_factory=lambda: CrossSection.square((1, 1)), doc="Sheet outline")
    h: float = ad.dtfield(THICKNESS, "Thickness")

    def render(self, renderer):
        mesh = self.section.extrude(self.h).to_mesh()
        renderer.add(renderer.model.Polyhedron(
            points=np.asarray(mesh.vert_properties)[:, :3].astype(float),
            faces=np.asarray(mesh.tri_verts)))
        return renderer

    @ad.anchor("The sheet's own origin, on its underside.")
    def base(self) -> ad.GMatrix:
        return ad.IDENTITY

    @ad.anchor("Middle of the sheet's top.")
    def centre(self) -> ad.GMatrix:
        x0, y0, x1, y1 = self.section.bounds()
        return ad.translate(((x0 + x1) / 2, (y0 + y1) / 2, self.h))
