See [anchorscad-core](https://github.com/owebeeone/anchorscad-core)  for up-to-date docs.

Added in this announcement:

1. Pip install - `pip install anchorscad-core`
2. `Render to STL with the new PythonOpenSCAD integration of manifold3d`
3. `Viewer to view meshes directly with glorious colour`
4. `Multi-part and Multi-material docs updated`

Python OpenSCAD renders both `hull()` and `minkowski()` directly through Manifold for 2D profiles and 3D solids.

[anchorscad-core](https://github.com/owebeeone/anchorscad-core) is the new home for AnchorSCAD "core" work. Many of the models in the original [anchorscad](https://github.com/owebeeone/anchorscad) repo have been moved into  a [anchorscad-core](https://github.com/owebeeone/anchorscad-core) but not all and so [anchorscad](https://github.com/owebeeone/anchorscad) remains with somewhat less general or very specific models. I plan to clean it up and release it to PyPI sometime but not yet.



Okay, here's a draft expanding on your `post.md` points, suitable for a Reddit post on r/openscad. Remember to replace the placeholder with your actual viewer screenshot link!

---

**Title:** Announcing AnchorSCAD-Core 2.0.3: Python 3D Modeling API with Direct Mesh Viewing & Multi-Part Support!

I'm excited to announce a new release of [**AnchorSCAD-Core (v0.2.0)**](https://github.com/owebeeone/anchorscad-core), an "anchor" based Python library for creating 3D models. AnchorSCAD is a low boilerplate library for creating parameterized 3D `Shape`s, which can then generate OpenSCAD files or, new in this version, **directly render 3D meshes**!

This release brings several major improvements:

1.  **Easy Installation via Pip:** Getting started is now simpler than ever:
    ```bash
    pip install anchorscad-core
    ```
    ([Installation Guide](https://github.com/owebeeone/anchorscad-core/blob/main/docs/InstallingAnchorSCAD.md))

2.  **Direct Mesh Rendering (STL/Viewer):** Thanks to the integration with the latest [PythonOpenSCAD](https://github.com/owebeeone/pythonopenscad) and the powerful `manifold3d` library, AnchorSCAD can now generate `.stl` files and render meshes **directly**, without needing OpenSCAD installed for many common visualization and export tasks! The goal here is automating workflows for multi-part / multi-material models but that's in the pipeline.

3.  **Built-in Mesh Viewer (`ad_viewer`):** You can now quickly view your models, specific parts, or materials directly from the command line using the new `ad_viewer.py` tool. It even displays models with color!
    ```bash
    # Example: View the default 'Sphere' shape from the core library
    python -m anchorscad.ad_viewer --module anchorscad --shape Sphere
    
    # Example: View a more complex model from the models repo
    python -m anchorscad.ad_viewer --module anchorscad_models.cases.rpi.rpi5 --shape RaspberryPi5Case 
    ```
    *(See the [README section on `ad_viewer`](https://github.com/owebeeone/anchorscad-core/blob/main/README.md#viewing-models-with-ad_viewer) for more usage examples)*


4.  **Enhanced Multi-Part & Multi-Material Support:** AnchorSCAD now has more robust support for defining models with distinct parts and materials. This allows for:
    *   Generating multi-body `.3mf` files (still needs OpenSCAD lazy union for this) suitable for multi-material printing.
    *   Defining non-physical parts (like visualization anchors or slicer modifiers) that don't interfere with physical geometry.
    *   Clearer conflict resolution based on part and material priorities.
    *   Check out the updated [Multi-Material and Multi-Part Docs](https://github.com/owebeeone/anchorscad-core/blob/main/docs/multi_material.md) for details.

**Current Limitations:**
The direct Manifold renderer supports 2D and 3D convex hulls and Minkowski sums. It also imports STL files directly. For `surface()` or other import formats, select the OpenSCAD backend with `--mesh-backend openscad`.

While text rendering is supported, the set of accessible fonts from AnchorSCAD is not the same as OpenSCAD.

**Core vs. Full Package:**
Just a note: [`anchorscad-core`](https://github.com/owebeeone/anchorscad-core) (the package on PyPI) contains the core library and essential shapes. The original [`anchorscad`](https://github.com/owebeeone/anchorscad) repository contains many more specific models. It hasn't been released to PyPI *yet*, but the core package provides all the necessary tools.

*   **Repo:** [https://github.com/owebeeone/anchorscad-core](https://github.com/owebeeone/anchorscad-core)
*   **Feedback & Bugs:** Please report any issues or suggestions on GitHub Issues.
*   **What's Next?** support for 3mf multi-material export.

Enjoy.

---
