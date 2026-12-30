"""Section inspection follows analytic source operations, not fit subdivisions."""
import numpy as np
import pytest
import pythonopenscad as posc

import anchorscad as ad
from anchorscad._path_extrusion import _outline
from anchorscad._sweep_svg import _cubics, _section, diagram, FIT_MM
from anchorscad.renderer import render
from anchorscad.svg_renderer import HtmlRenderer, Segment


def outline(quadratic=False):
    builder = ad.PathBuilder().move((0, 0)).line((10, 0), "floor").line((10, 5), "side")
    if quadratic:
        builder.qspline([(6, 12), (0, 6)], "roof")
    else:
        builder.spline([(8, 11), (4, 5), (0, 8)], "roof")
    return builder.line((0, 0), "left").build()


@pytest.mark.parametrize("quadratic", [False, True])
@pytest.mark.parametrize("offset", [-.4, 1.2])
def test_fit_keeps_tangents_and_one_source(quadratic, offset):
    path, names, ops = _outline(outline(quadratic), posc.path)
    boundary = path.offset(offset)
    piece, = [p for p in boundary.rings[0] if p.source_id == names["roof"]]
    fits = list(_cubics(piece, *piece.traversal_range))
    assert len(fits) > 1
    for a, b, (p, q, r, s) in fits:
        for t, handle in [(a, q-p), (b, s-r)]:
            assert handle/abs(handle) == pytest.approx(piece.frame(t).tangent)
        for u in np.linspace(.001, .999, 41):
            v = 1-u
            fit = p*v**3 + 3*q*u*v*v + 3*r*v*u*u + s*u**3
            assert abs(fit-piece.frame(a+(b-a)*u).position) < FIT_MM
    commands = _section(boundary, ops)["rings"][0]
    roof, = [cmd for cmd in commands if cmd["ids"] == [names["roof"]]]
    assert roof["command"].count("C") == len(fits)
    assert roof["sources"] == [dict(name="roof", file=__file__, line=ops[names["roof"]].trace.lineno)]
    if offset > 0:
        joins = [cmd for cmd in commands if len(cmd["ids"]) == 2]
        assert joins and all(cmd["command"].startswith("A") and len(cmd["sources"]) == 2 for cmd in joins)


def test_circle_offset_is_an_arc():
    path = (ad.PathBuilder(path_modifier=ad.PathModifier(offset=.5)).move((0, 0))
            .line((10, 0), "base").arc_points((5, 5), (0, 0), name="arch").build())
    result = render(ad.LinearExtrude(path, h=4).solid("arch").at())
    group = diagram(result.paths.paths.sweeps[0])
    assert group["kind"] == "Offset"
    arch, = [p for p in group["layers"][0]["rings"][0] if p["ids"] == ["named:'arch'"]]
    assert arch["command"].startswith("A5.5,5.5")


def test_ledge_and_profile_call(monkeypatch):
    monkeypatch.setattr(Segment, "curr_idx", 0)
    profile = (ad.PathBuilder().move((0, 0)).line((1, 5), "rise")
               .line((.5, 5), "ledge").line((0, 8), "lip").build())
    result = render(ad.LinearExtrude(outline(), profile=profile).solid("roof").at())
    paths = result.paths.paths
    group = diagram(paths.sweeps[0])
    layers = group["layers"]
    assert layers[1]["profilePoint"] == [1., -5.]
    assert layers[2]["profilePoint"] == [.5, -5.]
    assert group["profile"][1]["key"] == layers[1]["driverId"]
    assert [(l["offset"], l["position"]) for l in layers] == [(0, 0), (1, 5), (.5, 5), (0, 8)]
    assert layers[1]["driver"]["name"] == "ledge"
    html = HtmlRenderer(paths).create_html()
    assert 'aria-label="Layer"' in html and 'id="original-paths"' in html
    assert '/*SWEEPS*/' not in html
    assert 'L 0 8" class="shape"' in html
    assert 'L 0 8 Z" class="shape"' not in html
    assert 'L 0 0 Z" class="shape"' in html
    assert 'fill: none;' in html.split('#path1 > g > .shape {')[1].split('}')[0]


def test_rotated_profile_keeps_negative_direction_and_omits_duplicate_seam():
    profile = ad.PathBuilder().move((0, 0)).line((0, -360), "turn").build()
    path = (ad.PathBuilder().move((3, 0)).line((4, 0)).line((4, 1))
            .line((3, 1)).line((3, 0)).build())
    result = render(ad.RotateExtrude(path, profile=profile, fn=8).solid("ring").at())
    group = diagram(result.paths.paths.sweeps[0])
    assert group["rotary"]
    assert [layer["position"] for layer in group["layers"]] == list(range(0, -360, -45))


