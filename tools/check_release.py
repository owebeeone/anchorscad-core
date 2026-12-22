"""Audit a clean uv build and test its wheel against public dependencies."""
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile

root = Path(__file__).resolve().parents[1]
version = tomllib.loads((root / "pyproject.toml").read_text("utf8"))["project"]["version"]
stem = "anchorscad_core-" + version
dist = root / "dist"
wheel = dist / (stem + "-py3-none-any.whl")
with zipfile.ZipFile(wheel) as package, tarfile.open(dist / (stem + ".tar.gz")) as source:
    required = {"anchorscad/runner/anchorscad_runner.py", "anchorscad/extrude.py",
                "anchorscad/ad_viewer.py", "anchorscad_models/tutorial/operations.py"}
    assert required <= set(package.namelist())
    assert {stem + "/src/" + path for path in required} <= set(source.getnames())
    for entry in package.namelist() + source.getnames():
        assert not set(entry.split("/")) & {".venv", "__pycache__", ".git", "tmp.stl", "post.md"}, entry

for interpreter in sys.argv[1:] or ["3.12"]:
    with tempfile.TemporaryDirectory() as tmp:
        env = Path(tmp) / "env"
        python = env / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        def run(*args):
            subprocess.run(args, cwd=root, check=True)

        run("uv", "venv", "--python", interpreter, env)
        run("uv", "pip", "install", "--python", python, wheel)
        run(python, "-I", "-c", f"""
import anchorscad, pythonopenscad, sys
from importlib.metadata import version
from pathlib import Path
assert Path(anchorscad.__file__).is_relative_to(sys.prefix)
assert version('anchorscad-core') == {version!r}
assert callable(pythonopenscad.generate_resources)
print(anchorscad.__file__, version('pythonopenscad'))
""")
        run("uv", "pip", "install", "--python", python, "pytest")
        run("uv", "pip", "check", "--python", python)
        run(python, "-I", "-m", "pytest", "-q", "--tb=short")
