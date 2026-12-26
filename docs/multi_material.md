# Multi-Material and Multi-Part Support in AnchorSCAD

## Introduction
The example runner writes multi-material 3MF directly through Python OpenSCAD.
Each printable part can contain several named material regions in a shared coordinate system.
The top-level lazy union keeps those regions separate until export. No external OpenSCAD
installation or experimental preference is required for this path.

The main preview includes reference geometry such as coordinate anchors. Portable
3MF stores these references outside the printable build, so some readers hide them.
STL combines the printable solids and loses material information. For a physical
part alone, use its individual output file.

If you render the generated SCAD with the external OpenSCAD backend, use a build
that supports the experimental `lazy-union` option for separate regions.



## Part, Material, and MaterialMap Classes
AnchorSCAD uses three core classes to manage multi-part and multi-material rendering:

1.  **`anchorscad.Part`**: Defines a distinct part of the model. It has a `name` and a `priority`. Parts allow grouping related shapes. By default, shapes belong to the `DEFAULT_PART`.
2.  **`anchorscad.Material`**: Defines a material assigned to a shape. It includes a `name`, `priority`, and a `kind` (typically `PHYSICAL_MATERIAL_KIND` or `NON_PHYSICAL_MATERIAL_KIND`). By default, shapes use `DEFAULT_EXAMPLE_MATERIAL`.
3.  **`anchorscad.MaterialMap`**: Allows remapping materials for shapes within a specific context, useful for reusing designs with different material assignments.

Internally, the renderer uses a `PartMaterial` combination to track each geometric entity.

### Priority and Volume Conflict Resolution ("Curing")

When different parts or materials overlap in space, AnchorSCAD resolves conflicts using priorities. The resolution happens based on the combined `PartMaterial` priority:

*   **Part Priority First**: Parts with higher priority take precedence over parts with lower priority.
*   **Material Priority Second**: Within the same Part priority, materials with higher priority take precedence over materials with lower priority.

During rendering, if a `PartMaterial` combination (A) has a higher priority than another `PartMaterial` combination (B), and B's material `kind` is `PHYSICAL_MATERIAL_KIND`, the volume of A will be subtracted from the volume of B using the OpenSCAD `difference()` operation. This prevents overlapping volumes for distinct physical parts/materials.

### Physical vs. Non-Physical Materials

Materials with `kind=NON_PHYSICAL_MATERIAL_KIND` (like the default `COORDINATES_MATERIAL` used for anchors) are excluded from the volume subtraction process. They can overlap with physical parts and are typically used for non-printable elements like:
*   Visual aids (e.g., example anchors)
*   Slicer modifiers (e.g., support blockers/enforcers, variable infill regions)

These non-physical parts are often rendered as separate objects in the final output file (e.g., 3MF).

### Default Parts and Materials

All example shapes are generated with the part named `"default"` (priority 5.0) and the material named `"default"` (priority 5.0). Example anchors are rendered with the part `"default"` and the material named `"anchor"` (which is non-physical).


## Rendering Multi-Part/Multi-Material Models
Parts and Materials can be assigned to a model using the `.part()` and `.material()` attribute functions, respectively. The model below is a simple "sphere on box". The box and sphere are assigned different materials, and both belong to the default part.

Notably, the `box` material is given a higher priority (10) than the `sphere` material (9). Since both belong to the same default part (priority 5), the material priority dictates the conflict resolution. The box volume will be subtracted from the sphere volume where they overlap.

The EXAMPLE_ANCHOR is rendered using the "anchor" material and hence will have both the box
and sphere removed.

```python
@ad.shape
@ad.datatree
class MultiMaterialTest(ad.CompositeShape):
    '''
    A basic test of multi-material support. Basically a box with a sphere on top.
    The box and sphere are different materials.
    '''
    xy: float=30
    z: float=10
    
    size: tuple=ad.dtfield(
        doc='The (x,y,z) size of ShapeName',
        self_default=lambda s: (s.xy, s.xy, s.z))
    
    # A node that builds a box from the size tuple. See:
    # https://github.com/owebeeone/anchorscad/blob/master/docs/datatrees_docs.md
    box_node: ad.Node=ad.dtfield(ad.ShapeNode(ad.Box, 'size'))
    
    sphere_r: float=ad.dtfield(self_default=lambda s: s.xy/2)
    
    shpere_node: ad.Node=ad.dtfield(ad.ShapeNode(ad.Sphere, prefix='sphere_'))
    
    EXAMPLE_SHAPE_ARGS=ad.args(xy=20, z=10)
    EXAMPLE_ANCHORS=(
        ad.surface_args('sphere', 'top'),)

    def build(self) -> ad.Maker:
        
        box_shape = self.box_node()
        maker = box_shape.solid('box') \
                .material(ad.Material('box', priority=10)) \
                .at('face_centre', 'base', post=ad.ROTX_180)
        maker.add_at(
            self.shpere_node()
                    .solid('sphere')
                    .material(ad.Material('sphere', priority=9))
                    .at('top', rh=1.4),
            'face_centre', 'top')

        return maker
```

The following OpenSCAD code is generated from the `MultiMaterialTest` example. AnchorSCAD's `PartMarterialResolver` processes the shapes based on their assigned parts and materials, applying priority rules.

