import json, string, sys, statistics
from shapely.geometry import LineString
from cli_anything_inkstitch.trace import glyph_columns as gc
def selfx(c):
    pairs=list(zip(c.left,c.right)); L=[LineString(p) for p in pairs]; n=0
    for i in range(len(L)):
        for j in range(i+2,len(L)):
            if L[i].length and L[j].length and L[i].crosses(L[j]): n+=1
    return n
def selfsq(c):
    from shapely.geometry import Polygon
    pairs=list(zip(c.left,c.right)); qs=[]
    for (a0,b0),(a1,b1) in zip(pairs,pairs[1:]):
        q=Polygon([a0,a1,b1,b0]); q=q if q.is_valid else q.buffer(0); qs.append(q)
    tot=sum(q.area for q in qs); u=gc.column_shape(c).area
    return (tot-u)/max(statistics.median(c.widths())**2,1e-6)
out=[]
for font in sys.argv[2:]:
    f=gc.static_font(font,None)
    for h in (6.0,4.0):
        for ch in string.ascii_uppercase+string.ascii_lowercase+string.digits:
            try: lt=gc.plan_text(f,ch,h)[0]
            except Exception: continue
            if not lt.columns: continue
            out.append({"font":font.split('/')[-1],"h":h,"ch":ch,"ok":lt.ok,"search":"junction_choices" in lt.check,
                        "selfx":max(selfx(c) for c in lt.columns),"selfsq":round(max(selfsq(c) for c in lt.columns),3)})
json.dump(out,open(sys.argv[1],'w'))
