# AnchorSCAD SVG Path Import Specification

## Overview
This document specifies the implementation of SVG path import functionality for AnchorSCAD, allowing SVG path data to be converted into AnchorSCAD `Path` objects.

## Module Location
- **File**: `anchorscad-core/src/anchorscad/svg_path.py`
- **Package**: `anchorscad.svg_path`

## Architecture

The implementation is decomposed into a class-based architecture to share state and separate concerns:

### Class: `SVGPathImporter`

A class that encapsulates the SVG import process and maintains shared state:

```python
from datatrees import datatree, dtfield
from anchorscad_lib.linear import GMatrix, IDENTITY, GVector
from anchorscad.extrude import PathBuilder

@datatree
class SVGPathImporter:
    """
    Imports SVG paths into AnchorSCAD Path objects.
    Maintains state for transform stack, error handling, and coordinate conversion.
    """
    
    error_handler: SVGErrorHandler = dtfield(
        default_factory=lambda: DefaultSVGErrorHandler(),
        doc='Error handler for unsupported elements and malformed data'
    )
    target_bounds: tuple[float, float] | None = dtfield(
        default=None,
        doc='Optional (width, height) tuple for scaling when SVG lacks size info'
    )
    dpi: float = dtfield(
        default=96.0,
        doc='Dots per inch for unit conversion (default: 96.0, standard web DPI)'
    )
    
    # Fields set during processing (init=False)
    path_builder: PathBuilder = dtfield(
        default_factory=lambda: PathBuilder(multi=True),
        init=False,
        doc='PathBuilder instance for constructing the Path object'
    )
    transform_stack: list[GMatrix] = dtfield(
        default_factory=lambda: [IDENTITY],
        init=False,
        doc='Stack of accumulated transforms from nested <g> elements'
    )
    coord_transform: GMatrix | None = dtfield(
        default=None,
        init=False,
        doc='Final coordinate system transformation (Y-flip, viewBox, scaling)'
    )
    svg_root: Element | None = dtfield(
        default=None,
        init=False,
        doc='Parsed SVG root element'
    )
    view_box: tuple[float, float, float, float] | None = dtfield(
        default=None,
        init=False,
        doc='SVG viewBox as (x, y, width, height) tuple'
    )
    svg_size: tuple[float, float] | None = dtfield(
        default=None,
        init=False,
        doc='SVG size as (width, height) tuple'
    )
    
    def import_svg(
        self,
        svg_input: str | Path | IO[str],
        path_id: str | None = None
    ) -> Path:
        """
        Main entry point: imports SVG and returns Path object.
        
        Resets processing state and imports the SVG.
        
        Args:
            svg_input: SVG content (string, file path, or file-like object)
            path_id: Optional path element ID to import (None = all paths)
        
        Returns:
            Path object with imported paths
        """
        # Reset processing state
        self.path_builder = PathBuilder(multi=True)
        self.transform_stack = [IDENTITY]
        self.coord_transform = None
        self.svg_root = None
        self.view_box = None
        self.svg_size = None
        
        # Parse SVG structure
        self.svg_root = self._parse_svg(svg_input)
        
        # Extract SVG metadata (viewBox, size, etc.)
        self._extract_svg_metadata()
        
        # Build coordinate system transformation
        self._build_coordinate_transform()
        
        # Process SVG elements
        self._process_element(self.svg_root, path_id)
        
        # Build and return Path
        return self.path_builder.build()
    
    def _parse_svg(self, svg_input: str | Path | IO[str]) -> Element:
        """Parse SVG input into XML element tree."""
        # Implementation: handle string, file path, or file-like object
        # Return root SVG element
    
    def _extract_svg_metadata(self) -> None:
        """Extract viewBox, width, height from SVG root element."""
        # Parse viewBox, width, height attributes
        # Convert units using self.dpi
        # Store in self.view_box and self.svg_size
    
    def _build_coordinate_transform(self) -> None:
        """Build the final coordinate system transformation (Y-flip, viewBox, scaling)."""
        # Build GMatrix for coordinate system conversion
        # Combine: viewBox translation, Y-flip, fallback scaling
    
    def _process_element(
        self,
        element: Element,
        path_id: str | None = None
    ) -> None:
        """
        Recursively process SVG elements.
        Handles <g> groups and <path> elements separately.
        """
        tag = element.tag.split('}')[-1]  # Remove namespace
        
        if tag == 'g':
            self._process_group(element, path_id)
        elif tag == 'path':
            self._process_path(element, path_id)
        elif tag == 'svg':
            # Process children of root SVG element
            for child in element:
                self._process_element(child, path_id)
        else:
            # Unsupported element
            self.error_handler.handle_unsupported_element(
                tag, dict(element.attrib)
            )
    
    def _process_group(
        self,
        group_element: Element,
        path_id: str | None = None
    ) -> None:
        """
        Process a <g> (group) element.
        Pushes transform onto stack, processes children, then pops transform.
        """
        # Parse transform attribute
        transform = self._parse_transform(group_element.get('transform', ''))
        
        # Push transform onto stack (compose with current)
        current_transform = self.transform_stack[-1]
        new_transform = current_transform * transform
        self.transform_stack.append(new_transform)
        
        try:
            # Process all children
            for child in group_element:
                self._process_element(child, path_id)
        finally:
            # Always pop transform stack
            self.transform_stack.pop()
    
    def _process_path(
        self,
        path_element: Element,
        path_id: str | None = None
    ) -> None:
        """
        Process a <path> element.
        Converts SVG path data to PathBuilder operations.
        """
        # Check if this path should be imported
        element_id = path_element.get('id')
        if path_id is not None and element_id != path_id:
            return
        
        # Get path data
        path_data = path_element.get('d', '')
        if not path_data:
            return
        
        try:
            # Parse path commands using svgpathtools
            # Apply current transform stack to all coordinates
            # Convert to PathBuilder operations
            self._convert_path_data(path_data, element_id)
        except Exception as e:
            self.error_handler.handle_malformed_path_data(element_id, e)
    
    def _parse_transform(self, transform_str: str) -> GMatrix:
        """
        Parse SVG transform string and return GMatrix.
        Handles: matrix, translate, scale, rotate, skewX, skewY
        """
        # Parse transform string
        # Convert each transform type to GMatrix
        # Compose multiple transforms
        # Return 3D GMatrix (z=0 for 2D transforms)
    
    def _convert_path_data(self, path_data: str, path_id: str | None) -> None:
        """
        Convert SVG path data string to PathBuilder operations.
        Applies transforms and coordinate conversion.
        """
        # Parse path commands using svgpathtools
        # For each command:
        #   1. Extract coordinates
        #   2. Apply unit conversion
        #   3. Apply transform stack
        #   4. Apply coordinate system transform
        #   5. Convert to PathBuilder operation
```

