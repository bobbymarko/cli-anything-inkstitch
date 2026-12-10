"""text-to-satin with each end style; draw the engine's top layer (underlay off), whole text."""
import sys, tempfile
from pathlib import Path
from lxml import etree
from PIL import Image, ImageDraw
from click.testing import CliRunner
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.artifact.design_model import _render_plan, extract_stitch_blocks
from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.svg.attrs import qname
NS='xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
font, text, out = sys.argv[1], sys.argv[2], sys.argv[3]
styles = sys.argv[4].split(",") if len(sys.argv) > 4 else ["engine", "path"]
panels = []
for style in styles:
    d=Path(tempfile.mkdtemp()); svg=d/"d.svg"
    svg.write_text(f'<svg {NS} width="{25*len(text)}mm" height="40mm" viewBox="0 0 {25*len(text)} 40"><metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata></svg>')
    proj=str(d/"p.json")
    CliRunner().invoke(root,["--json","document","open","--project",proj,"--svg",str(svg)])
    r=CliRunner().invoke(root,["--json","tools","text-to-satin","--project",proj,"--font",font,"--text",text,"--height-mm","20","--end-style",style])
    assert r.exit_code==0, r.output[-500:]
    tree=etree.parse(str(svg))
    for e in tree.getroot().iter():
        if e.get(qname("satin_column")):
            for n in ("center_walk_underlay","contour_underlay","zigzag_underlay"): e.set(qname(n),"False")
    c=d/"top.svg"; tree.write(str(c))
    blocks=extract_stitch_blocks(_render_plan(discover(), str(c), None))["blocks"]
    panels.append((style, [p for b in blocks for p in b["paths"]]))
allp=[q for _,ps in panels for p in ps for q in p]
x0=min(q[0] for q in allp); x1=max(q[0] for q in allp); y0=min(q[1] for q in allp); y1=max(q[1] for q in allp)
k=1760/(x1-x0); H=int((y1-y0)*k)+60
im=Image.new("RGB",(1800,H*len(panels)),"white"); dr=ImageDraw.Draw(im)
for i,(style,ps) in enumerate(panels):
    dr.text((20,i*H+8),f"text-to-satin --end-style {style} (engine plan, top layer only)",fill="black")
    for p in ps:
        if len(p)>1: dr.line([(20+(x-x0)*k, i*H+40+(y-y0)*k) for x,y in p],fill=(30,30,30),width=1)
im.save(out); print(out, im.size)
