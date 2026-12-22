# Release notes

## 0.3.0

- The example runner now generates PNG, STL, 3MF and SCAD through Python OpenSCAD by default. Use `--mesh-backend openscad` for the external executable or `--no-gen-png` for a headless mesh build.
- Set both `align_twist=True` and `align_scale=True` on a LinearExtrude edge anchor to follow the surface while keeping X parallel to the model's XY plane. Default anchors retain their orientation.
- Improved extrusion geometry, offsets, path winding, clipping, lazy shape binding and support for SVG paths.
- Fixed runner startup without PYTHONPATH, source copying in new galleries and SVG source paths in installed environments.
- Restored standalone model imports for the fan grille, Raspberry Pi cases and resin funnel. Included the missing 9g screw dimensions for rocker switch examples.
- Requires Python OpenSCAD 2.4.0 or newer. The minimum Python version remains 3.10.
