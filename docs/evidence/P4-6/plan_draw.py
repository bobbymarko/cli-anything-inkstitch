"""Whole-design engine plan (top layer only) for several SVGs side by side."""
import sys
from pathlib import Path
from lxml import etree
from PIL import Image, ImageDraw
from cli_anything_inkstitch.artifact.design_model import _render_plan, extract_stitch_blocks
from cli_anything_inkstitch.binary import discover
out = sys.argv[1]; items = [a.split("=",1) for a in sys.argv[2:]]
panels=[]
for label, f in items:
    bl = extract_stitch_blocks(_render_plan(discover(), f, None))["blocks"]
    panels.append((label, [(b.get("color") or "#222", p) for b in bl for p in b["paths"]]))
allp=[q for _,ps in panels for _,p in ps for q in p]
x0=min(q[0] for q in allp); x1=max(q[0] for q in allp); y0=min(q[1] for q in allp); y1=max(q[1] for q in allp)
k=min(860/(x1-x0), 1100/(y1-y0)); W=int((x1-x0)*k)+40; H=int((y1-y0)*k)+60
im=Image.new("RGB",(W*len(panels),H),"white"); d=ImageDraw.Draw(im)
for i,(label,ps) in enumerate(panels):
    d.text((i*W+20,10),label,fill="black")
    for col,p in ps:
        if len(p)>1: d.line([(i*W+20+(x-x0)*k, 40+(y-y0)*k) for x,y in p], fill=col, width=1)
im.save(out); print(out, im.size)
