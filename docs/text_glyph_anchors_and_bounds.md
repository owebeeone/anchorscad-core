# Follow-up: Glyph anchors and text bounds

Add glyph-level anchors to AnchorSCAD Core's `Text` shape so a model can attach
other geometry directly to the outline of a particular shaped glyph. Provide
accurate ink bounding boxes for each glyph and for the whole text run.

`Text.render` in [core.py](../src/anchorscad/core.py) builds a Python OpenSCAD
`Text`, applies an optional `Offset`, and extrudes it with `Linear_Extrude`.
The current `default` anchor selects rear, centre, or front depth. The direct
Python OpenSCAD text renderer uses HarfBuzz to shape and position glyphs and
fontTools to read line, quadratic Bézier, and cubic Bézier segments. It flattens
those segments into polygon contours. The native OpenSCAD path delegates
`text()` to the direct renderer.

## Design notes

- Investigate a shared scan of the positioned outlines before flattening.
  Preserve each shaped glyph instance, its HarfBuzz cluster and source mapping,
  and the identities of its contours and segments. Repeated glyphs have distinct
  placements. Ligatures can span several source characters, and combining marks
  can share a source cluster with another glyph.
- Use the selected contour segment and its parameter `t` to evaluate the
  outline point and tangent for the anchor. Include inner contours and define
  how corners or zero tangents affect orientation. Place the anchor using the
  same text alignment, glyph offsets, spacing, and extrusion depth as the
  rendered shape.
- Compute ink bounds from endpoints and interior axis extrema of the final
  positioned line and Bézier segments. The union of nonempty glyph ink bounds
  gives the text-wide ink bounds before outline offset. Keep advance and
  baseline metrics available separately. Whitespace can advance the layout
  while supplying no ink box or outline anchor. Define an empty result for an
  empty or all-whitespace run.
- Specify which geometry is being measured or anchored when an outline offset
  is applied. Offset can shrink, merge, or remove contours and can obscure
  per-glyph ownership. Document when a box describes the analytic glyph outline
  or the tessellated, offset rendered geometry. For 3D bounds, use the rendered
  rear and front planes as the Z extents. Confirm what can be reused from the
  current renderer before proposing dependency changes or choosing an API.

## Acceptance examples

- With a fixed font, anchor to either `O` in `OO`. The two instances share a
  glyph ID and have distinct positions. An anchor on an inner contour follows
  the hole's curve and tangent.
- With a font that shapes `fi` as a ligature, select its one shaped glyph and
  retain its source span. Verify source mapping for a decomposed combining mark
  in a fixture that emits it as a separate glyph.
- In `A A`, the space advances the second glyph and has no outline anchor or
  ink box. A whitespace-only run has layout metrics and no ink bounds.
- With centred text and a glyph whose Bézier extrema fall between segment
  endpoints, verify the per-glyph bounds against the positioned curve and the
  text-wide box against their union. Check that extrusion gives the expected
  rear and front Z extents and that an outline offset reports bounds for the
  documented geometry.

## Historical context for profiled extrusion normals

The notes below predate the shared sweep backend. Python OpenSCAD and
AnchorSCAD Desktop now support supplied corner normals, and GLB export
preserves them. The comparison procedure remains useful for regression
testing. Glyph anchors and bounds remain a separate proposal.

### Original design notes

Carry Core's extrusion profiles into Python OpenSCAD's future curve-aware
rendering layer so it can compute normals from the surface it generates. A
profile is a secondary path of signed outline offset versus linear height or
sweep angle. Core's separate `PathFactory` interface supplies a local outline
and sweep derivatives at a given layer.

In [extrude.py](../src/anchorscad/extrude.py), `_surface_parameters` supplies
the outline tangent, the outline normal scaled by the profile's offset
derivative (lateral drift), and the sweep-position derivative. `_linear_frame`
incorporates twist and taper, while `_rotated_frame` incorporates angular sweep.
Both use `_surface_axes` to compute the outward normal from the cross product
of the resulting surface tangents. Use these calculations as the reference for
matching renderer normals to the profiled surface. Glyph anchors and bounds can
proceed independently.

Both the AnchorSCAD Desktop viewer and the Python OpenSCAD viewer must receive
and shade with the analytic normals computed for the generated extrusion.
Python OpenSCAD's `Model.from_manifold` already reads normal channels. Its GLB
writer currently omits `NORMAL` and merges property splits for uniform
materials. Desktop currently derives face normals from shader position
derivatives. Preserve analytic normal data through the applicable direct
viewer, native worker and loader, and GLB handoffs. Keep geometric connectivity
separate from shading vertex splits so hard edges and flat caps retain their
own normals. Apply the normal transform and renormalize in shading space.

Both viewers should let the user turn supplied normals off and back on.
Use each viewer's existing geometry-derived shading when supplied normals
are disabled or absent. Hold the mesh, camera, materials, and lighting fixed
when toggling so the user can inspect changes in curvature shading and check
hard edges and flat caps.

For acceptance, use a curved, profiled extrusion with twist or taper,
intentional corners, and flat caps. Compare sampled normals received by both
viewers with Core's outward analytic normals in the same coordinate space
within a stated angular tolerance. In each viewer, render the same model with
supplied normals enabled, toggle them off to verify geometry-derived shading,
and toggle them back on to verify that the original analytic shading returns.
Compare the curved walls and check that deliberate corners stay sharp and caps
stay flat in both modes. With normals absent, verify that shading matches the
disabled mode. If the GLB path is exercised, verify that `NORMAL` survives
export and import, including distinct normals at coincident wall and cap vertices.
