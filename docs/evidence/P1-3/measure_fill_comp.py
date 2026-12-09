"""P1-3: stitched extent of a 30 mm tatami square (mm doc), varying one param.

Run from the repo root: PYTHONPATH=tests python docs/evidence/P1-3/measure_fill_comp.py
"""
import sys, json, tempfile, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3] / "tests"))
from test_differential_params import make_project, set_param, SVG_TMPL  # noqa
from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks, stitch_plan_svg

def extent(attrs, angle=0, method="auto_fill"):
    with tempfile.TemporaryDirectory() as td:
        body = (f'<path id="e" d="M5,5 L35,5 L35,35 L5,35 Z" fill="#ff0000" '
                f'inkstitch:fill_method="{method}" inkstitch:angle="{angle}" inkstitch:fill_underlay="False" '
                + " ".join(f'inkstitch:{k}="{v}"' for k, v in attrs.items()) + '/>')
        p = make_project(pathlib.Path(td), body)
        b = extract_stitch_blocks(stitch_plan_svg(p))
        pts = [q for bl in b["blocks"] for path in bl["paths"] for q in path]
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        return round(min(xs), 2), round(max(xs), 2), round(min(ys), 2), round(max(ys), 2), len(pts)

cases = [({}, 0), ({"pull_compensation_mm": "0.5"}, 0), ({"pull_compensation_mm": "0.5"}, 90),
         ({"pull_compensation_mm": "1 0"}, 0), ({"pull_compensation_mm": "-0.5"}, 0),
         ({"pull_compensation_percent": "10"}, 0), ({"expand_mm": "-0.5"}, 0), ({"expand_mm": "0.5"}, 0)]
for attrs, ang in cases:
    x0, x1, y0, y1, n = extent(attrs, ang)
    print(f"{json.dumps(attrs):38s} angle={ang:3d}  x {x0:6.2f}..{x1:6.2f} (w {x1-x0:5.2f})  y {y0:6.2f}..{y1:6.2f} (h {y1-y0:5.2f})  pts {n}")
x0, x1, y0, y1, n = extent({"pull_compensation_mm": "0.5"}, 0, "contour_fill")
x0b, x1b, y0b, y1b, nb = extent({}, 0, "contour_fill")
print("contour_fill pull 0.5 vs 0 identical extents+count:", (x0, x1, y0, y1, n) == (x0b, x1b, y0b, y1b, nb))
