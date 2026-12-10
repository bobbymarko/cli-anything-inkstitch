import json, string, sys
from cli_anything_inkstitch.trace import glyph_columns as gc
out=[]
for font in sys.argv[1:]:
    f=gc.static_font(font,None)
    for h in (6.0,4.0):
        for ch in string.ascii_uppercase+string.ascii_lowercase+string.digits:
            try: lt=gc.plan_text(f,ch,h)[0]
            except Exception: continue
            if 'joined_strokes' in lt.check: out.append(f"{font}:{ch}:{h:g}")
print('\n'.join(out))
