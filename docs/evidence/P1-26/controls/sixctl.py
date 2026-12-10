"""Control: the planner's 4 mm '6' (one column) cut into two at its joint: the bowl up to where it
returns to its own start, and the stem + hook after it. Same rungs, same stitches; only which
column each belongs to changes."""
import sys, math
sys.path.insert(0,'/tmp/p126')
from ringctl import ring_svg, measure
from cli_anything_inkstitch.trace import glyph_columns as gc
font='/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'
lt=gc.plan_text(gc.static_font(font,None),'6',4.0)[0]; c=lt.columns[0]
mids=[((a[0]+b[0])/2,(a[1]+b[1])/2) for a,b in zip(c.left,c.right)]
n=len(mids)
k=min(range(n//2,n), key=lambda i: math.dist(mids[i],mids[0]))
print('pairs',n,'split at',k, 'dist to start', round(math.dist(mids[k],mids[0]),2))
whole=[c]; split=[gc.PlannedColumn(c.left[:k+1],c.right[:k+1]), gc.PlannedColumn(c.left[k:],c.right[k:])]
for name,cols in (('one column',whole),('split at joint',split)):
    ring_svg(cols,f'six_{name[:3]}.svg','0.2'); print(name,[m[:2] for m in measure(f'six_{name[:3]}.svg')])
