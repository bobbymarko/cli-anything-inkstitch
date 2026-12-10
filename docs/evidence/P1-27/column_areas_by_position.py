import sys
from shapely.geometry import Polygon
from cli_anything_inkstitch.trace.glyph_columns import plan_text
F = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
def cols(text, idx):
    lt = plan_text(F, text, 6.0)[idx]
    xs = [p[0] for c in lt.contours for p in c]; ys = [p[1] for c in lt.contours for p in c]
    ox, oy = min(xs), min(ys)
    out = []
    for c in lt.columns:
        poly = Polygon([(x-ox, y-oy) for x, y in c.left] + [(x-ox, y-oy) for x, y in reversed(c.right)])
        out.append(round(abs(poly.area), 2))
    return out, (round(ox,3), round(oy,3)), lt.ok
for t, i in (("B", 0), ("Br", 0), ("xB", 1), ("xxB", 2), ("iB", 1)):
    print(t, cols(t, i))
