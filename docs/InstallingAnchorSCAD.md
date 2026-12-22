# Installing AnchorSCAD

AnchorSCAD comes in two versions, one is the core library (`anchorscad-core`) with a set of base shapes and utilities, and the other is the full AnchorSCAD package (`anchorscad`) that includes the core library and a broader set of models.

To install the **core library** from PyPI use the following command:
```
pip install anchorscad-core
```

Core includes the modeling API, desktop viewer, example runner and a set of models.
The [AnchorSCAD model library](https://github.com/owebeeone/anchorscad) provides additional examples.

## Requirements

- Python 3.10 or newer. Use a virtual environment for each project.
- The standard installation includes Python OpenSCAD, Manifold and 3MF support.
- Install [Graphviz](https://graphviz.org/) and put `dot` on PATH for gallery diagrams.
- The interactive viewer needs a graphical desktop with OpenGL support.
  On Linux and macOS the PNG renderer also needs a display. On a headless
  machine use `--no-gen-png` for mesh and SCAD output.
- Install [OpenSCAD](https://openscad.org/) only for external rendering or to
  open SCAD scripts. The runner uses Python OpenSCAD by default.

## Install from source

Clone the repository with Git and run these commands in your terminal.

```sh
git clone https://github.com/owebeeone/anchorscad-core.git
cd anchorscad-core
python -m venv .venv
```

Activate with `.venv\Scripts\Activate.ps1` in Windows PowerShell or
`source .venv/bin/activate` on Linux and macOS. Then run
`python -m pip install -e .`.

## Test your installation

Check that Core imports and that an example shape can be constructed.

```sh
python -c "import anchorscad as ad; print(ad.Box.example()[1])"
```

Open the interactive desktop viewer.

```sh
python -m anchorscad.ad_viewer --module anchorscad --shape Box
```

From a Core checkout, build the tutorial gallery with Graphviz installed.

```sh
python -m anchorscad.runner.anchorscad_runner src/anchorscad_models/tutorial
```

The runner writes a gallery index (`generated/status.json`) and resources under
`generated/output`. Place options such as `--mesh-backend openscad` or
`--no-gen-png` before the input directory. See the [gallery guide](../README.md#gallery-rendering)
and [multi-material notes](multi_material.md).

# Running AnchorSCAD Modules


You can now check out the [Quick Start](https://docs.google.com/document/u/0/d/1p-qAE5oR-BQ2jcotNhv5IGMNw_UzNxbYEiZat76aUy4/edit) instructions to start building your models.

# License
[AnchorSCAD](https://github.com/owebeeone/anchorscad.git) is available under the terms of the [GNU LESSER GENERAL PUBLIC LICENSE](https://www.gnu.org/licenses/old-licenses/lgpl-2.1.en.html#SEC1).

Copyright (C) 2022 Gianni Mariani

[AnchorSCAD](https://github.com/owebeeone/anchorscad.git) and [PythonOpenScad](https://github.com/owebeeone/pythonopenscad.git) is free software; you can redistribute it and/or modify it under the terms of the GNU Lesser General Public License as published by the Free Software Foundation; either version 2.1 of the License, or (at your option) any later version.

This library is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU Lesser General Public License for more details.

You should have received a copy of the GNU Lesser General Public License along with this library; if not, write to the Free Software Foundation, Inc., 51 Franklin Street, Fifth Floor, Boston, MA  02110-1301  USA

