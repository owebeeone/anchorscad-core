"""Run from the repository root to write build/sections.html."""
from pathlib import Path
import anchorscad as ad
from anchorscad.renderer import render
from anchorscad.svg_renderer import HtmlRenderer


class Flare(ad.PathFactory):
    def derivative(self, r, name, t):
        return 20*r*{"foot": t, "outer wall": 1, "shoulder": 1-t*t, "inner wall": 0}[name], 0, 180

    def samples(self, attrs, **options):
        return tuple(i / 16 for i in range(17))

    def layer(self, r):
        width = 8 + 10*r*r
        return 180*r, (ad.PathBuilder().move((5, 0))
                       .line((5 + width, 0), "foot")
                       .line((5 + width, 5), "outer wall")
                       .qspline([(5 + width, 13), (5, 10)], "shoulder")
                       .line((5, 0), "inner wall").build())


def examples():
    outline = (ad.PathBuilder().move((0, 0))
               .line((32, 0), "base")
               .line((32, 9), "east wall")
               .spline([(30, 23), (8, 12), (0, 19)], "crown")
               .line((0, 0), "west wall").build())
    profile = (ad.PathBuilder().move((0, 0))
               .qspline([(3, 0), (3, 5)], "shoulder")
               .line((1, 5), "ledge")
               .qspline([(1, 8), (2, 12)], "lip").build())
    yield "Crown", ad.LinearExtrude(outline, profile=profile, profile_fn=10)
    yield "Flare", ad.RotateExtrude(Flare(), fn=32)


if __name__ == "__main__":
    paths = None
    for name, shape in examples():
        result = render(shape.solid(name).at())
        result.build_mesh()
        if paths is None:
            paths = result.paths.paths
        else:
            paths.update(result.paths.paths)
            paths.sweeps.extend(result.paths.paths.sweeps)
    Path("build").mkdir(exist_ok=True)
    renderer = HtmlRenderer(paths)
    renderer.write("build/sections.html")
    renderer.write_json("build/sections.paths.json", html_path="sections.html")
