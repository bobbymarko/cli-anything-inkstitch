"""Per satin column: engine stitches that cross a NON-adjacent stitch of the same column.
Renders each column alone (preview generate --id) so stitches map to one element."""
import json, re, subprocess, sys, tempfile
from lxml import etree
from shapely.geometry import LineString
from shapely.strtree import STRtree
from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks

def crossings(path):
    segs = [LineString([path[i], path[i+1]]) for i in range(len(path)-1) if path[i] != path[i+1]]
    tree = STRtree(segs); n = 0
    for i, s in enumerate(segs):
        for j in tree.query(s):
            j = int(j)
            if j > i + 1 and segs[i].crosses(segs[j]):
                n += 1
    return n, len(segs)

def per_column(project, svg, only=None):
    NS='{http://www.w3.org/2000/svg}'
    ids=[p.get('id') for p in etree.parse(svg).getroot().iter(NS+'path')
         if (p.get('{http://inkstitch.org/namespace}satin_column') or '').lower()=='true']
    out={}
    for cid in ids:
        if only and not re.search(only, cid): continue
        with tempfile.NamedTemporaryFile(suffix='.svg') as f:
            r=subprocess.run([sys.executable,'-m','cli_anything_inkstitch','--json','preview','generate',
                              '--project',project,'--out',f.name,'--id',cid],capture_output=True,text=True)
            if r.returncode: out[cid]=('ERR', r.stdout[-200:]); continue
            plan=extract_stitch_blocks(open(f.name,'rb').read())
        n=tot=0
        for b in plan['blocks']:
            for path in b['paths']:
                a,c=crossings(path); n+=a; tot+=c
        out[cid]=(n,tot)
    return out

if __name__=='__main__':
    res=per_column(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv)>3 else None)
    for k,v in res.items(): print(k, v)
