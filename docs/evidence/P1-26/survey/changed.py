import json, string, sys
from cli_anything_inkstitch.trace import glyph_columns as gc
fonts=['/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf','/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf','/usr/share/fonts/opentype/inter/Inter-Bold.otf']
real=gc._search_junctions
out=[]
for font in fonts:
    f=gc.static_font(font,None)
    for h in (10.0,20.0,30.0):
        for ch in string.ascii_uppercase+string.ascii_lowercase+string.digits:
            gc._search_junctions=lambda *a,**k: None
            old=gc.plan_text(f,ch,h)[0]
            gc._search_junctions=real
            new=gc.plan_text(f,ch,h)[0]
            same=[(c.left,c.right) for c in old.columns]==[(c.left,c.right) for c in new.columns]
            if not same or old.ok!=new.ok:
                out.append((font,h,ch,old.ok,new.ok))
print(json.dumps(out,indent=0))
