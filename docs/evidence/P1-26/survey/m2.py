import json, string, sys, statistics
from cli_anything_inkstitch.trace import glyph_columns as gc
out=[]
for font in sys.argv[2:]:
    f=gc.static_font(font,None)
    for h in (6.0,4.0):
        for ch in string.ascii_uppercase+string.ascii_lowercase+string.digits:
            try: lt=gc.plan_text(f,ch,h)[0]
            except Exception: continue
            if not lt.columns: continue
            r=max(max(c.widths())/max(statistics.median(c.widths()),1e-6) for c in lt.columns)
            out.append({"font":font.split('/')[-1],"h":h,"ch":ch,"ok":lt.ok,"search":"junction_choices" in lt.check,"wr":round(r,2)})
json.dump(out,open(sys.argv[1],'w'))