Key points about the generated code:
*   **Modular Structure:** The code defines separate `module` blocks for each unique combination of `PartMaterial` encountered. The module names follow the pattern `<part>_<part_priority>_<material>_<material_priority>` (with potentially `_cured` or `_non_physical` suffixes), making it easier to identify the origin of each geometric piece.
*   **Curing:** The `default_5_sphere_9_cured` module demonstrates the conflict resolution. Because the `box` material (priority 10) is higher than the `sphere` material (priority 9) within the same `default` part (priority 5), the `default_5_box_10` module's geometry is subtracted from the `default_5_sphere_9` module's geometry using `difference()`.
*   **Non-Physical Parts:** The `default_5_non_physical_20_non_physical_non_physical` module corresponds to the default `EXAMPLE_ANCHOR` specified in the Python code, which uses the non-physical `COORDINATES_MATERIAL` (`anchor`, priority 20). It appears as a separate entity.
*   **Lazy Union:** The top-level `lazy_union` section simply calls the relevant modules. This structure, combined with OpenSCAD's experimental feature, allows generating a 3MF file containing multiple, individually addressable models (the box, the cured sphere, and the non-physical anchor).

```openscad
// Start: lazy_union
default_5_box_10();
default_5_sphere_9_cured();
default_5_non_physical_20_non_physical_non_physical();
// End: lazy_union

// Modules.

// 'PartMaterial undef-default - box 10'
module default_5_box_10() {
  // 'None : _combine_solids_and_holes'
  union() {
    // 'default : _combine_solids_and_holes'
    union() {
      // 'box'
      multmatrix(m=[[1.0, 0.0, 0.0, -10.0], [0.0, 1.0, 0.0, -10.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]]) {
        // 'box : _combine_solids_and_holes'
        union() {
          // 'box'
          cube(size=[20.0, 20.0, 10.0]);
        }
      }
    }
  }
} // end module default_5_box_10

// 'PartMaterial undef-default - non_physical 20 non-physical'
module default_5_non_physical_20_non_physical_non_physical() {
  // 'None : _combine_solids_and_holes'
  union() {
    // 'default : _combine_solids_and_holes'
    union() {
      // 'sphere_non_physical'
      multmatrix(m=[[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 19.0], [0.0, 0.0, 0.0, 1.0]]) {
        // 'sphere_non_physical : _combine_solids_and_holes'
        union() {
          // 'sphere_non_physical'
          sphere(r=10.0);
        }
      }
    }
  }
} // end module default_5_non_physical_20_non_physical_non_physical

// 'PartMaterial undef-default - sphere 9'
module default_5_sphere_9() {
  // 'None : _combine_solids_and_holes'
  union() {
    // 'default : _combine_solids_and_holes'
    union() {
      // 'sphere'
      multmatrix(m=[[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 14.0], [0.0, 0.0, 0.0, 1.0]]) {
        // 'sphere : _combine_solids_and_holes'
        union() {
          // 'sphere'
          sphere(r=10.0);
        }
      }
    }
  }
} // end module default_5_sphere_9

// 'PartMaterial undef-default - sphere 9'
module default_5_sphere_9_cured() {
  difference() {
    default_5_sphere_9();
    default_5_box_10();
  }
} // end module default_5_sphere_9_cured
```

### Physical vs. Combined Output

AnchorSCAD can also generate output containing *only* the physical parts. This is useful if the non-physical elements (like anchors or slicer modifiers) are not desired in the final geometry file sent to the slicer.

The "physical" output file's `lazy_union` section would omit calls to modules generated from non-physical materials. Note the absence of the `default_5_non_physical_20_non_physical_non_physical()` call below compared to the full output shown previously:

```openscad
// Start: lazy_union
default_5_box_10();
default_5_sphere_9_cured();
// End: lazy_union
... rest of definitions
```

## Components

A component says which thing a shape belongs to, such as a part on a circuit
board. It is separate from its part and material, and is only a label: it never
changes the geometry.

```python
import anchorscad as ad

c1 = ad.Component('power/C1', 'C1', {'value': '100nF'})
maker = ad.Box([2, 1, 1]).solid('c1').component(c1).at()

ontology = ad.Ontology((
    ('power/C1', 'decoupling'),
    ('power/C1', 'ceramic capacitor'),
    ('ceramic capacitor', 'capacitor')))
model = ad.render(maker, ontology=ontology).rendered_shape
```

- The first value is the id, which is unique in the model. The label and data are
  optional. `.component('power/C1')` is enough when there is only an id.
- A label covers everything inside the shape. Shapes with the same id become one
  component, wherever they are.
- A component can't contain a different one. That is an error, and so is giving
  one id two descriptions.
- An intersection, hull or Minkowski sum can't mix components. Label the result.
- A hole has no component.

An ontology links names to broader ones. A name can have several, but the links
can't form a loop. Names don't have to be component ids. For an example, set
`EXAMPLE_ONTOLOGY`, or `ontology` in its `ExampleParams`.

3MF and GLB files store both. Write GLB with `generate_resources(model,
glb="board.glb")`, or `--gen-glb` in the example runner. `PicoBoard` has a
`components` example.

## Slicer support

For printing, open the physical 3MF for the part you want to fabricate. Keep
the material meshes together as one object with multiple parts if your slicer
asks. Check each region's filament assignment and inspect the sliced preview.
A material name identifies a design region, not a specific printer slot.

![OrcaSlicer preview of the multi-material example](assets/multu-material-examp.png?raw=true)

To inspect reference geometry in a slicer, request nonprintable build items
explicitly. The following example uses the combined model, which retains
the anchors. The default runner writes portable files instead.

```python
import anchorscad as ad
from pythonopenscad import generate_resources

maker, _ = ad.LinearExtrude.example()
model = ad.render(maker).rendered_shape
generate_resources(model, three_mf="with-anchors.3mf", slicer_references=True)
```

OrcaSlicer and PrusaSlicer can display these separate references while excluding
them from toolpaths. Verify printability in the slicer before printing, especially
if importing into other tools. For Orca project templates and explicit filament
mapping, see [Python OpenSCAD](https://github.com/owebeeone/pythonopenscad).
