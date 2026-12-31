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


def test_runner_shares_shapes_between_the_files_of_one_class(tmp_path, monkeypatch):
    monkeypatch.setattr(ar.ExampleRunner, 'set_source_repo', lambda *_: None)
    built = []
    original = p.M3dRenderer._cube
    monkeypatch.setattr(p.M3dRenderer, '_cube', lambda *args: built.append(args) or original(*args))

    class Other:
        pass

    args = ar.AnchorScadRunner(['models']).argp
    args.gen_png = False
    runner = ar.ExampleRunner(str(tmp_path), 'models', args.out_file_format, args)
    part = p.Union()(p.Cube(2))
    runner.file_writer(p.LazyUnion()(part), Fixture, 'one', 'one')
    runner.parts_writer({'part': p.LazyUnion()(part)}, Fixture, 'one', 'one')
    runner.file_writer(p.LazyUnion()(p.Union()(p.Cube(2))), Fixture, 'two', 'two')
    assert len(built) == 1
    first = runner.session
    runner.file_writer(p.LazyUnion()(part), Other, 'one', 'one')
    assert len(built) == 2
    with pytest.raises(RuntimeError, match='closed'):
        first.render(part)
    runner.close_session()
    assert runner.session is None


def test_build_mesh_shares_shapes_between_the_model_and_its_parts(monkeypatch):
    import anchorscad as ad

    built = []
    original = p.M3dRenderer._cube
    monkeypatch.setattr(p.M3dRenderer, '_cube', lambda *args: built.append(args) or original(*args))
    maker = ad.Box([1, 2, 3]).solid('a').part(ad.Part('a')).at()
    maker.add(ad.Box([1, 2, 3]).solid('b').part(ad.Part('b')).at(post=ad.tranX(5)))
    result = ad.render(maker)
    result.build_mesh()
    assert len(built) == 1
    assert len(result.parts_mesh) == 2
    assert result.rendered_shape_mesh.get_solid_manifold().volume() == pytest.approx(12)


