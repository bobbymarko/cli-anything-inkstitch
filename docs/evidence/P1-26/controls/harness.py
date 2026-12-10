"""python harness.py prefix FONT TEXT HEIGHT [extra text-to-satin args...] -> per-column crossings (ties+underlay off)"""
import json, subprocess, sys, os
sys.path.insert(0, '/tmp/p126')
from xloc import render, xs
from lxml import etree
pre, font, text, h = sys.argv[1:5]; extra = sys.argv[5:]
MM = 96/25.4
def cli(*a):
    r = subprocess.run([sys.executable, '-m', 'cli_anything_inkstitch', '--json', *a], capture_output=True, text=True)
    if r.returncode: raise SystemExit(r.stdout + r.stderr)
    return json.loads(r.stdout) if r.stdout.strip() else {}
w = max(40, len(text) * float(h) * 1.2); hh = float(h) * 3
svg = f'{pre}.svg'
open(svg, 'w').write(f'<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" width="{w*MM:.3f}" height="{hh*MM:.3f}" viewBox="0 0 {w*MM:.3f} {hh*MM:.3f}">\n</svg>\n')
for f in (f'{pre}.json',):
    if os.path.exists(f): os.remove(f)
cli('document', 'open', '--svg', svg, '--project', f'{pre}.json')
out = cli('tools', 'text-to-satin', '--project', f'{pre}.json', '--font', font, '--text', text, '--height-mm', h,
          '--cx-mm', str(w/2), '--cy-mm', str(hh/2), '--color', '#222222', *extra)
print('failed', out.get('failed_plans'))
cli('document', 'save', '--project', f'{pre}.json', '--svg-out', f'{pre}_full.svg')
subprocess.run([sys.executable, '/home/user/cli-anything-inkstitch/docs/evidence/P1-26/strip_measure.py', f'{pre}_full.svg', f'{pre}_m.svg', '--no-ties'], check=True)
os.remove(f'{pre}.json')
cli('document', 'open', '--svg', f'{pre}_m.svg', '--project', f'{pre}.json')
NS = '{http://www.w3.org/2000/svg}'
ids = [p.get('id') for p in etree.parse(f'{pre}_m.svg').getroot().iter(NS + 'path')
       if (p.get('{http://inkstitch.org/namespace}satin_column') or '').lower() == 'true']
tot = 0
for cid in ids:
    p = render(f'{pre}.json', cid)
    for b in p['blocks']:
        for path in b['paths']:
            x, n = xs(path); tot += len(x)
            locs = sorted({(round(path[i][0]/MM,1), round(path[i][1]/MM,1)) for i, j, *_ in x})[:4]
            print(cid, len(x), n, x[:6], locs)
print('TOTAL', tot)
