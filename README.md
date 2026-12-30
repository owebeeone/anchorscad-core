# AnchorSCAD
AnchorSCAD is a Python library for parametric 3D modeling. Attach shapes using named anchors, then generate STL, multi-material 3MF, PNG previews or [OpenSCAD](https://openscad.org/) source. The default renderer uses Python OpenSCAD and Manifold directly.

Install Core with `python -m pip install anchorscad-core`. See the [installation guide](https://github.com/owebeeone/anchorscad-core/blob/main/docs/InstallingAnchorSCAD.md) for desktop and headless setup.

## AnchorSCAD Quick Start
*Author: Gianni Mariani*  
*Published: March 2022*

AnchorSCAD is a Python 3D modeling API for OpenSCAD. This document covers the minimal set of concepts you need to understand in order to build shapes using AnchorSCAD.

It's assumed that you are familiar with the Python programming language, especially classes, inheritance, dataclasses, and decorators.

For more information about [AnchorSCAD](https://docs.google.com/document/u/0/d/1yz5QjYTP7aOi6IRqGXDXWZadRwJOYG2clJnmceQCqxg/edit), follow this [link](https://docs.google.com/document/u/0/d/1yz5QjYTP7aOi6IRqGXDXWZadRwJOYG2clJnmceQCqxg/edit).

For an overview of AnchorSCAD and how to build complex models see [html](https://owebeeone.github.io/anchorscad/) [docs](https://docs.google.com/document/d/1D2kI2W5mLDGU19RZ1440_adDrhwZDFRImPWi2vifMag/edit?usp=sharing) - this documents in detail [shape operators (solid, hole etc)](https://owebeeone.github.io/anchorscad/#h.vmyont8is7vh) and how to [chain calls to create Makers/model graph node builders](https://owebeeone.github.io/anchorscad/#h.7w0f9846dojm).

### How do I get set up?
You can follow the [installation instructions](https://github.com/owebeeone/anchorscad-core/blob/main/docs/InstallingAnchorSCAD.md) to install AnchorSCAD and the prerequisite software.

# Viewing Models with `ad_viewer`
AnchorSCAD, through its integration with the latest PythonOpenSCAD library, can now directly generate 3D meshes using the powerful `manifold3d` library. This means you can visualize your models without needing to install OpenSCAD itself.

The `anchorscad.ad_viewer` module provides a simple command-line tool to render and view specific shapes, examples, parts, or materials from your AnchorSCAD modules.

Example usage:
```bash
python -m anchorscad.ad_viewer --module anchorscad --shape Sphere --material default
```

This command will:
1.  Import the `Sphere` shape from the `anchorscad` module.
2.  Render its `default` example.
3.  Filter the resulting mesh to only include geometry associated with the material named `default`.
4.  Open a viewer window displaying the mesh.

You can use the `--part` and `--material` arguments to view specific components of complex multi-part/multi-material models. Run `python -m anchorscad.ad_viewer --help` for more options.

```bash
python -m anchorscad.ad_viewer --module anchorscad_models.cases.rpi.rpi5  --shape RaspberryPi5Case
```

![AnchorSCAD Viewer Screenshot](https://raw.githubusercontent.com/owebeeone/anchorscad-core/main/assets/ad_viewer_screenshot.png)

## Component metadata on the WYRED ESP32-S31

The [ESP32-S31 board](src/anchorscad_models/components/board/esp32_s31.py)
demonstrates how to identify several components within one printable part.
Its 30 fitted parts and 18 test points each have an ID, a value, a footprint,
a mounting side and pin-to-net data. For example, C1 is a 22 µF capacitor
connected to +3V3 and GND. The ontology groups C1 with other capacitors and
with everything connected to each of those nets.

```python
import pythonopenscad as posc
from anchorscad.renderer import render
from anchorscad_models.components.board.esp32_s31 import Esp32S31

maker, board = Esp32S31.example()
print(board.at("part", "U2"))
print(board.at("pad", "J3", "20"))
model = render(maker, ontology=Esp32S31.get_example_params().ontology)
posc.generate_resources(model.rendered_shape, glb="s31.glb", three_mf="s31.3mf")
```

GLB stores each component on a node. Standard 3MF stores it as an object.
The example uses native WYRED shapes and a snapshot of the board placements
and drilling. Four copper layers, both sets of pads, solder masks and silkscreen
are separately labelled. Hide the board and outer layers to inspect the inner
copper planes. The model runs without WYRED or KiCad. The [Pico board](src/anchorscad_models/cases/pico/pico_outline.py)
also has a `components` example with separately labelled pins.

# Simple Shape
AnchorSCAD provides tools to wrap your creations in its own `Shape` class. The example below simplifies to demonstrate how shapes are composed in AnchorSCAD. The code below will print OpenSCAD script text to standard output, rendering a box tube.

![AnchorScad example1](https://raw.githubusercontent.com/owebeeone/anchorscad-core/main/assets/quick_start_example1.png)

```python
# A simple composition example of a box tube using AnchorSCAD.
import anchorscad as ad

# Create a shape that we build upon.
maker = ad.Box([20, 20, 40]).solid('box').at('centre')

# Add a hole shape.
hole = ad.Box([10, 10, 40.001]).hole('hole').at('centre')
maker.add_at(hole, 'centre')

# Render and print the OpenSCAD file for the shape.
print(ad.render(maker).rendered_shape)
```

This code demonstrates how to compose models as holes and solids. AnchorSCAD also supports intersections, unions, convex hulls and Minkowski sums. Python OpenSCAD renders both Hull and Minkowski directly through Manifold for 2D profiles and 3D solids.

Things to note from this example:
- To compose a shape, it must be given a name and a composition mode. In this case, we have two shapes named 'box' and 'hole,' and the compositions are `solid()` and `hole()`.
- Once a shape is named, it is also given a frame of reference, becoming a builder object that can have more shapes added. Note that once a builder is added to another builder, it is copied, so subsequent changes to the added builder will not be reflected in the final composition.

# Composite Shapes
The following code snippet generates a similar box tube shape as demonstrated in the previous example but as an AnchorSCAD `Shape` class. This demonstrates AnchorSCAD's "parametric" tools. Running this code will generate a file named "**`examples_out/anchorcad_SquarePipe_default_example.scad`**," which can also be imported into other Python programs as shown in the "[SquarePipe](https://github.com/owebeeone/anchorscad-core/blob/main/src/anchorscad_models/basic/SquarePipe.py)" class as a reusable shape.

![AnchorScad example2](https://raw.githubusercontent.com/owebeeone/anchorscad-core/main/assets/quick_start_example2.png)

```python
import anchorscad as ad
EPSILON = 1.0e-3

@ad.shape
@ad.datatree  # wrapper over dataclasses
class SquarePipe(ad.CompositeShape):
    '''Pipe with box section consisting of an outer box with an 
    inner box hole.'''
    size: tuple
    wall_size: float = 5.0

    EXAMPLE_SHAPE_ARGS = ad.args((70, 50, 30))

    def build(self) -> ad.Maker:
        maker = ad.Box(self.size).solid('outer').at('centre')
        # Make the inner box slightly larger to stop tearing 
        # when rendered.
        inner_size = (
            self.size[0] - 2 * self.wall_size,
            self.size[1] - 2 * self.wall_size,
            self.size[2] + EPSILON
        )
        maker2 = ad.Box(inner_size).hole('hole').at('centre')
        maker.add_at(maker2, 'centre')
        return maker

MAIN_DEFAULT = ad.ModuleDefault(True)  # Set default for --write
if __name__ == '__main__':
    ad.anchorscad_main()
```

Note that the `build()` function is called via the [dataclass](https://docs.python.org/3/library/dataclasses.html) generated `__init__()` constructor function. `build()` must return the final shape (maker) object representing the constructed shape.

While it is possible to use AnchorSCAD without the [dataclass](https://docs.python.org/3/library/dataclasses.html) decorator, it greatly simplifies the code when it's used and it's highly recommended to use it. AnchorSCAD also extends the functionality of [dataclass](https://docs.python.org/3/library/dataclasses.html) with the `anchorscad.datatree` decorator. `Datatree` is a wrapper over `dataclass` that provides automated parameter injection and binding, allowing for the composition of many shapes without requiring manual duplication of all the parameters, defaults, and documentation. More information about `datatree` can be found [here](https://docs.google.com/document/d/1uTWqF82tEMreAwSKY09njCfgS8xrEtputkNFxwWj_bs/edit?usp=sharing).

# Use Shape Templates to Create New Shapes
The `anchorscad` package includes several template files to use as starting points when creating new AnchorSCAD shape modules. These templates contain simple `CompositeShape` classes demonstrating common patterns.

*   **[`template.py`](https://github.com/owebeeone/anchorscad-core/blob/main/src/anchorscad/template.py)**: The base template, showing a simple `CompositeShape` using a `datatree` `Node` (`box_node`) to build a basic `Box`.
*   **[`template_with_dt_node.py`](https://github.com/owebeeone/anchorscad-core/blob/main/src/anchorscad/template_with_dt_node.py)**: Similar to the base template, but explicitly uses `ad.ShapeNode` typing for the `box_node`.
*   **[`template_with_extrusion.py`](https://github.com/owebeeone/anchorscad-core/blob/main/src/anchorscad/template_with_extrusion.py)**: Demonstrates creating a shape based on a 2D path built with `ad.PathBuilder` and then extruded using `ad.LinearExtrude`.

When using a template, you should specialize the class name, docstring, fields, and the implementation of the `build()` function for the shape being coded. It makes sense to keep related shapes within the same Python module.

## Extruding with an offset profile

Pass an open `Path` as `profile` to vary the outline along a sweep. Each point
gives the signed offset from the original outline and the height in mm for
`LinearExtrude`, or the angle in degrees for `RotateExtrude`. Positive offsets
expand the outline. A profile can start with a nonzero offset.

```python
import anchorscad as ad

outline = (ad.PathBuilder().move((10, 0)).line((20, 0))
           .line((20, 8)).line((10, 8)).build())
bevel = ad.PathBuilder().move((-1, 0)).line((0, 1)).line((0, 8)).build()
part = ad.LinearExtrude(outline, profile=bevel)  # 8 mm high
sweep = ad.PathBuilder().move((0, 0)).line((-1, -90)).build()
elbow = ad.RotateExtrude(outline, profile=sweep, fn=96)
```

Start at height or angle zero. Profiles follow drawing order and can include
horizontal ledges and reverse steps for undercuts. The final coordinate
supplies `h` or `angle`. An explicit extent must agree with it. Avoid retracing
segments or creating self-intersecting surfaces.
A full turn requires matching end offsets. Sweeps beyond one turn, profiles
with contour modifiers, multiple outlines, holes, collapsed layers and contact
with the rotation axis are unsupported. The outline can close implicitly.
Profiled sweeps always use a polyhedron.

Profile sampling uses the renderer's attributes, then `fn`, then `profile_fn`.
Individual profile operations can override the sample count. Use `path_fn`
for the outline. Twist `slices` and angular resolution add samples between
profile points. Increase resolution for fast changes to avoid intersecting
side faces.

### Reusing a bevel profile

`BevelledProfile` builds an open path for the `profile` argument. Each end
can be square (zero radius), chamfered, or rounded. The following box has a
3 mm base chamfer and a 4 mm round at the top.

```python
from anchorscad_models.basic.bevelled_profile import BevelledProfile
from anchorscad_models.basic.box_side_bevels import BoxSideBevels

profile = BevelledProfile(h=20, r_base=3, chamfer_base=True, r_top=4).build()
box = BoxSideBevels((50, 30, 20), bevel_radius=6, profile=profile, fn=24)
```

For a full quarter circle, set the corresponding slope to zero. The base
slope defaults to 30 degrees and the top to zero. A positive slope adds a
straight tangent between the rounded edge and the end face. The radii must
fit within the height. The gallery example is `BoxSideBevels.bevelled_profile`.

### Anchoring to two named segments

Pass `profile=(segment, t)` to a named outline anchor or to `edge`. These points
share a height and sit on different sides of the same circular groove.

```python
maker, part = ad.LinearExtrude.example("twisted_groove")
a = part.at("front", 0.5, profile=("groove", 0.1))
b = part.at("front", 0.5, profile=("groove", 0.3))

elbow_maker, elbow = ad.RotateExtrude.example("recessed_elbow")
shoulder = elbow.at("crown", 0.2, profile=("entry", 0.5))
```

Both named examples include standard AnchorSCAD coordinate frames. The
linear example cuts through a 90° twist to expose the groove. The elbow
sweeps clockwise and shows the shoulders of a recess. If the desktop hides
non-printable parts, show the `anchor` region.

The frame's X axis follows the outline segment and Z points out of the
surface. Each parameter ranges from 0 to 1. At a corner, select the segment
whose tangent you want. These anchors use the continuous paths, so a coarse
mesh can differ slightly. Choose surviving edges away from trimmed corners.

`edge` still accepts a height or angle when it selects one point on the
analytic profile. A ledge or multiple offsets at the same position raises
`ValueError`. Use `profile=(segment, t)` to select the branch, or `apply_offset=False`
for the underlying outline.

See [two complete examples](docs/profiled_extrusions.py) for a box with
11 mm fillets and a 24-rib torus with major radius 36 mm and tube radius
`10 + sin(24 * theta)` mm, where `theta` is in radians.

### Supplying a different outline at each layer

Pass a subclass instance of `ad.PathFactory` in the usual `path` slot of
either extrusion. A factory owns the layer geometry and cannot be combined
with `profile=`. See [the complete ribbed tube factory](docs/path_factory.py).

```python
part = ad.LinearExtrude(RibbedTube(80), twist=90, scale=(1.2, 0.8), slices=120)
torus = ad.RotateExtrude(RibbedTube(360, ribs=24), path_fn=32)

frame = part.at("top", 0.5, r=0.37)
same_frame = part.at("edge", "top", 0.5, r=0.37)
shoulder = torus.at("azimuth", "top", az_angle=45, r=0.37)
```

Implement all three methods.

- `samples(attrs, *, twist=0, scale=(1, 1), slices=1)` yields required
  parameters in strictly increasing order from 0 through 1. Include corners,
  ledges and turning points. Python OpenSCAD can insert intermediate layers
  to meet the twist, angular and chord error settings.
- `layer(r)` returns `(position, path)` at any parameter in that interval.
  Position starts at zero and ends at the height in mm or sweep angle in
  degrees. It can repeat or reverse. The path describes one local outline.
  Keep segment names consistent across layers. For a full turn, return the same
  outline and named features at both endpoints so Python OpenSCAD can
  close the seam.
- `derivative(r, name, t)` returns `(dx/dr, dy/dr, dposition/dr)` at fixed
  segment name and parameter `t`, before twist, XY scaling or revolution.
  For a constant square swept linearly to height `H`, return `(0, 0, H)`.
  The outline provides the other tangent. Core applies the transforms to both.

Layer evaluation should be repeatable. Core queries the endpoints to determine
extent, and anchors can evaluate between rendered layers. Prefer `r=` for
undercuts. Height and angle lookups assume position is monotonic within each
sample interval and reject ambiguous matches. Factory anchors use named
segments and azimuth. Segment indices and arc-centre anchors are unsupported.

#### Keeping creases connected across layers

A factory can optionally name vertices that must connect between adjacent
layers. The [ribbed spiral example](docs/spiral_factory.py) marks both ends
of the tube arc where it meets the raised bead.

```python
def boundaries(self, r):
    return {"left": ("tube", 0), "right": ("tube", 1)}
```

Each key identifies a feature on a retained segment. The backend inserts
a vertex at `(segment, t)` if needed. Use distinct vertices in matching cyclic
order. The stitcher connects keys shared by both layers and restricts
nearest-point matching to the spans between those connections. When a
feature disappears, omit its key. With no common keys the usual stitching
applies. A full turn needs the same features at the same locations at
both endpoints.

The example winds the spiral 24 times over 12 ribs. The tube radius
varies from 45 to 55 mm. Use `path_fn` for the tube arc resolution in
the solid. The bead keeps 33 edges. Its section
approximates a round bead using the local tube radius at each slice.

### Using the analytic extrusion backend

Core imports curve, anchor and factory types exclusively through
`pythonopenscad.path`. Python OpenSCAD selects the implementation and
reports sweep support through `path.supports_extrusion()`.

Core requires Python OpenSCAD 3.0.4 or later for mixed 3MF colours and STL preview anchors.
Python OpenSCAD bundles compatible versions of Path and Lofter. Installing
Core brings in both through Python OpenSCAD, including support for factories
and offset profiles.

Python OpenSCAD builds these sweeps and compatible constant-section
polyhedron sweeps. Existing AnchorSCAD builders and anchors keep their
interfaces. Drawing operations use Path's line, circular arc, quadratic
and cubic Bézier evaluators for positions, directions and sampling. The
extrusion adapter reuses those curves and forwards the original call sites
when Path supports provenance. The Paths document still records the original
operations, their call sites, and the graph locations where the outlines are used.

Core retains construction constraints, per-operation sampling counts,
open-curve extrema queries, and its endpoint conventions. Non-planar spline callers keep compatibility evaluation.

Extrusion edge and azimuth anchors use analytic Path frames on supported
outlines. A factory anchor evaluates its outline at the requested parameter,
even between rendered layers. Profile anchors can select an exact named
curve parameter or a unique physical height or angle. On a ledge or an
undercut with multiple branches, select the profile segment and parameter.
Core still handles 3D placement and legacy anchor conventions, including
extrapolation and explicit tangent overrides.

Factories retain their requested sections. Python OpenSCAD can add sections
for angular or chord error, so a refined mesh can have more vertices than a
mesh built only from the requested schedule. Its normal calculation can
query named segments beyond those used by explicit AnchorSCAD anchors.
Supply a derivative where available. A missing derivative can be signaled
with `KeyError` or `NotImplementedError`, and that corner uses a face normal.
Direct preview and GLB use the supplied corner normals, including separate
normals on the two sides of a crease.

Only constant-section meshes retain a Core fallback for older installations,
contour trimming and collapsed scales. Layered meshes report missing backend
support at render time. They reject `trim_negx` and factory outlines with
non-round offsets. For direct ring stitching, use
`pythonopenscad_lofter.tesselate_between_paths` in place of the removed
`anchorscad.path_mesh` implementation.

### Inspect extrusion sections

Open the generated paths HTML and select a sweep. Step through its local
outlines before twist, scale and placement. The dashed reference shows the
first layer. On the sweep profile, click a point to jump to its layer. The
orange dot follows the selected position, with profile offset on the horizontal
axis and height or angle on the vertical axis. The axes scale independently.
Steps follow the sweep order, so two sides of a ledge can have
the same height. Factory steps show the factory parameter and height or angle.

Select a curve to highlight all its surviving pieces. The source call identifies
the original drawing operation. The profile call identifies the outgoing
profile segment, or the incoming segment at the final endpoint. Local files
link to VS Code when the document retains its location relative to the source.
Expand **Original paths and construction geometry** for the original diagrams.

Circular arcs and round joins remain arcs. Offset quadratic and cubic splines
use tangent-matched cubics with a sampled fit target of 0.001 mm. Where only
polygon geometry is available, the inspector labels it as a mesh without
assigning a speculative source. **Download SVG** saves the selected contour.

Run `python tools/sweep_preview.py` from an editable installation to generate
`build/sections.html` with a profiled crown and a rotational factory.

### Website path data

Runner writes `*.paths.json` alongside `*.paths.html` and records its relative
location in `path_json_file` in the gallery index. The preview script also writes
`build/sections.paths.json`. A viewer can read the JSON directly.

- `schemaVersion` is 1. The existing viewer fields are `htmlPath`, `width`,
  `height`, `matrix` (first SVG), `imageMeta.path_items` and `segmentMeta.segdict`.
  `pathMatrices` gives the six SVG transform coefficients per original path ID.
- `sweeps` contains each extrusion use with its name, kind, rotary flag, SVG
  view box (`view`), fit target in mm (`tolerance`) and ordered `layers`.
  Each layer has an original `pathId`, position (mm or degrees), total offset
  in mm and local `rings`. Factory layers include `parameter`. Keep array order
  even for repeated paths, ledges or decreasing position.
- Draw each ring with `M` plus its first piece's `start`, all piece `command`
  strings and `Z`. Coordinates already use SVG Y-down orientation. Group pieces
  by their ordered `ids` within a sweep. `sources` lists the original name,
  normalized file and line for each source, including both sides of a join.
- Profile sweeps link to `profilePathId`. Each `profile` entry has a `key` and
  SVG path `d`. Highlight the key matching the layer's `driverId`, show its
  `driver` source and place the marker at `profilePoint` (profile offset before
  adding any base offset, negated sweep position). No placement transform is
  needed. `sweepWarnings` lists any unavailable sweeps.

## `anchorscad_main()`
All AnchorSCAD shape modules should include the following lines at the end of the

 module. Running modules containing these lines will render and test the code for each shape class defined in the module.

```python
if __name__ == '__main__':
    ad.anchorscad_main()
```

By default, `ad.anchorscad_main()` does not write rendered files. However, if the `--write` command-line parameter is provided, files for each shape will be generated and placed in the "examples_out" directory in the current working directory. Alternatively, adding a module variable named `MAIN_DEFAULT` will change options defaults for `anchorscad_main()` so that files are written by default.

```python
MAIN_DEFAULT = ad.ModuleDefault(True)
```

`ad.anchorscad_main()` will also render a graph of the shape hierarchy if the `--graph_write` parameter is provided or `MAIN_DEFAULT` set to:

```python
MAIN_DEFAULT = ad.ModuleDefault(True, True, True)
```

or, to generate all example resources use:

```python
MAIN_DEFAULT = ad.ModuleDefault(all=True)
```

## CompositeShape
The `anchorscad.CompositeShape` class is the most commonly used base class, as it provides all the properties of an `anchorscad.Shape` class while also providing a scaffold for creating easy-to-use parameterized shapes with a complex shape hierarchy. In general, it's best to keep the complexity of a single `CompositeShape` class to a minimum and build a deeper hierarchy of simple `CompositeShapes` shapes.

## EXAMPLE_SHAPE_ARGS
To create example models, the `EXAMPLE_SHAPE_ARGS` class variable will be used to create a single "default" example when `anchorscad_main` or the `anchorscad_runner` is executed. The example below passes a size of (70, 50, 30) to the constructor of the `SquarePipe` shape when the example is created.

```python
class SquarePipe(ad.CompositeShape):
    ...
    EXAMPLE_SHAPE_ARGS = ad.args((70, 50, 30))
```

Having anchors rendered on the example shapes also provides a powerful diagnostic tool. It is supported by providing a list of `EXAMPLE_ANCHORS` to render. Results from the `anchorscad.surface_args` and `inner_args` functions can be used in the `EXAMPLE_ANCHORS` list. (Note: `inner_args()` will not render an anchor's parameters while `surface_args()` will).

AnchorSCAD supports multiple additional example shapes using the (unannotated) `EXAMPLES_EXTENDED` class variable containing a dictionary of "example name" keys with `anchorscad.ExampleParams` values.

# Shape Building
AnchorSCAD has a primary "Shape" type. To use a shape in AnchorSCAD, a name for the shape is **required**. A name is usually a string literal (str object) but can be any immutable, hashable, [repr](https://docs.python.org/3/library/functions.html#repr)-izable object, commonly a tuple of str and int if not a simple str object. Providing a "name" and a Mode to a shape results in a "NamedShape," and other optional attributes can be applied, like color, debug, or other inheritable attributes. An anchor can be applied to provide the orientation and position of the shape. A single instance of a shape could be used multiple times with a different name and `at()` location. Shapes are copied (if mutable) when added to a Maker. Below is an example of a simple Box shape being named and positioned.

![AnchorScad example2](https://raw.githubusercontent.com/owebeeone/anchorscad-core/main/assets/quick_start_maker.png)

A Maker is also an `anchorscad.Shape`. A Maker, in particular, is a builder of a node in a shape hierarchy, a collection of other Maker objects. Shapes can have 'anchors' that are used to create frames of reference, i.e., Anchors have both position and orientation. The anchors in a Maker are found by looking up the name specified in the anchor with the named shapes in the Maker itself, and then applying the remaining anchor attributes to the resulting entry. There is a special case that if omitted, the first shape need not be named in the anchor, this can occasionally lead to naming ambiguity but is especially useful in preserving anchor validity when adding nodes to the shape hierarchy.

Note that the evaluated form of an anchor is represented as an `anchorscad.GMatrix` type defined in AnchorSCAD's "linear" module (i.e., a [4x4 homogeneous matrix](https://www.brainvoyager.com/bv/doc/UsersGuide/CoordsAndTransforms/SpatialTransformationMatrices.html)). When adding another shape, you're actually adding another Maker. The `Maker.add_at()` allows the specification of where (position + orientation) is placed relative to the shape being modified.

Note the terms "shape" and "model" are used interchangeably since an AnchorSCAD model that consists of composing many "shapes" is itself also an AnchorSCAD "Shape".

An AnchorSCAD shape is a subclass of the `anchorscad.Shape` class. The constructor parameters are arbitrary and specific to the implemented shape. Most AnchorSCAD models use the Python dataclass or `anchorscad.datatree` decorators to simplify the generation of Shape classes.

## An Hello World / SquarePipe Example
The `anchorscad_models.basic.SquarePipe` model demonstrates the basic construction of a `CompositeShape`. The CompositeShape will likely be the most used base class in AnchorSCAD because most shapes are built from other shapes.

The resultant shape will consist of a Box with a smaller Box "hole" aligned at the centers, hence a "square pipe".

![AnchorScad example3](https://raw.githubusercontent.com/owebeeone/anchorscad-core/main/assets/quick_start_example3.png)

```python
import anchorscad as ad
EPSILON = 1.0e-3

@ad.shape
@ad.datatree
class SquarePipe(ad.CompositeShape):
    '''Pipe with box section consisting of an outer box with an 
    inner box hole.'''
    size: tuple = ad.dtfield(doc='Overall size of SquarePipe shape.')
    wall_size: float = ad.dtfield(5.0, 'Wall thickness of SquarePipe shape')

    EXAMPLE_SHAPE_ARGS = ad.args((70, 50, 30))
    EXAMPLE_ANCHORS = (ad.surface_args('face_centre', 5),
                       ad.surface_args('inner', 'face_centre', 2),)

    def build(self) -> ad.Maker:
        maker = ad.Box(self.size).solid('outer').at('centre')
        # Make the inner box slightly larger to stop tearing
        # when rendered.
        inner_size = (
            self.size[0] - 2 * self.wall_size,
            self.size[1] - 2 * self.wall_size,
            self.size[2] + EPSILON
        )
        maker2 = ad.Box(inner_size).hole('hole').at('centre')
        maker.add_at(maker2, 'centre')
        return maker

    @ad.anchor('Inner hole.')
    def inner(self, *args, **kwds):
        # Make Z axis point out in holes.
        return self.maker.at('hole', *args, **kwds) * ad.ROTX_180

MAIN_DEFAULT = ad.ModuleDefault(True)  # Set default for --write
if __name__ == '__main__':
    ad.anchorscad_main()
```

The `build()` function (called by the dataclass/datatree generated constructor) after the constructor has populated the instance fields is used to create the composite shape then return the Maker object. The returned shape will have its anchors exposed as the CompositeShape object's anchors.

AnchorSCAD modules should call `ad.anchorscad_main()` as its main function call. (use the --write command line argument or add a `MAIN_DEFAULT=ad.ModuleDefault(True)` definition in the module to generate the .scad files in the "examples_out" directory.)  When the module is run as a main program, it will identify all shapes decorated with the `@ad.shape` function and execute and render the shapes with the configured example parameters. These shape python modules can still be imported by other shape python modules to allow for complex multi-python module hierarchical shapes.

Defining shape-specific anchors is done using the `@ad.anchor` as shown with the "inner(self, *args, **kwds)" function. The function name becomes the anchor name. In this case, "inner" anchor references the 'hole' shape within the maker's frame of reference and rotates along the X-axis so that the resulting surface anchor has the Z-axis pointing out of the shape's surface, which is the AnchorSCAD convention.

The `maker.add_at()` function is used to anchor a shape at an anchor point in the maker. Chaining `.add_at()` calls is possible since the return value is the maker object being called, but chaining `.add_at()` calls is not always desirable.

Running the SquarePipe shape will result in a "physical" file that does not contain 
anchors i.e. (anchorcad_SquarePipe_default_part-default_physical_example.scad). This
file is show below.:

```scad
// Start: lazy_union
default_5_default_5();
// End: lazy_union

// Modules.

// 'PartMaterial undef-default - default 5.0'
module default_5_default_5() {
  // 'None : _combine_solids_and_holes'
  union() {
    // '_combine_solids_and_holes'
    difference() {
      // 'default : _combine_solids_and_holes'
      union() {
        // 'outer'
        multmatrix(m=[[1.0, 0.0, 0.0, -35.0], [0.0, 1.0, 0.0, -25.0], [0.0, 0.0, 1.0, -15.0], [0.0, 0.0, 0.0, 1.0]]) {
          // 'outer : _combine_solids_and_holes'
          union() {
            // 'outer'
            cube(size=[70.0, 50.0, 30.0]);
          }
        }
      }
      // 'default'
      multmatrix(m=[[1.0, 0.0, 0.0, -30.0], [0.0, 1.0, 0.0, -20.0], [0.0, 0.0, 1.0, -15.0005], [0.0, 0.0, 0.0, 1.0]]) {
        // 'hole : _combine_solids_and_holes'
        union() {
          // 'hole'
          cube(size=[60.0, 40.0, 30.001]);
        }
      }
    }
  }
} // end module default_5_default_5
```

# Multi-Material and Multi-Part Models
A single physical part can contain several material regions. The gallery runner
writes a 3MF with those regions kept together and an STL with the printable
solids merged. Reference anchors stay outside the printable build in portable
3MF files. See the [multi-material guide](https://github.com/owebeeone/anchorscad-core/blob/main/docs/multi_material.md)
for slicer settings and how to include visible, nonprintable references.

[See how to keep holes when composing shapes.](https://docs.google.com/document/d/1dzWQPXcKU3TKnAUiqt6m0hTi0N4WW7o3GempQX9IVjQ/edit?usp=sharing)



## Tangent anchors on a linear extrusion

Use the default edge anchor to keep its local Y axis upright. For a mounting face that follows both twist and taper, enable both alignment flags. Here the attachment point is three quarters of the way up the example extrusion.

```python
import anchorscad as ad

args, kwargs = ad.LinearExtrude.EXAMPLE_SHAPE_ARGS
shape = ad.LinearExtrude(*args, **kwargs)
frame = shape.at("curve", 0.5, rh=0.75, align_twist=True, align_scale=True)
print(frame)
```

X follows the contour parallel to the extrusion's own XY plane. Z is normal to the smooth swept surface, with its sign determined by path direction. Y completes the tangent plane. The frame rotates with the model. A collapsed edge has no unique tangent.

## Gallery rendering

The example runner uses Python OpenSCAD with Manifold by default. The standard installation includes the mesh and 3MF writers. Run the following command from a Core source checkout with Graphviz on your PATH. Select the external OpenSCAD executable with `--mesh-backend openscad`.

```sh
python -m anchorscad.runner.anchorscad_runner src/anchorscad_models/tutorial
```

For each example or part, `generate_resources` reuses the same rendered regions
for all requested outputs. The main Manifold STL preview includes anchor
arrows and labels as ordinary mesh geometry. **Use the physical part STL
for printing** to exclude those references. 3MF preserves materials, mixed
colours and reference geometry. Add `--gen-glb` for GLB files, which 3D viewers can open.

- **Windows** generates coloured PNGs in memory without opening a window.
- **Linux and macOS** use a hidden OpenGL window for PNGs. On a machine without
  a graphical display, add `--no-gen-png` to generate SCAD and meshes only.

The `--no-gen-stl` and `--no-gen-3mf` switches work with either backend.
Direct rendering never launches the OpenSCAD executable.