### Main Entry Point Function

```python
def svg_to_path(
    svg_input: str | Path | IO[str],
    path_id: str | None = None,
    error_handler: SVGErrorHandler | None = None,
    target_bounds: tuple[float, float] | None = None,
    dpi: float = 96.0
) -> Path:
    """
    Converts SVG path data to an AnchorSCAD Path object.
    
    This is a convenience function that creates an SVGPathImporter instance
    and calls its import_svg() method.
    
    Args:
        svg_input: Either:
            - A string containing SVG XML content
            - A file path (str or pathlib.Path) to an SVG file
            - A file-like object (IO[str]) containing SVG content
        path_id: Optional. If specified, only import the path element with this id.
                 If None, imports all path elements found in the SVG.
        error_handler: Optional instance of SVGErrorHandler ABC. If provided, handles
                      errors and warnings for unsupported elements and malformed data.
                      If None, uses default behavior (warn and skip unsupported elements).
        target_bounds: Optional (width, height) tuple. If SVG lacks viewBox/width/height,
                      scale the imported paths to fit within these bounds while preserving
                      aspect ratio. If None and size info missing, use raw coordinates.
        dpi: Dots per inch for unit conversion. Default 96.0 (standard web DPI).
             Used to convert SVG units (px, in, cm, mm, pt, pc) to AnchorSCAD units.
    
    Returns:
        A Path object with multi=True, containing all imported paths.
        Each SVG <path> element becomes a separate sub-path (via move operations).
    
    Raises:
        FileNotFoundError: If svg_input is a file path that doesn't exist.
        ValueError: If the SVG content is invalid or contains unsupported elements.
        SVGParseError: If SVG parsing fails.
    """
    importer = SVGPathImporter(
        error_handler=error_handler,
        target_bounds=target_bounds,
        dpi=dpi
    )
    return importer.import_svg(svg_input, path_id)
```

