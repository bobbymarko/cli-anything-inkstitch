import json, string, sys, statistics, math
from shapely.geometry import Polygon
from shapely.ops import unary_union
from cli_anything_inkstitch.trace import glyph_columns as gc
def glyph(contours):
    polys=sorted([Polygon(c).buffer(0) for c in contours if len(c)>=3], key=lambda p:-p.area); g=None
    for p in polys:
        g=p if g is None else (g.difference(p) if g.contains(p.representative_point()) else g.union(p))
    return g
def metrics(lt):
    g=glyph(lt.contours); sh=[gc.column_shape(c) for c in lt.columns]
    u=unary_union(sh) if sh else Polygon()
    bare=g.difference(u).area/g.area*100
    ws=[statistics.median(c.widths()) for c in lt.columns]
    sq=0.0
    for i in range(len(sh)):
        for j in range(i+1,len(sh)):
            a=sh[i].intersection(sh[j]).area
            sq=max(sq,a/max(ws[i]*ws[j],1e-6))
    tilt=max([gc._max_tilt_deg(list(zip(c.left,c.right))) for c in lt.columns] or [0])
    return dict(bare=round(bare,2), sq=round(sq,2), tilt=round(tilt,1))
if __name__=='__main__':
    out=[]
    for font in sys.argv[2:]:
        f=gc.static_font(font,None)
        for h in (6.0,4.0):
            for ch in string.ascii_uppercase+string.ascii_lowercase+string.digits:
                try: lt=gc.plan_text(f,ch,h)[0]
                except Exception: continue
                if not lt.columns: continue
                out.append({"font":font.split('/')[-1],"h":h,"ch":ch,"ok":lt.ok,"search":"junction_choices" in lt.check,**metrics(lt)})
    json.dump(out,open(sys.argv[1],'w'))
