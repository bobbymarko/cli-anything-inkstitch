"""How evenly a fill's rows follow its centre line: angle between each long
stitch and the guide's local direction (lines mod 180), report median and
spread (p90 - p10). Rows that keep one angle on a bending band spread by the
band's bend; rows that follow the band stay near one value."""
import sys, math
from lxml import etree
from shapely.geometry import LineString, Point
from cli_anything_inkstitch.artifact.design_model import _render_plan, extract_stitch_blocks
from cli_anything_inkstitch.binary import discover

def stats(svg, guide_pts, color, min_len):
    bl = extract_stitch_blocks(_render_plan(discover(), svg, None))["blocks"]
    g = LineString(guide_pts)
    out = []
    for b in bl:
        if (b.get("color") or "").lower() != color: continue
        for p in b["paths"]:
            for a, c in zip(p, p[1:]):
                if math.dist(a, c) < min_len: continue
                m = ((a[0]+c[0])/2, (a[1]+c[1])/2)
                s = g.project(Point(m))
                q0 = g.interpolate(max(0, s-2)); q1 = g.interpolate(min(g.length, s+2))
                ax = math.atan2(q1.y-q0.y, q1.x-q0.x); st = math.atan2(c[1]-a[1], c[0]-a[0])
                dd = (st - ax + math.pi/2) % math.pi - math.pi/2
                out.append(abs(math.degrees(dd)))
    out.sort()
    n = len(out)
    return n, round(out[n//2],1), round(out[int(n*.1)],1), round(out[int(n*.9)],1)
