"""Whole-design picture: every satin's top layer (underlay off) with crowded
same-rail gaps (< 0.2 mm) circled red, before and after auto-short-stitch."""
import sys, math, tempfile, shutil, json
from pathlib import Path
from lxml import etree
from PIL import Image, ImageDraw
from click.testing import CliRunner
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.artifact.design_model import _render_plan, extract_stitch_blocks, read_design
from cli_anything_inkstitch.artifact.gate import mm_per_unit
from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.svg.attrs import qname
from cli_anything_inkstitch.embroidery import short_stitch as ss

def top_layers(svg, ids):
    tree = etree.parse(svg)
    for sid in ids:
        e = tree.getroot().find(f".//*[@id='{sid}']")
        for n in ss._UNDERLAY_OFF: e.set(qname(n), "False")
    td = tempfile.mkdtemp(); c = Path(td)/Path(svg).name; tree.write(str(c))
    out = {}
    for sid in ids:
        bl = extract_stitch_blocks(_render_plan(discover(), str(c), [sid]))["blocks"]
        out[sid] = [p for b in bl for path in b["paths"] for p in path]
    return out

def crowded_pts(pts, scale, min_mm):
    mm = [(x*scale, y*scale) for x, y in pts]
    ends = [(b, i+1) for i, (a, b) in enumerate(zip(mm, mm[1:])) if math.dist(a, b) >= min_mm]
    bad = []
    for (x, i), (y, j) in zip(ends, ends[2:]):
        g = math.dist(x, y)
        if ss.RETRACE_MM <= g < ss.CROWDED_MM: bad.append(pts[j])
    return bad

def draw(svg, layers, scale, mins, out, title):
    allp = [p for v in layers.values() for p in v]
    x0 = min(p[0] for p in allp); y0 = min(p[1] for p in allp)
    x1 = max(p[0] for p in allp); y1 = max(p[1] for p in allp)
    k = 1800 / max(x1-x0, y1-y0)
    W, H = int((x1-x0)*k)+40, int((y1-y0)*k)+70
    im = Image.new("RGB", (W, H), "white"); d = ImageDraw.Draw(im)
    tx = lambda p: (20+(p[0]-x0)*k, 50+(p[1]-y0)*k)
    n = 0
    for sid, pts in layers.items():
        d.line([tx(p) for p in pts], fill=(70, 70, 70), width=1)
        for p in crowded_pts(pts, scale, mins[sid]):
            c = tx(p); d.ellipse([c[0]-7, c[1]-7, c[0]+7, c[1]+7], outline=(220, 0, 0), width=3); n += 1
    d.text((20, 15), f"{title}: {n} crowded same-rail gaps (< {ss.CROWDED_MM} mm), circled", fill="black")
    im.save(out); return n

f = Path(sys.argv[1]); outdir = Path(sys.argv[2])
d = Path(tempfile.mkdtemp()); shutil.copy(f, d/f.name); proj = str(d/"p.json")
CliRunner().invoke(root, ["--json", "document", "open", "--project", proj, "--svg", str(d/f.name)])
design = read_design(proj); scale = mm_per_unit(design.get("width"), design.get("viewBox"))
from cli_anything_inkstitch.commands.params import _satin_widths
sat = {o["id"]: o for o in design["objects"] if o["kind"] == "satin"}
ids = [s for s, o in sat.items() if _satin_widths(o, scale)]
mins = {s: 0.4*_satin_widths(sat[s], scale)[1][0] for s in ids}
nb = draw(d/f.name, top_layers(d/f.name, ids), scale, mins, outdir/f"{f.stem}_before.png", f"{f.stem} before")
r = CliRunner().invoke(root, ["--json", "params", "auto-short-stitch", "--project", proj]); assert r.exit_code == 0, r.output
ch = {e["id"]: e["new"] for e in json.loads(r.output)["elements"] if e["changed"]}
na = draw(d/f.name, top_layers(d/f.name, ids), scale, mins, outdir/f"{f.stem}_after.png", f"{f.stem} after auto-short-stitch")
print(f.stem, nb, "->", na, ch)
