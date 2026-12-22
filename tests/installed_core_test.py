from anchorscad import args
from anchorscad.core import mutable_copy
from anchorscad.svg_renderer import normalize_path


def test_mutable_shape_arguments():
    original = args(points=[1, 2])
    copied = mutable_copy(original)
    copied[1]["height"] = 3
    copied[1]["points"].append(3)
    assert original[1] == {"points": [1, 2]}


def test_svg_model_path_uses_closest_import_root(tmp_path, monkeypatch):
    site = tmp_path / ".venv" / "site-packages"
    monkeypatch.setattr("sys.path", [str(tmp_path), str(site), str(site / "anchorscad")])
    model = site / "anchorscad_models" / "sample.py"
    assert normalize_path(str(model)) == "anchorscad_models/sample.py"


def test_core_models_with_shared_tessellation_parameters():
    from anchorscad_models.cases.rpi.rpi5 import RaspberryPi5Case
    from anchorscad_models.grille.round.CurlySpokes import CurlySpokes
    from anchorscad_models.tools.funnel.ResinFilterFunnel import ConePipe

    for shape in (RaspberryPi5Case, CurlySpokes, ConePipe):
        assert shape.__dataclass_fields__["fn"].default is None


def test_switch_hole_example_with_9g_screw():
    from anchorscad_models.components.switches.toggle import ScrewHole

    _, shape = ScrewHole.example()
    assert shape.top_screw_size_name == "9g"
