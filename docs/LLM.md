## AnchorSCAD LLM Authoring Guide

Purpose: concise rules for generating new AnchorSCAD models that compile and match repo conventions.

## Golden rules
- **Base class**: Every model is a `@ad.shape` + `@ad.datatree` class extending `ad.CompositeShape`.
- **Single source of truth**: Prefer `ad.ShapeNode(..., prefix='x_')` with derived fields over passing params in `build()`. Avoid mapping dicts and `expose_all` unless strictly needed.
- **Minimal anchors**: Rely on maker’s first-shape anchors (`top`, `base`, `surface`). Only add custom anchors that provide new semantics (e.g., `inner_surface`).
- **Use `surface`**: Prefer `'surface'` anchors for placement over manual `rotZ`/translations when possible.
- **Name everything**: Give stable names to entries (e.g., `'outer'`, `'inner'`) so downstream models can anchor to them.
- **Epsilon**: Slightly overlap holes (`t + 2*epsilon`) to avoid coplanar tearing in previews.

## File layout and naming
- Place models under `anchorscad-core/src/anchorscad_models/<category>/<Name>.py`.
- Class name is PascalCase; file name matches class.

## Parameters and fields
- Define user parameters with `ad.dtfield(...)`. Keep defaults sensible; document units (mm).
- Compute derived fields (e.g., radii, heights) with `self_default=lambda s: ...`.
- Add rendering facets `fn` when curves are present.

Example (from Eyelet):
```python
import anchorscad as ad

@ad.shape
@ad.datatree
class Eyelet(ad.CompositeShape):
    # User params
    t: float = ad.dtfield(1.5, 'Thickness (mm)')
    hole_d: float = ad.dtfield(5.0, 'Hole diameter (mm)')
    edge: float = ad.dtfield(1.5, 'Margin from hole to edge (mm)')
    fn: int = ad.dtfield(128)
    epsilon: float = ad.dtfield(0.01)

    # Derived
    inner_r: float = ad.dtfield(self_default=lambda s: s.hole_d / 2)
    outer_r: float = ad.dtfield(self_default=lambda s: s.inner_r + s.edge)
    inner_h: float = ad.dtfield(self_default=lambda s: s.t + 2 * s.epsilon)
    outer_h: float = ad.dtfield(self_default=lambda s: s.t)

    # Nodes
    outer_cyl_node: ad.Node = ad.ShapeNode(ad.Cylinder, prefix='outer_')
    inner_cyl_node: ad.Node = ad.ShapeNode(ad.Cylinder, prefix='inner_')

    EXAMPLE_SHAPE_ARGS = ad.args()
    EXAMPLE_ANCHORS = ()

    def build(self) -> ad.Maker:
        maker = self.outer_cyl_node().solid('outer').at('centre')
        maker.add_at(self.inner_cyl_node().hole('inner').at('centre'), 'centre')
        return maker
```

## Shape nodes
- Prefer prefix-only binding; let node fields be discovered by prefix.
```python
outer_cyl_node: ad.Node = ad.ShapeNode(ad.Cylinder, prefix='outer_')
inner_cyl_node: ad.Node = ad.ShapeNode(ad.Cylinder, prefix='inner_')
glue_cone_node: ad.Node = ad.ShapeNode(ad.Cone, prefix='glue_')
```

## Building a CompositeShape
- Start with a solid (or cage) base; add holes and composites with `maker.add_at`.
- Use named entries for anchoring.
```python
def build(self) -> ad.Maker:
    maker = self.outer_cyl_node().solid('outer').at('centre')
    maker.add_at(self.inner_cyl_node().hole('inner').at('centre'), 'centre')
    return maker
```

## Placement with surface anchors
- Prefer placing features using `surface` anchors for concise radial patterns.
```python
for i in range(self.glue_count):
    angle = self.glue_angle_offset + i * 360.0 / self.glue_count
    maker.add_at(
        self.glue_cone_node().hole(('glue', i)).at('surface', 0, tangent=False, rh=1),
        'outer', 'surface', self.outer_h, angle,
        tangent=False,
        # radius_delta shifts radially relative to the cylinder’s radius
        # e.g. self.glue_radius - self.outer_r
        radius_delta=self.glue_radius - self.outer_r,
    )
```

## Anchors
- Do not duplicate default anchors (`top`, `base`, `surface`) from the first maker entry.
- Add custom anchors only when needed, e.g. inner surfaces:
```python
@ad.anchor('Inner surface anchor (normal outward)')
def inner_surface(self, *args, **kwds):
    return self.maker.at('inner', 'surface', *args, **kwds) * ad.ROTX_180
```

## Examples and entry points
- Provide `EXAMPLE_SHAPE_ARGS = ad.args(...)` and keep `EXAMPLE_ANCHORS` minimal.
- Optionally set `MAIN_DEFAULT=ad.ModuleDefault(all=True)` and script guard for quick runs.
```python
EXAMPLE_SHAPE_ARGS = ad.args()
EXAMPLE_ANCHORS = ()

MAIN_DEFAULT = ad.ModuleDefault(all=True)

if __name__ == '__main__':
    ad.anchorscad_main()
```

## Style principles
- Small, readable `build()`; prefer clear variable names over comments.
- Minimize `if`/`switch`; push variability into data/fields.
- Avoid enums when classes/fields can encapsulate meaning.
- Keep public API typed and stable.

## Minimal template
```python
import anchorscad as ad

@ad.shape
@ad.datatree
class ModelName(ad.CompositeShape):
    # Params
    fn: int = ad.dtfield(64)
    epsilon: float = ad.dtfield(0.01)

    # Derived
    # derived_field: float = ad.dtfield(self_default=lambda s: ...)

    # Nodes
    # node_name: ad.Node = ad.ShapeNode(SomeShape, prefix='node_')

    EXAMPLE_SHAPE_ARGS = ad.args()
    EXAMPLE_ANCHORS = ()

    def build(self) -> ad.Maker:
        # maker = self.node_name().solid('part').at('centre')
        # ... add_at(...) ...
        # return maker
        return ad.Box([1,1,1]).solid('placeholder').at('centre')
```

## Common pitfalls
- Coplanar faces between solids and holes cause preview tearing; extend holes with `epsilon`.
- Forgetting names for maker entries breaks downstream anchoring.
- Over-specifying anchors: default anchors already exist on the first maker shape.


### Choosing the right template
- **Basic composite model**: `anchorscad-core/src/anchorscad/template.py`
  - Use when building straightforward models from primitives (Box, Cylinder, Cone, etc.).
  - Parameters are plain fields; derived fields and a single `ShapeNode` example show typical composition.
  - Good starting point for most solids/holes without advanced injection.

- **Typed/injectable node model**: `anchorscad-core/src/anchorscad/template_with_dt_node.py`
  - Use when you want the `ShapeNode` itself to be configurable/injectable (typed node field).
  - Suitable for patterns where a parent or factory supplies the node (e.g., swapping primitives or presets).
  - Keeps the model agnostic of node parameterization details.

- **Extrusion/path-based model**: `anchorscad-core/src/anchorscad/template_with_extrusion.py`
  - Use for profiles that are extruded, swept, or revolve-derived.
  - Demonstrates a datatree `Path` builder and `LinearExtrude` composition.
  - Ideal for logos, handles, tracks, or any 2D-to-3D workflows.