## Implementation Details

### 1. Input Handling
- Accept string content, file path, or file-like object
- Use the `svgpathtools` library to parse SVG
- Support both file paths and in-memory SVG strings

### 2. Transform Application Using GMatrix

Transforms are applied hierarchically using 3D GMatrix (with z=0 for 2D operations):

1. **Transform Stack Management**:
   - Maintain a stack of GMatrix transforms in `SVGPathImporter.transform_stack`
   - Start with `IDENTITY` matrix at root
   - For each `<g>` element: push composed transform, process children, pop transform
   - Transform composition: `new_transform = parent_transform * group_transform`
   - Use stack-based approach to handle nested groups correctly

2. **Transform Types and GMatrix Conversion**:
   All SVG 2D transforms are converted to 3D GMatrix (z-component = 0):
   
   - `matrix(a, b, c, d, e, f)`:
     ```python
     # SVG 2x3 matrix to 3D GMatrix
     GMatrix([
         [a, c, 0, e],
         [b, d, 0, f],
         [0, 0, 1, 0],
         [0, 0, 0, 1]
     ])
     ```
   
   - `translate(x, y)`:
     ```python
     from anchorscad_lib.linear import translate, GVector
     translate(GVector([x, y, 0]))
     ```
   
   - `scale(x, y)` or `scale(s)`:
     ```python
     from anchorscad_lib.linear import scale
     scale([x, y, 1])  # or scale([s, s, 1])
     ```
   
   - `rotate(angle)` (about origin):
     ```python
     from anchorscad_lib.linear import rotV, Z_AXIS, angle
     rotV(Z_AXIS, degrees=angle)
     ```
   
   - `rotate(angle, cx, cy)` (about point):
     ```python
     translate([cx, cy, 0]) * rotV(Z_AXIS, degrees=angle) * translate([-cx, -cy, 0])
     ```
   
   - `skewX(angle)`:
     ```python
     # Skew matrix: [[1, tan(angle), 0, 0], [0, 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
     GMatrix([
         [1, math.tan(math.radians(angle)), 0, 0],
         [0, 1, 0, 0],
         [0, 0, 1, 0],
         [0, 0, 0, 1]
     ])
     ```
   
   - `skewY(angle)`:
     ```python
     # Skew matrix: [[1, 0, 0, 0], [tan(angle), 1, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]
     GMatrix([
         [1, 0, 0, 0],
         [math.tan(math.radians(angle)), 1, 0, 0],
         [0, 0, 1, 0],
         [0, 0, 0, 1]
     ])
     ```

3. **Transform Application Order**:
   For each coordinate point in path commands:
   1. Extract raw coordinates (x, y) from SVG path data
   2. Convert units (px, in, cm, etc.) using DPI
   3. Apply transform stack: `point_3d = GVector([x, y, 0])`
     ```python
     transformed = current_transform * point_3d
     x_transformed, y_transformed = transformed.x, transformed.y
     ```
   4. Apply coordinate system transform (Y-flip, viewBox, scaling)
   5. Use final coordinates in PathBuilder operations
   
   Transform stack is applied **before** coordinate system conversion.

4. **Implementation in `_parse_transform()`**:
   - Parse transform string (may contain multiple transforms separated by spaces)
   - Convert each transform to GMatrix
   - Compose transforms: `result = transform1 * transform2 * ...`
   - Return single GMatrix representing all transforms

### 3. Path Building
- Create a `PathBuilder(multi=True)` instance
- Each SVG `<path>` element starts a new sub-path (via `move()`)
- Map SVG path commands to PathBuilder methods:
  - `M/m` (moveTo) → `PathBuilder.move()`
  - `L/l` (lineTo) → `PathBuilder.line()`
  - `H/h` (horizontal line) → `PathBuilder.line()` (compute endpoint)
  - `V/v` (vertical line) → `PathBuilder.line()` (compute endpoint)
  - `C/c` (cubic Bezier) → `PathBuilder.spline()`
  - `S/s` (smooth cubic Bezier) → `PathBuilder.spline()` (compute control point)
  - `Q/q` (quadratic Bezier) → `PathBuilder.qspline()`
  - `T/t` (smooth quadratic Bezier) → `PathBuilder.qspline()` (compute control point)
  - `A/a` (elliptical arc) → See Arc Handling section below
  - `Z/z` (close path) → Handle by connecting to path start (if needed)
