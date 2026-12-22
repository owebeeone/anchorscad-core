"""Runner backend selection and material-aware output without a desktop."""
from zipfile import ZipFile
from xml.etree import ElementTree

import pytest
import pythonopenscad as p
from pythonopenscad.materials import Material
from stl import mesh

from anchorscad.runner import anchorscad_runner as ar


class Fixture:
    pass


def test_worker_options():
    defaults = ar.AnchorScadRunner(['models']).argp
    assert defaults.mesh_backend == 'manifold'
    assert defaults.gen_stl and defaults.gen_3mf and defaults.gen_png
    disabled = ar.AnchorScadRunner(['--no-gen-3mf', 'models']).argp
    assert disabled.gen_stl and not disabled.gen_3mf
    external = ar.AnchorScadRunner(['--mesh-backend', 'openscad', 'models'])
    assert ar.AnchorScadRunner(list(external.reconstruct())).argp.mesh_backend == 'openscad'
    runner = ar.AnchorScadRunner(['--mesh-backend', 'manifold', '--no-gen-png', 'models'])
    args = ar.AnchorScadRunner(list(runner.reconstruct())).argp
    assert args.mesh_backend == 'manifold'
    assert not args.gen_png


@pytest.mark.parametrize('fmt', ['both', 'stl', '3mf', 'preview'])
def test_direct_outputs(tmp_path, monkeypatch, fmt):
    monkeypatch.setattr(ar, 'openscad_exe_properties', lambda: pytest.fail('OpenSCAD lookup'))
    monkeypatch.setattr(ar.ExampleRunner, 'set_source_repo', lambda *_: None)
    previews = []
    monkeypatch.setattr('pythonopenscad.resources._write_png',
                        lambda regions, path, *args: previews.append((len(regions), path)))
    args = ar.AnchorScadRunner(['models']).argp
    args.gen_stl = fmt in ('both', 'stl')
    args.gen_3mf = fmt in ('both', '3mf')
    args.gen_png = fmt == 'preview'
    runner = ar.ExampleRunner(str(tmp_path), 'models', args.out_file_format, args)
    obj = p.LazyUnion()(
        p.Cube(1).setDescriptor(Material('Body')),
        p.Cube(1).translate([2, 0, 0]).setDescriptor(Material('Seal')),
        p.Cube(1).translate([4, 0, 0]).setDescriptor(Material('Guide', False)))
    runner.file_writer(obj, Fixture, 'test', 'test')
    entry, _ = runner.get_example_record(Fixture, 'test')
    assert bool(entry.f3mf_file) == args.gen_3mf
    assert bool(entry.stl_file) == args.gen_stl
    assert bool(entry.png_file) == args.gen_png
    assert entry.openscad_exit_status is None
    if args.gen_png:
        assert previews == [(3, tmp_path / entry.png_file)]
    if args.gen_stl:
        assert mesh.Mesh.from_file(str(tmp_path / entry.stl_file)).get_mass_properties()[0] == pytest.approx(2)
    if args.gen_3mf:
        with ZipFile(tmp_path / entry.f3mf_file) as z:
            root = ElementTree.fromstring(z.read('3D/3dmodel.model'))
        assert [b.get('name') for b in root.findall('.//{*}base')] == ['Body', 'Seal']
        assert root.find(".//{*}object[@name='Guide']").get('type') == 'other'


def test_empty_example_keeps_axes_preview_without_mesh(tmp_path, monkeypatch):
    monkeypatch.setattr(ar.ExampleRunner, 'set_source_repo', lambda *_: None)
    previews = []
    monkeypatch.setattr('pythonopenscad.resources._write_png',
                        lambda regions, path, *args: previews.append((regions, path)))
    args = ar.AnchorScadRunner(['models']).argp
    runner = ar.ExampleRunner(str(tmp_path), 'models', args.out_file_format, args)
    runner.file_writer(p.LazyUnion()(), Fixture, 'test', 'test')
    entry, _ = runner.get_example_record(Fixture, 'test')
    assert previews == [([], tmp_path / entry.png_file)]
    assert entry.stl_file is None and entry.f3mf_file is None


@pytest.mark.parametrize("initial", [None, ""])
def test_runner_without_pythonpath(tmp_path, initial):
    assert ar.add_file_to_path(str(tmp_path / "operations.py"), initial) == (
        "operations", str(tmp_path))


def test_source_copy_creates_module_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(ar, "get_git_info", lambda _: None)
    args = ar.AnchorScadRunner(["models"]).argp
    runner = ar.ExampleRunner(str(tmp_path), "example.fixture", args.out_file_format, args)
    runner.set_source_repo(Fixture)
    assert (tmp_path / runner.copied_source_filename).is_file()
