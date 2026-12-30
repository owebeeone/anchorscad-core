# Release notes

## 1.0.2

- Restore anchors in Runner’s main Manifold STL preview. Physical part STLs
  still exclude references and remain suitable for printing.
- Require Python OpenSCAD 3.0.4 or later to preserve mixed colours in 3MF
  and correct opaque GLB rendering.

## 1.0.1

- The WYRED ESP32-S31 example groups components by type and electrical net and exposes the four copper layers separately.
- Require Python OpenSCAD 3.0.2 or later for faster mesh comparisons during multi-region rendering.

## 1.0.0

- Linear and rotational extrusions support offset profiles and path factories. Named anchors use analytic frames and can address positions between layers.
- Inspect profile and factory sections in the path HTML, including the driving profile and original drawing calls. Runner also writes a companion JSON document for the gallery.
- Request GLB with `--gen-glb` on the Manifold backend to preserve component metadata, colours and smooth and sharp shading.
- Installation requires Python OpenSCAD 3.0.1 or later and AnchorSCAD Linear 0.2 or later. Replace the retired LinearFlexExtrude with LinearExtrude and a profile. The point-contact rotation examples use the polygon route because the analytic backend requires an edge along the axis.
- The add-between placement helper places each named end at its corresponding target. Check models that compensated for reversed ends.

## 0.4.0

- Core now owns the models previously duplicated in AnchorSCAD. The cases and homewares namespaces also accept models from separate editable checkouts. When upgrading an installation with overlapping copies, remove the old models package before reinstalling Core.
- Raspberry Pi cases support optional M2.5 base mounting screws. Board mounting holes now cut through the full board thickness.
- Added 9g-a screw dimensions and fixed the zero-length tap cage for fully through-drilled holes. CountersunkScrew now defines its own top anchor at the screw head. To retain the previous cage orientation, use `at("screw_cage", "top")`.
- Added the ice-cube grid box and a lower-resolution curtain-end preview. Retained the large rocker switch example and enabled its STL output.

## 0.3.0

- The example runner now generates PNG, STL, 3MF and SCAD through Python OpenSCAD by default. Use `--mesh-backend openscad` for the external executable or `--no-gen-png` for a headless mesh build.
- Set both `align_twist=True` and `align_scale=True` on a LinearExtrude edge anchor to follow the surface while keeping X parallel to the model's XY plane. Default anchors retain their orientation.
- Improved extrusion geometry, offsets, path winding, clipping, lazy shape binding and support for SVG paths.
- Fixed runner startup without PYTHONPATH, source copying in new galleries and SVG source paths in installed environments.
- Restored standalone model imports for the fan grille, Raspberry Pi cases and resin funnel. Included the missing 9g screw dimensions for rocker switch examples.
- Requires Python OpenSCAD 2.4.0 or newer. The minimum Python version remains 3.10.