- Handle relative vs absolute coordinates (lowercase = relative, uppercase = absolute)
- Track current position and control points for smooth curve commands

### 4. Arc Handling (SVG A/a command)

SVG elliptical arcs have parameters that cannot be fully represented by current PathBuilder arc methods:
- `rx, ry`: Ellipse radii (can be different, creating elliptical arcs)
- `x-axis-rotation`: Rotation of ellipse axes
- `large-arc-flag`: Whether to take the larger arc
- `sweep-flag`: Direction (clockwise/counterclockwise)
- `x, y`: Endpoint coordinates

**Current Limitation**: PathBuilder only supports circular arcs (equal radii). Elliptical arcs with different rx/ry or rotation cannot be directly converted.

**Proposed Solution**: Add a new method to PathBuilder:
```python
def arc_elliptical(
    self,
    end: POINT2,
    rx: float,
    ry: float,
    x_axis_rotation: float,
    large_arc_flag: bool,
    sweep_flag: bool,
    name: NAME = None,
    metadata: core.ModelAttributes = None
) -> 'PathBuilderPrimitives'
```

**Temporary Workaround**: 
- If `rx == ry` and `x_axis_rotation == 0`: Use existing `arc_*()` methods
- Otherwise: Approximate elliptical arc with cubic Bezier splines (convert to `spline()`)
- Use `svgpathtools` to convert elliptical arcs to Bezier curves if needed

### 5. Path Element Selection
- If `path_id` is provided, only import that specific `<path>` element
- If `path_id` is None, import all `<path>` elements found in the SVG
- Each `<path>` element becomes a separate sub-path in the multi-path result

### 6. Coordinate System and Unit Handling

#### Unit Conversion
- Parse SVG unit attributes (px, in, cm, mm, pt, pc, em, ex, %)
- Convert all units to AnchorSCAD units using DPI:
  - `px`: 1:1 (assume 96 DPI)
  - `in`: multiply by `dpi`
  - `cm`: multiply by `dpi / 2.54`
  - `mm`: multiply by `dpi / 25.4`
  - `pt`: multiply by `dpi / 72`
  - `pc`: multiply by `dpi / 6`
  - `em`, `ex`: Use font-size (default 12pt if not specified)
  - `%`: Relative to viewBox or parent element size

#### Coordinate System Conversion
- SVG uses top-left origin with Y-down
- AnchorSCAD uses standard mathematical coordinates with Y-up
- Extract SVG dimensions:
  1. Prefer `viewBox` attribute: `viewBox="x y width height"`
  2. Fallback to `width` and `height` attributes
  3. If both missing, calculate from path bounds
- Build coordinate transform as GMatrix in `_build_coordinate_transform()`:
  ```python
  # Y-flip: reflect about horizontal axis at y = svg_height/2
  # Translation: if viewBox present, translate by (-viewBox_x, -viewBox_y)
  # Scaling: if target_bounds provided and no size info, apply scale factor
  
  # Combine transforms:
  coord_transform = scale_transform * translate_transform * y_flip_transform
  ```
- Apply to points: `final_point = coord_transform * transformed_point`

#### Fallback Scaling
- If `viewBox` and `width`/`height` are missing:
  - Calculate bounding box of all path elements
  - If `target_bounds` provided: scale paths to fit within (width, height) preserving aspect ratio
  - Scale factor: `min(target_width / bbox_width, target_height / bbox_height)`
  - Apply scaling before Y-flip transformation
- If `target_bounds` is None: use raw coordinates (may result in very large or small values)

### 7. Error and Warning Handling

#### Error Handler Interface

Define an ABC (Abstract Base Class) for error handling:

