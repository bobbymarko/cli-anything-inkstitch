"""Control: the planner's 'o' ring with its geometry replaced by a perfect annulus (same pairs,
same seam overlap). If the perfect ring crosses itself as often, the crossings are the seam."""
import sys, os, math, subprocess
sys.path.insert(0,'/tmp/p126')
from xloc import render, xs
from cli_anything_inkstitch.trace import glyph_columns as gc
font='/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
MM=96/25.4
def ring_svg(cols, path, pc):
    tx=gc.make_transform(MM, 20*MM, 10*MM)
    body=''.join(f'<path id="r{k}" d="{gc.satin_d(c,tx)}" style="fill:none;stroke:#222;stroke-width:0.4" inkstitch:satin_column="True" inkstitch:pull_compensation_mm="{pc}" inkstitch:contour_underlay="False" inkstitch:center_walk_underlay="False" inkstitch:zigzag_underlay="False" inkstitch:ties="3"/>' for k,c in enumerate(cols))
    open(path,'w').write(f'<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" width="{40*MM:.3f}" height="{20*MM:.3f}" viewBox="0 0 {40*MM:.3f} {20*MM:.3f}">{body}</svg>')
def measure(path):
    pj=path+'.json'
    if os.path.exists(pj): os.remove(pj)
    subprocess.run([sys.executable,'-m','cli_anything_inkstitch','--json','document','open','--svg',path,'--project',pj],check=True,capture_output=True)
    out=[]
    for k in range(10):
        try: bl=render(pj,f'r{k}')['blocks']
        except Exception: break
        for b in bl:
            for p in b['paths']:
                x,n=xs(p); out.append((len(x),n,[(i,j) for i,j,*_ in x]))
    return out
for ch,h in (('o',6.0),('0',4.0)):
    lt=gc.plan_text(gc.static_font(font,None),ch,h)[0]; c=lt.columns[0]
    cx=sum(p[0] for p in c.left+c.right)/(2*len(c.left)); cy=sum(p[1] for p in c.left+c.right)/(2*len(c.left))
    rl=sum(math.dist(p,(cx,cy)) for p in c.left)/len(c.left); rr=sum(math.dist(p,(cx,cy)) for p in c.right)/len(c.right)
    L=[];R=[]
    for a,b in zip(c.left,c.right):
        th=math.atan2((a[1]+b[1])/2-cy,(a[0]+b[0])/2-cx)
        L.append((cx+rl*math.cos(th),cy+rl*math.sin(th))); R.append((cx+rr*math.cos(th),cy+rr*math.sin(th)))
    perfect=gc.PlannedColumn(L,R,True)
    for name,cols in (('planned',[c]),('perfect',[perfect])):
        for pc in ('0.2','0'):
            ring_svg(cols,f'ctl_{ch}_{name}_{pc}.svg',pc)
            print(ch,h,name,'pull',pc,[m[:2] for m in measure(f'ctl_{ch}_{name}_{pc}.svg')], measure(f'ctl_{ch}_{name}_{pc}.svg')[0][2][:8])
    # same perfect ring with no seam overlap (drop the pairs past the closing one)
    mids=[((a[0]+b[0])/2,(a[1]+b[1])/2) for a,b in zip(L,R)]
    end=max(i for i in range(1,len(L)) if math.dist(mids[i],mids[0])<1e-6) if any(math.dist(mids[i],mids[0])<1e-6 for i in range(1,len(L))) else None
    print(' closing pair index', end, 'of', len(L))
    if end:
        ring_svg([gc.PlannedColumn(L[:end+1],R[:end+1],True)],f'ctl_{ch}_noover.svg','0.2')
        print(ch,'perfect, no overlap, pull 0.2',[m[:2] for m in measure(f'ctl_{ch}_noover.svg')])
