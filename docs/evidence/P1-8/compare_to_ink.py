"""Rasterize a traced SVG two ways and compare to the source ink.
A) svgelements (independent parser) -- the reference reading
B) our pipeline: lineart.build_px_document (transform_d) + gate.flatten_path
Fill: even-odd within a path (XOR of subpaths), OR across paths."""
import sys
from PIL import Image, ImageChops, ImageDraw
import svgelements
from lxml import etree
from cli_anything_inkstitch.trace import lineart
from cli_anything_inkstitch.artifact.gate import flatten_path

def raster(polys_per_path, size):
    out = Image.new("1", size, 0)
    for polys in polys_per_path:
        m = Image.new("1", size, 0)
        for poly in polys:
            if len(poly) < 3: continue
            s = Image.new("1", size, 0); ImageDraw.Draw(s).polygon(poly, fill=1)
            m = ImageChops.logical_xor(m, s)
        out = ImageChops.logical_or(out, m)
    return out

def via_svgelements(path):
    doc = svgelements.SVG.parse(path, reify=True)
    res = []
    for el in doc.elements():
        if isinstance(el, svgelements.Path):
            polys = []
            for sub in el.as_subpaths():
                sp = svgelements.Path(sub)
                n = max(8, int(sp.length() / 0.5)) if sp.length() else 0
                if n: polys.append([(p.x, p.y) for p in (sp.point(i / n) for i in range(n + 1))])
            res.append(polys)
    return res

def via_ours(path, size):
    tree, kd = lineart.build_px_document(path, size, width_mm=size[0] * 25.4 / 96, height_mm=None)
    res = []
    for p in tree.getroot().iter("{http://www.w3.org/2000/svg}path"):
        d = p.get("d")
        subs = [s for s in __import__("re").split(r"(?=[Mm])", d) if s.strip()]
        res.append([[(x / kd, y / kd) for x, y in flatten_path(s, 24)] for s in subs])
    return res

svg, bw = sys.argv[1], sys.argv[2]
import numpy as np
inkimg = Image.open(bw).convert("L"); size = inkimg.size
ink = np.array(inkimg) < 128
def score(a, b):
    return (a & b).sum() / (a | b).sum()
assert score(ink, ink) == 1.0                       # control: ink vs itself
shifted = np.roll(ink, 3, axis=1)                   # control: a 3 px shift must score clearly lower
print(f"control: ink vs ink=1.0, ink vs 3px-shift={score(ink, shifted):.3f}")
for name, polys in (("svgelements", via_svgelements(svg)), ("ours", via_ours(svg, size))):
    r = np.array(raster(polys, size)).astype(bool)
    print(f"{svg:10s} {name:12s} paths={len(polys):3d} IoU_vs_ink={score(r, ink):.4f} traced_px={r.sum()} ink_px={ink.sum()}")
    np.save(f"{svg}.{name}.npy", r)
