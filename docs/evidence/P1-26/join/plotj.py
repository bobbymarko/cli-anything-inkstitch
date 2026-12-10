import sys, os
from PIL import Image, ImageDraw
from cli_anything_inkstitch.trace import glyph_columns as gc
pal=[(220,0,0),(0,140,0),(0,0,220),(200,120,0),(160,0,160),(0,150,150)]
S=float(os.environ.get('S','50')); tiles=[]
for spec in sys.argv[2:]:
    font,ch,h=spec.rsplit(':',2)
    for join in (False,True):
        lt=gc.plan_text(gc.static_font(font,None),ch,float(h),join_seams=join)[0]
        pts=[q for c in lt.contours for q in c]; x0=min(q[0] for q in pts);y0=min(q[1] for q in pts);x1=max(q[0] for q in pts);y1=max(q[1] for q in pts)
        im=Image.new('RGB',(int((x1-x0)*S)+40,int((y1-y0)*S)+50),'white'); d=ImageDraw.Draw(im)
        T=lambda q:((q[0]-x0)*S+20,(y1-q[1])*S+20)
        for c in lt.contours: d.line([T(q) for q in c]+[T(c[0])],fill=(170,170,170))
        for k,c in enumerate(lt.columns):
            cl=pal[k%6]
            for a,b in zip(c.left,c.right): d.line([T(a),T(b)],fill=cl)
            d.line([T(q) for q in c.left],fill=cl); d.line([T(q) for q in c.right],fill=cl)
        d.text((5,im.height-14),f"{font.split('/')[-1][:10]} {ch}{h} {'join' if join else 'off'}",fill=(0,0,0)); tiles.append(im)
W=sum(t.width+10 for t in tiles); out=Image.new('RGB',(W,max(t.height for t in tiles)),'white'); x=0
for t in tiles: out.paste(t,(x,0)); x+=t.width+10
out.save(sys.argv[1])
