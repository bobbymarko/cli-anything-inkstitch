import sys
from PIL import Image, ImageDraw
from cli_anything_inkstitch.trace import glyph_columns as gc
FONT="/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
text, out = sys.argv[1], sys.argv[2]
font=gc.static_font(FONT, None)
letters=gc.plan_text(font, text, 6.0)
S=120
pts=[q for lt in letters for c in lt.contours for q in c]
x0=min(q[0] for q in pts);y0=min(q[1] for q in pts);x1=max(q[0] for q in pts);y1=max(q[1] for q in pts)
im=Image.new('RGB',(int((x1-x0)*S)+40,int((y1-y0)*S)+40),'white'); d=ImageDraw.Draw(im)
T=lambda q:((q[0]-x0)*S+20,(y1-q[1])*S+20)           # y up -> down
pal=[(220,0,0),(0,140,0),(0,0,220),(200,120,0),(160,0,160),(0,150,150),(90,90,90)]
for lt in letters:
    for c in lt.contours:
        d.line([T(q) for q in c]+[T(c[0])],fill=(170,170,170),width=1)
    for k,c in enumerate(lt.columns):
        col=pal[k%len(pal)]
        d.line([T(q) for q in c.left],fill=col,width=3); d.line([T(q) for q in c.right],fill=col,width=1)
        for a,b in zip(c.left,c.right): d.line([T(a),T(b)],fill=col,width=1)
        d.text(T(c.left[0]),f"{lt.char}{k} L",fill=col)
    print(lt.char, 'ok',lt.ok, {k:v for k,v in (lt.check or {}).items() if not isinstance(v,(list,dict))}, [len(c.left) for c in lt.columns])
im.save(out)