@pytest.mark.parametrize("kind, extent", [(ad.LinearExtrude, 10), (ad.RotateExtrude, -90)])
def test_factory_uses_rendered_sections_without_resampling(kind, extent, tmp_path, monkeypatch):
    from tests.path_factory_test import Square

    monkeypatch.setattr(Segment, "curr_idx", 0)
    factory = Square(extent)
    result = render(kind(factory).solid("variable").at())
    result.build_mesh()
    before = factory.evaluated.copy()
    paths = result.paths.paths
    group = diagram(paths.sweeps[0])
    assert group["kind"] == "Factory"
    assert group["rotary"] == (kind is ad.RotateExtrude)
    layers = group["layers"]
    assert [l["parameter"] for l in layers] == sorted(paths.sweeps[0].layers)
    # Equal outlines share the old path dictionary entry but remain distinct stations.
    assert len(paths) == 1
    assert len(layers) == sum(len(value.anchor_paths) for value in paths.values())
    assert all(l["position"] == pytest.approx(extent*l["parameter"]**2) for l in layers)
    out = tmp_path / "paths.html"
    HtmlRenderer(paths).write(out)
    html = out.read_text()
    assert '"kind":"Factory"' in html and 'path_factory_test.py' in html
    assert factory.evaluated == before


@pytest.mark.parametrize("mode", ["ordinary", "profile", "factory"])
def test_runner_website_document(mode, tmp_path, monkeypatch):
    import json
    from anchorscad.runner import anchorscad_runner as runner
    from tests.path_factory_test import Square

    monkeypatch.setattr(Segment, "curr_idx", 0)
    monkeypatch.setattr(runner.ExampleRunner, "set_source_repo", lambda *_: None)
    args = runner.AnchorScadRunner(["models"]).argp
    writer = runner.ExampleRunner(str(tmp_path), "models", args.out_file_format, args)
    profile = None
    if mode == "profile":
        profile = (ad.PathBuilder().move((0, 0)).line((1, 5), "rise")
                   .line((.5, 5), "ledge").line((0, 8), "lip").build())
    path = Square() if mode == "factory" else outline()
    result = render(ad.LinearExtrude(path, profile=profile).solid("sample").at())
    result.build_mesh()
    writer.paths_file_writer(result.paths, Square, mode, mode)
    entry, _ = writer.get_example_record(Square, mode)
    assert entry.path_json_file == entry.path_html_file.removesuffix(".html") + ".json"
    assert entry.to_dict()["path_json_file"] == entry.path_json_file
    html = (tmp_path / entry.path_html_file).read_text()
    doc = json.loads((tmp_path / entry.path_json_file).read_text())
    assert doc["schemaVersion"] == 1 and doc["htmlPath"] == entry.path_html_file
    assert doc["sweepWarnings"] == []
    assert doc["width"] > 0 and doc["height"] > 0
    assert doc["matrix"] == doc["pathMatrices"]["path0"]
    assert set(doc["pathMatrices"]) == set(doc["imageMeta"]["path_items"])
    for key, variable in [("imageMeta", "image_metadata"), ("segmentMeta", "segment_metadata")]:
        assert doc[key] == json.JSONDecoder().raw_decode(html.split("let " + variable + " = ", 1)[1])[0]
    assert doc["segmentMeta"]["segdict"]
    if mode == "ordinary":
        assert doc["sweeps"] == []
        return
    embedded = json.JSONDecoder().raw_decode(html.split("const sweeps = ", 1)[1])[0]
    group, = doc["sweeps"]
    assert group["kind"].lower() == mode
    assert all(layer["pathId"] in doc["pathMatrices"] for layer in group["layers"])
    for layer, original in zip(group["layers"], embedded[0]["layers"], strict=True):
        assert layer["position"] == original["position"]
        for ring, other in zip(layer["rings"], original["rings"], strict=True):
            assert [p["command"] for p in ring] == [p["command"] for p in other]
            for piece in ring:
                for source in piece["sources"]:
                    assert not source["file"].startswith("/") and source["line"] > 0
    if mode == "profile":
        assert group["profilePathId"] == "path1"
        assert group["layers"][1]["driver"]["name"] == "ledge"
        assert group["layers"][1]["profilePoint"] == [1, -5]
    else:
        assert [layer["parameter"] for layer in group["layers"]] == [0, .25, 1]
        assert len(set(layer["pathId"] for layer in group["layers"])) == 1