def test_examples_write_glb_with_their_ontology(tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace

    import anchorscad as ad

    class Labelled(ad.CompositeShape):
        EXAMPLE_ONTOLOGY = ad.Ontology((('r1', 'resistor'),))
        EXAMPLES_EXTENDED = {'plain': ad.ExampleParams()}

        def build(self):
            return ad.Box([1, 1, 1]).solid('r1').component('r1').at()

    module = SimpleNamespace(__name__=__name__, Shape=ad.shape(ad.datatree(Labelled)))
    monkeypatch.setattr(ar.ExampleRunner, 'set_source_repo', lambda *_: None)
    assert not ar.AnchorScadRunner(['models']).argp.gen_glb
    args = ar.AnchorScadRunner(['--gen-glb', '--no-gen-png', '--no-gen-stl', '--no-gen-3mf', 'models'])
    args = ar.AnchorScadRunner(list(args.reconstruct())).argp
    runner = ar.ExampleRunner(str(tmp_path), 'models', args.out_file_format, args)
    ignore = lambda *_: None  # noqa: E731
    stats = ad.render_examples(module, ad.RenderOptions(ad.EMPTY_ATTRS, 0, ()), runner.file_writer,
                               ignore, ignore, ignore)
    runner.close_session()
    assert stats.example_count == 2 and not stats.error_count
    found = {}
    for name in ('default', 'plain'):
        entry, _ = runner.get_example_record(Labelled, name)
        data = (tmp_path / entry.glb_file).read_bytes()
        found[name] = json.loads(data[20:20 + int.from_bytes(data[12:16], 'little')])['scenes'][0]['extras']['anchorscad']
    assert found['default']['ontology']['edges'] == [['r1', 'resistor']]
    assert 'ontology' not in found['plain']


def test_scad_comparison_keeps_scientific_notation():
    from anchorscad.runner.compare_generated import compare_scad_lines
    assert compare_scad_lines(["[0.0, 100, -0.25]"], ["[-7.85e-17, 1E+2, -2.5e-1]"]) is None
    assert compare_scad_lines(["[0.0]"], ["[1e-4]"]) is not None


@pytest.mark.parametrize("name", ["example4", "example7"])
def test_point_contact_rotation_examples(name):
    import anchorscad as ad
    from anchorscad.renderer import render

    args, kwargs = ad.RotateExtrude.get_example_params(name).shape_args
    result = render(ad.RotateExtrude(*args, **kwargs).solid(name).at())
    result.build_mesh()
    assert result.rendered_shape_mesh.get_solid_manifold().volume() > 0


def test_main_stl_includes_only_anchor_references(tmp_path, monkeypatch):
    monkeypatch.setattr(ar.ExampleRunner, 'set_source_repo', lambda *_: None)
    args = ar.AnchorScadRunner(['--no-gen-png', '--no-gen-3mf', 'models']).argp
    runner = ar.ExampleRunner(str(tmp_path), 'models', args.out_file_format, args)
    obj = p.LazyUnion()(
        p.Cube(1).setDescriptor(Material('Body')),
        p.Cube(1).translate([2, 0, 0]).setDescriptor(Material('anchor', False)),
        p.Cube(1).translate([4, 0, 0]).setDescriptor(Material('Guide', False)))
    runner.file_writer(obj, Fixture, 'test', 'test')
    runner.file_writer(obj, Fixture, 'test', 'test', part_name='physical')
    entry, _ = runner.get_example_record(Fixture, 'test')
    part, = entry.parts_model_files.values()
    assert mesh.Mesh.from_file(str(tmp_path / entry.stl_file)).x.max() == 3
    assert mesh.Mesh.from_file(str(tmp_path / part.stl_file)).x.max() == 1


def test_helper_module_records_source_without_examples(tmp_path, monkeypatch):
    from types import ModuleType
    source = tmp_path / 'profile.py'
    source.write_text('# profile helper')
    args = ['--out_dir', str(tmp_path), str(source), 'models.profile']
    runner = ar.AnchorScadRunner(args)
    repo = ar.rs.SourceRepo(repo_name='group/demo', commit_id='a' * 40,
                            file_path_in_repo='/src/models/profile.py', service='github',
                            origin='https://github.com/group/demo.git', is_on_origin=True)
    monkeypatch.setattr(ar, 'get_git_info', lambda path: repo if path == str(source) else None)
    monkeypatch.setattr(ar.importlib, 'import_module', lambda name: ModuleType(name))
    runner.load_and_run_module()
    runner.on_completed(str(source), 'models.profile', {}, 0)
    status, = runner.stats.module_stats
    assert not status.shape_results and not status.incomplete
    assert status.source_repo == repo
    assert not status.source_file


def test_excluded_unpublished_module_preserves_source_copy(tmp_path, monkeypatch):
    from types import SimpleNamespace
    source = tmp_path / 'helper.py'
    source.write_text('RUNNER_EXCLUDE = True')
    runner = ar.AnchorScadRunner(['--out_dir', str(tmp_path), str(source), 'models.helper'])
    monkeypatch.setattr(ar, 'get_git_info', lambda path: None)
    monkeypatch.setattr(ar.importlib, 'import_module', lambda name: SimpleNamespace(RUNNER_EXCLUDE=True))
    status = runner.load_and_run_module()
    assert (tmp_path / status.source_file).read_text() == source.read_text()


def test_no_write_parts_survives_worker_command(tmp_path):
    runner = ar.AnchorScadRunner(['--no-write-parts', '--no-gen-stl', 'models'])
    args = ar.AnchorScadRunner(list(runner.reconstruct())).argp
    assert args.write_part_files is False and not args.gen_stl
    worker = ar.ExampleRunner(str(tmp_path), 'models', '', args)
    worker.parts_writer({'left': object()}, Fixture, 'example', 'base')
    assert not list(tmp_path.iterdir())
