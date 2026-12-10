"""P1-4: needle-penetration density of the reference designs, per element type.

Run from the repo root:  python docs/evidence/P1-4/measure_density.py [--controls]

For each design and each element type (tatami fill / satin / lettering):
  stitches  = penetrations in the engine's stitch plan for just those elements
              (preview of those ids; every plan vertex is a penetration, underlay included)
  area      = drawn area of those shapes (fills: outline with holes; satins: between the rails)
  average   = stitches / area                          [the skill's "0.6-1.5 /mm2" rule]
  peak      = busiest 0.5 mm cell, penetrations / mm2  [tools density-map, the "32/mm2" number]
--controls first measures shapes with a known answer (CLAUDE.md 4a).
"""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from lxml import etree
from shapely.geometry import Polygon
from shapely.ops import unary_union

from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks, split_subpaths, stitch_plan_svg
from cli_anything_inkstitch.artifact.gate import flatten_path
from cli_anything_inkstitch.embroidery.density import density_grid

REPO = Path(__file__).resolve().parents[3]
FIX = REPO / "tests" / "fixtures" / "reference"
MM = 96 / 25.4
INK = "{http://inkstitch.org/namespace}"


def kind(e):
    if (e.get(INK + "satin_column") or "").lower() == "true":
        return "satin"
    st = (e.get("style") or "") + " fill=" + str(e.get("fill"))
    return "fill" if re.search(r"fill:\s*#|fill=#", st) else "stroke"


def fill_area(d):
    shape = None
    for sub in split_subpaths(d):
        pts = flatten_path(sub, 24)
        if len(pts) < 3:
            continue
        p = Polygon(pts).buffer(0)
        shape = p if shape is None else shape.symmetric_difference(p)   # even-odd holes
    return shape


def satin_area(d):
    subs = [flatten_path(s, 24) for s in split_subpaths(d)]
    from shapely.geometry import LineString
    rails = sorted(subs, key=lambda p: LineString(p).length if len(p) > 1 else 0, reverse=True)[:2]
    a, b = rails
    closed = math.dist(a[0], a[-1]) < 1e-3 and math.dist(b[0], b[-1]) < 1e-3
    if closed:                                         # ring: area between two closed rails
        pa, pb = Polygon(a).buffer(0), Polygon(b).buffer(0)
        return pa.symmetric_difference(pb)
    if math.dist(a[0], b[0]) + math.dist(a[-1], b[-1]) > math.dist(a[0], b[-1]) + math.dist(a[-1], b[0]):
        b = b[::-1]
    return Polygon(list(a) + list(b[::-1])).buffer(0)


def project_for(svg_text, work):
    svg, proj = work / "d.svg", work / "d.json"
    svg.write_text(svg_text)
    subprocess.run([sys.executable, "-m", "cli_anything_inkstitch", "--json", "document", "open",
                    "--svg", str(svg), "--project", str(proj)], check=True, capture_output=True)
    return str(proj), svg


def measure(svg_text, groups):
    """groups: {label: [element ids]} -> {label: stats}."""
    out = {}
    with tempfile.TemporaryDirectory() as td:
        proj, svg = project_for(svg_text, Path(td))
        root = etree.parse(str(svg)).getroot()
        byid = {e.get("id"): e for e in root.iter() if e.get("id")}
        for label, ids in groups.items():
            areas = []
            for i in ids:
                e = byid[i]
                k = kind(e)
                if k == "fill":
                    areas.append(fill_area(e.get("d")))
                elif k == "satin":
                    areas.append(satin_area(e.get("d")))
            area_mm2 = unary_union([a for a in areas if a is not None]).area / MM ** 2
            blocks = extract_stitch_blocks(stitch_plan_svg(proj, ids=ids))["blocks"]
            pts = [q for b in blocks for p in b["paths"] for q in p]
            grid = density_grid(pts, cell_mm=0.5, uu_per_mm=MM)
            out[label] = {"stitches": len(pts), "area_mm2": round(area_mm2, 1),
                          "average_per_mm2": round(len(pts) / area_mm2, 2) if area_mm2 else None,
                          "peak_per_mm2_0.5mm_cell": round(grid.peak(), 1) if grid else None}
    return out


def doc(w_mm, h_mm, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
            f'width="{w_mm * MM:.3f}" height="{h_mm * MM:.3f}" viewBox="0 0 {w_mm * MM:.3f} {h_mm * MM:.3f}">'
            f'{body}</svg>')


def controls():
    s = lambda v: f"{v * MM:.3f}"
    sq = doc(50, 50, f'<path id="sq" d="M{s(5)},{s(5)} H{s(42)} V{s(42)} H{s(5)} Z" style="fill:#c00;stroke:none"/>')
    # 30 x 4 mm satin, rungs at the ends, underlay off: top layer only -> 2 penetrations per 0.4 mm
    # along 30 mm = ~150, over 120 mm2 = ~1.25/mm2
    sat_d = (f"M{s(5)},{s(5)} L{s(35)},{s(5)} M{s(5)},{s(9)} L{s(35)},{s(9)} "
             f"M{s(6)},{s(4.7)} L{s(6)},{s(9.3)}")
    sat = doc(50, 20, f'<path id="sat" d="{sat_d}" style="fill:none;stroke:#00c;stroke-width:0.5" '
                      f'inkstitch:satin_column="True" inkstitch:zigzag_spacing_mm="0.4"/>')
    return {"square_37mm_default_tatami (expect area 1369, average ~1.67 = P0-1's 2281 st)":
            measure(sq, {"fill": ["sq"]})["fill"],
            "satin_30x4mm_no_underlay (expect area 120, ~150 st, average ~1.25)":
            measure(sat, {"satin": ["sat"]})["satin"]}


def designs():
    res = {}
    for f in sorted(FIX.glob("*.svg")):
        text = f.read_text()
        root = etree.fromstring(text.encode())
        els = [e for e in root.iter("{http://www.w3.org/2000/svg}path") if e.get("id")]
        groups = {}
        if f.stem == "small_lettering":
            groups["lettering (satin + its run underpaths)"] = [e.get("id") for e in els]
        elif f.stem == "wide_shape":
            for e in els:
                groups[e.get("id")] = [e.get("id")]
        else:
            for e in els:
                groups.setdefault({"fill": "tatami fill", "satin": "satin"}.get(kind(e), kind(e)), []).append(e.get("id"))
        groups["whole design"] = [e.get("id") for e in els]
        res[f.stem] = measure(text, groups)
    return res


if __name__ == "__main__":
    result = {}
    if "--controls" in sys.argv:
        result["controls"] = controls()
    else:
        result["designs"] = designs()
    print(json.dumps(result, indent=1))
