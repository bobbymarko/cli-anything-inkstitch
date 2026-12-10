import json, subprocess, sys, tempfile
from shapely.geometry import LineString
from shapely.strtree import STRtree
from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
def render(project, cid):
    with tempfile.NamedTemporaryFile(suffix='.svg') as f:
        subprocess.run([sys.executable,'-m','cli_anything_inkstitch','--json','preview','generate','--project',project,'--out',f.name,'--id',cid],check=True,capture_output=True)
        return extract_stitch_blocks(open(f.name,'rb').read())
def xs(path):
    segs=[LineString([path[i],path[i+1]]) for i in range(len(path)-1) if path[i]!=path[i+1]]
    t=STRtree(segs); out=[]
    for i,s in enumerate(segs):
        for j in t.query(s):
            j=int(j)
            if j>i+1 and segs[i].crosses(segs[j]): out.append((i,j,round(segs[i].length,2),round(segs[j].length,2)))
    return out,len(segs)
if __name__ == "__main__":
  for cid in sys.argv[2:]:
    p=render(sys.argv[1],cid)
    for b in p['blocks']:
        for path in b['paths']:
            print(cid, xs(path))
