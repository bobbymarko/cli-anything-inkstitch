import sys, itertools
from pathlib import Path
import numpy as np
from cli_anything_inkstitch.trace import glyph_columns as gc
from PIL import Image, ImageDraw
font, ch, h = sys.argv[1], sys.argv[2], float(sys.argv[3])
ac, col = gc.require_planner()
f = gc.with_cap_height(gc.static_font(font, None))
contours, adv, _ = col.glyph_outline(Path(f), ch, h)
allp = np.vstack(contours); nbox = (allp[:,0].min(), allp[:,1].min(), allp[:,0].max(), allp[:,1].max())
spacing = min(col.DEFAULT_SPACING_MM, max(ac.MIN_SPACING_MM, 0.075 * h))
opts=[]; gc._plan_glyph(contours, nbox, ch, h, spacing, ac, col, options_out=opts)
keys=[(pi,jo) for pi,jo,_ in opts]; o={(pi,jo):gc._junction_options(n) for pi,jo,n in opts}
trials=[{k:v} for k in keys for v in o[k]]+[{a:x,b:y} for a,b in itertools.combinations(keys,2) for x in o[a] for y in o[b]]
tiles=[]; seen=set()
for c in trials[:gc.SEARCH_MAX_PLANS]:
    try: lt,chk=gc._plan_glyph(contours, nbox, ch, h, spacing, ac, col, choices=c)
    except Exception: continue
    if not chk['ok']: continue
    pl=gc.flag_stacked(gc._from_letter(lt,True,chk))
    if not pl.ok: continue
    key=tuple(tuple(map(tuple,cc.left)) for cc in pl.columns)
    if key in seen: continue
    seen.add(key); q=gc.plan_quality(pl); g=gc._search_gate(q)
    print(c, chk['overlap_mm2'], q, 'GATE' if g else '')
    S=50; x0,y0,x1,y1=nbox
    im=Image.new('RGB',(int((x1-x0)*S)+40,int((y1-y0)*S)+60),'white'); d=ImageDraw.Draw(im)
    T=lambda p:((p[0]-x0)*S+20,(y1-p[1])*S+20)
    for cc in pl.contours: d.line([T(p) for p in cc]+[T(cc[0])],fill=(170,170,170))
    pal=[(220,0,0),(0,140,0),(0,0,220),(200,120,0),(160,0,160),(0,150,150)]
    for k,cl in enumerate(pl.columns):
        for a,b in zip(cl.left,cl.right): d.line([T(a),T(b)],fill=pal[k%6])
    d.text((5,im.height-25),f"{len(tiles)} ov{chk['overlap_mm2']} {'GATE' if g else ''}",fill=(0,0,0)); tiles.append(im)
W=sum(t.width+10 for t in tiles); out=Image.new('RGB',(W,max(t.height for t in tiles)),'white'); x=0
for t in tiles: out.paste(t,(x,0)); x+=t.width+10
out.save(sys.argv[4])
