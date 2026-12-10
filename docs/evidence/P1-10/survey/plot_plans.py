import sys
from PIL import Image, ImageDraw
from cli_anything_inkstitch.trace import glyph_columns as gc
# args: out.png font:char ...
pal=[(220,0,0),(0,140,0),(0,0,220),(200,120,0),(160,0,160),(0,150,150),(90,90,90)]
S=60; tiles=[]
for spec in sys.argv[2:]:
    font,ch,hh=spec.rsplit(":",2)
    lt=gc.plan_text(gc.static_font(font,None), ch, float(hh))[0]
    pts=[q for c in lt.contours for q in c]
    x0=min(q[0] for q in pts);y0=min(q[1] for q in pts);x1=max(q[0] for q in pts);y1=max(q[1] for q in pts)
    im=Image.new('RGB',(int((x1-x0)*S)+40,int((y1-y0)*S)+60),'white');d=ImageDraw.Draw(im)
    T=lambda q:((q[0]-x0)*S+20,(y1-q[1])*S+20)
    for c in lt.contours: d.line([T(q) for q in c]+[T(c[0])],fill=(170,170,170))
    for k,c in enumerate(lt.columns):
        col=pal[k%7]; d.polygon([T(q) for q in list(c.left)+list(c.right)[::-1]],outline=col)
        for a,b in zip(c.left,c.right): d.line([T(a),T(b)],fill=col)
        d.text(T(c.left[0]),str(k),fill=col)
    d.text((5,im.height-15),font.split('/')[-1][:12]+' '+ch+hh,fill=(0,0,0))
    tiles.append(im)
W=sum(t.width for t in tiles)+10*len(tiles); H=max(t.height for t in tiles)
out=Image.new('RGB',(W,H),'white'); x=0
for t in tiles: out.paste(t,(x,0)); x+=t.width+10
out.save(sys.argv[1])
