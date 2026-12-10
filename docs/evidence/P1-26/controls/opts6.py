import sys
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
opts = []
lt, chk = gc._plan_glyph(contours, nbox, ch, h, spacing, ac, col, options_out=opts)
print('junctions', opts)
cands = [None] + [{(pi, jo): o} for pi, jo, n in opts for o in gc._junction_options(n)]
tiles = []
for c in cands:
    try:
        lt, chk = gc._plan_glyph(contours, nbox, ch, h, spacing, ac, col, choices=c)
    except Exception as e:
        print(c, 'ERR', e); continue
    pl = gc.flag_stacked(gc._from_letter(lt, bool(chk['ok']), chk))
    print(c, pl.ok, len(pl.columns), gc.plan_quality(pl))
    S = 60; x0, y0, x1, y1 = nbox
    im = Image.new('RGB', (int((x1-x0)*S)+40, int((y1-y0)*S)+60), 'white'); d = ImageDraw.Draw(im)
    T = lambda q: ((q[0]-x0)*S+20, (y1-q[1])*S+20)
    for cc in pl.contours: d.line([T(q) for q in cc]+[T(cc[0])], fill=(170,170,170))
    pal=[(220,0,0),(0,140,0),(0,0,220),(200,120,0),(160,0,160),(0,150,150)]
    for k, cl in enumerate(pl.columns):
        cl_=pal[k%6]
        for a, b in zip(cl.left, cl.right): d.line([T(a), T(b)], fill=cl_)
        d.line([T(q) for q in cl.left], fill=cl_); d.line([T(q) for q in cl.right], fill=cl_)
        d.text(T(cl.left[0]), str(k), fill=cl_)
    d.text((5, im.height-15), str(c)[:40], fill=(0,0,0)); tiles.append(im)
W = sum(t.width+10 for t in tiles); H = max(t.height for t in tiles)
out = Image.new('RGB', (W, H), 'white'); x = 0
for t in tiles: out.paste(t, (x, 0)); x += t.width+10
out.save(sys.argv[4])
