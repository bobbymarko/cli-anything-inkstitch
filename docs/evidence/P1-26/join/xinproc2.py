"""python xinproc.py spec... : top-layer crossings (underlay+ties off) with join_seams off vs on."""
import json, sys, tempfile, os
from pathlib import Path
from click.testing import CliRunner
from lxml import etree
from shapely.geometry import LineString
from shapely.strtree import STRtree
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
from cli_anything_inkstitch.trace import glyph_columns as gc
real = gc._join_text_seams
def count(font, ch, h, join, d):
    d.mkdir(parents=True, exist_ok=True)
    k = 96 / 25.4; W = 3 * h + 10
    svg = d / "t.svg"; svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}mm" height="{W}mm" viewBox="0 0 {W*k:.4f} {W*k:.4f}"></svg>')
    proj = str(d / "t.json"); run = CliRunner().invoke
    run(root, ["document", "open", "--project", proj, "--svg", str(svg)])
    gc._join_text_seams = real if join else (lambda *a, **kw: None)
    try:
        r = run(root, ["--json", "tools", "text-to-satin", "--project", proj, "--font", font, "--text", ch, "--height-mm", str(h), "--fallback", "satin"], catch_exceptions=False)
    finally:
        gc._join_text_seams = real
    NS = "{http://inkstitch.org/namespace}"
    tree = etree.parse(json.loads(Path(proj).read_text())["svg_path"]); ids = []
    for e in tree.getroot().iter():
        if (e.get(NS + "satin_column") or "").lower() == "true":
            for a in ("contour_underlay", "center_walk_underlay", "zigzag_underlay"): e.set(NS + a, "False")
            e.set(NS + "ties", "3"); ids.append(e.get("id"))
    m = d / "m.svg"; tree.write(str(m)); mp = str(d / "m.json")
    run(root, ["document", "open", "--project", mp, "--svg", str(m)])
    tot = 0; allsegs = []
    for cid in ids:
        with tempfile.NamedTemporaryFile(suffix=".svg") as f:
            run(root, ["--json", "preview", "generate", "--project", mp, "--out", f.name, "--id", cid], catch_exceptions=False)
            plan = extract_stitch_blocks(Path(f.name).read_bytes())
        for b in plan["blocks"]:
            for path in b["paths"]:
                segs = [LineString([path[i], path[i+1]]) for i in range(len(path)-1) if path[i] != path[i+1]]
                allsegs.append(segs)
                t = STRtree(segs)
                tot += sum(1 for i, s in enumerate(segs) for j in t.query(s) if int(j) > i + 1 and s.crosses(segs[int(j)]))
    between = 0
    for a in range(len(allsegs)):
        for b in range(a+1, len(allsegs)):
            t = STRtree(allsegs[b])
            between += sum(1 for s in allsegs[a] for j in t.query(s) if s.crosses(allsegs[b][int(j)]))
    return tot, between, tot + between, len(ids)
base = Path(tempfile.mkdtemp())
for n, spec in enumerate(sys.argv[1:]):
    font, ch, h = spec.rsplit(":", 2)
    o = count(font, ch, float(h), False, base / f"{n}o"); w = count(font, ch, float(h), True, base / f"{n}n")
    print(spec.split('/')[-1], 'off', o, 'on', w, 'WORSE-letter' if w[2] > o[2] else '')
