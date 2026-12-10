import math, sys
from shapely.geometry import LineString
from shapely.strtree import STRtree
from cli_anything_inkstitch.trace import glyph_columns as gc
def zig(c, spacing=0.4, pc=0.1):
    P=list(zip(c.left,c.right)); pts=[]; side=0
    for (a0,b0),(a1,b1) in zip(P,P[1:]):
        n=max(1,math.ceil(max(math.dist(a0,a1),math.dist(b0,b1))/spacing))
        for k in range(n):
            t=k/n; a=(a0[0]+(a1[0]-a0[0])*t,a0[1]+(a1[1]-a0[1])*t); b=(b0[0]+(b1[0]-b0[0])*t,b0[1]+(b1[1]-b0[1])*t)
            d=math.dist(a,b) or 1; u=((b[0]-a[0])/d,(b[1]-a[1])/d)
            a=(a[0]-u[0]*pc,a[1]-u[1]*pc); b=(b[0]+u[0]*pc,b[1]+u[1]*pc)
            pts.append(a if side==0 else b); side^=1
    segs=[LineString([pts[i],pts[i+1]]) for i in range(len(pts)-1) if pts[i]!=pts[i+1]]
    return segs
def total(lt):
    S=[zig(c) for c in lt.columns]; w=b=0
    for x,segs in enumerate(S):
        t=STRtree(segs); w+=sum(1 for i,s in enumerate(segs) for j in t.query(s) if int(j)>i+1 and s.crosses(segs[int(j)]))
        for y in range(x+1,len(S)):
            t2=STRtree(S[y]); b+=sum(1 for s in segs for j in t2.query(s) if s.crosses(S[y][int(j)]))
    return w,b,w+b
if __name__=='__main__':
    for s in sys.argv[1:]:
        font,ch,h=s.rsplit(':',2); f=gc.static_font(font,None)
        o=gc.plan_text(f,ch,float(h),join_seams=False)[0]; n=gc.plan_text(f,ch,float(h))[0]
        print(s.split('/')[-1], total(o), total(n))