```python
from abc import ABC, abstractmethod

class SVGErrorHandler(ABC):
    """Abstract base class for handling SVG import errors and warnings."""
    
    @abstractmethod
    def handle_unsupported_element(self, element_name: str, element_attrs: dict) -> None:
        """Called when encountering an unsupported SVG element (e.g., <text>, <image>)."""
        pass
    
    @abstractmethod
    def handle_unsupported_path_command(self, command: str, params: list) -> None:
        """Called when encountering an unsupported path command."""
        pass
    
    @abstractmethod
    def handle_malformed_path_data(self, path_id: str | None, error: Exception) -> None:
        """Called when path data cannot be parsed."""
        pass
    
    @abstractmethod
    def handle_arc_approximation(self, path_id: str | None, reason: str) -> None:
        """Called when an elliptical arc must be approximated with Bezier curves."""
        pass
    
    @abstractmethod
    def handle_missing_size_info(self, used_bounds: tuple[float, float]) -> None:
        """Called when SVG lacks viewBox/width/height and bounds are calculated from paths."""
        pass
    
    @abstractmethod
    def handle_transform_error(self, transform_str: str, error: Exception) -> None:
        """Called when a transform attribute cannot be parsed."""
        pass
```

#### Default Error Handler

If `error_handler` is None, use a default implementation:
- Log warnings to console for unsupported elements (continue processing)
- Log warnings for malformed path data (skip that path element)
- Log info for arc approximations
- Raise exceptions only for critical errors (invalid SVG structure)

#### Error Handling Policy

1. **Unsupported Elements** (`<text>`, `<image>`, `<rect>`, `<circle>`, etc.):
   - Call `error_handler.handle_unsupported_element()`
   - Skip element and continue processing
   - Only process `<path>` and `<g>` elements

2. **Malformed Path Data**:
   - Call `error_handler.handle_malformed_path_data()`
   - Skip the problematic path element
   - Continue with remaining paths

3. **Unsupported Path Commands**:
   - Currently all standard SVG path commands are supported
   - Future extensions can use this handler

4. **Transform Errors**:
   - Call `error_handler.handle_transform_error()`
   - Use identity transform as fallback
   - Continue processing

5. **Arc Approximation**:
   - Call `error_handler.handle_arc_approximation()` when converting elliptical arcs
   - Continue with Bezier approximation

## Dependencies
- `svgpathtools` (already in dependencies) - for parsing SVG path data
- `lxml` (already in dependencies, for XML parsing if needed)

## Example Usage

```python
import anchorscad.svg_path as svg_path
from anchorscad import Path

# From file
path = svg_path.svg_to_path("logo.svg")

# From string
svg_content = '<svg><path d="M 0,0 L 100,100"/></svg>'
path = svg_path.svg_to_path(svg_content)

# Specific path element
path = svg_path.svg_to_path("complex.svg", path_id="my-path")

# With custom error handler
class MyErrorHandler(svg_path.SVGErrorHandler):
    def handle_unsupported_element(self, element_name, attrs):
        print(f"Skipping {element_name}")
    # ... implement other methods

handler = MyErrorHandler()
path = svg_path.svg_to_path("logo.svg", error_handler=handler)

# With target bounds (for SVGs without size info)
path = svg_path.svg_to_path("logo.svg", target_bounds=(100.0, 100.0))

# With custom DPI
path = svg_path.svg_to_path("logo.svg", dpi=72.0)  # Print DPI
```

## Implementation Notes
- Use `svgpathtools` for parsing SVG path data (it handles path command parsing well)
- Use `lxml` or `xml.etree.ElementTree` for SVG structure parsing (groups, transforms, etc.)
- Consider caching parsed SVG structure for performance
- Handle edge cases: empty paths, paths with only moves, invalid coordinates
- Preserve path element IDs as names in PathBuilder operations where possible
- For elliptical arcs: use `svgpathtools` to convert to Bezier curves if PathBuilder doesn't support them yet
- Coordinate transformations are applied in this order:
  1. Unit conversion (px, in, cm, etc. → AnchorSCAD units) - in `_convert_path_data()`
  2. SVG group transforms (hierarchical) - via transform stack in `_process_group()`
  3. Coordinate system conversion (Y-flip, viewBox translation) - via `coord_transform` in `_build_coordinate_transform()`
  4. Fallback scaling (if target_bounds provided and no size info) - included in `coord_transform`

- All transformations use GMatrix (3D) for consistency and composability
- Transform stack is managed separately from coordinate system transform for clarity

