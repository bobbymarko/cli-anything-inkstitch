"""P1-1a evidence: a hand-edited satin with unequal rails, sewn by the engine.

Drives the editor's real edit path (artifact.design_model.apply_edits, op
set_path) on a rung-less 4 mm arched satin, then asks the engine for the stitch
plan and measures how far each column-crossing stitch leans off square.

Run once on the code before the merge of upstream #19 and once after:

    python docs/evidence/P1-1a/hand_edited/hand_edited_satin.py --out docs/evidence/P1-1a/hand_edited/before
    python docs/evidence/P1-1a/hand_edited/hand_edited_satin.py --out docs/evidence/P1-1a/hand_edited/after

Three columns per run, all in one px-unit document (1 mm = 96/25.4 px):

* control_slanted — straight 40 x 4 mm column with explicit rungs leaning
  2 mm over 4 mm: the measurement must read ~26.6 deg (atan(2/4)). This is the
  known answer that validates the slant measurement itself (CLAUDE.md 4a).
* control_square  — the arch before any edit (equal node counts): ~0 deg.
* edited          — the same arch after a set_path edit that leaves the outer
  rail with 13 nodes and the inner with 7, extra nodes bunched at the left end
  (node inserts while reshaping). Before #19 the engine pairs node i to node i
  and the zigzag leans; after, square pairing rungs are added.

"Slant" = angle between a stitch and the column's local cross direction
(radial for the arch, vertical for the straight column), over stitches that
cross at least 3 of the 4 mm. Underlay crossings count too: they are paired
the same way.
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import statistics
import subprocess
import sys
from pathlib import Path

MM = 96 / 25.4
W_MM, H_MM = 100, 60
# arch: centre, inner/outer radius (mm), sweep (deg, SVG y-down so 200..340 is an upper arch)
CX, CY, R_IN, R_OUT, A0, A1 = 50, 50, 30, 34, 200, 340


def _arc(r_mm, n):
    pts = []
    for i in range(n):
        t = math.radians(A0 + (A1 - A0) * i / (n - 1))
        pts.append(((CX + r_mm * math.cos(t)) * MM, (CY + r_mm * math.sin(t)) * MM))
    return pts


def _arc_bunched(r_mm, n_even, extra):
    """n_even evenly spaced nodes plus `extra` more inserted in the first span."""
    pts = _arc(r_mm, n_even)
    t0, t1 = math.radians(A0), math.radians(A0 + (A1 - A0) / (n_even - 1))
    ins = []
    for k in range(1, extra + 1):
        t = t0 + (t1 - t0) * k / (extra + 1)
        ins.append(((CX + r_mm * math.cos(t)) * MM, (CY + r_mm * math.sin(t)) * MM))
    return [pts[0], *ins, *pts[1:]]


def _poly(pts):
    return "M " + " L ".join(f"{x:.3f},{y:.3f}" for x, y in pts)


def designs():
    # control_slanted: rails y = 5 mm and 9 mm, x 5..45 mm; rungs lean +2 mm in x
    y0, y1 = 5 * MM, 9 * MM
    slanted = _poly([(5 * MM, y0), (45 * MM, y0)]) + " " + _poly([(5 * MM, y1), (45 * MM, y1)])
    for x in range(10, 41, 5):
        slanted += f" M {x * MM:.3f},{y0 - 0.3 * MM:.3f} L {(x + 2.3) * MM:.3f},{y1 + 0.3 * MM:.3f}"
    square = _poly(_arc(R_OUT, 7)) + " " + _poly(_arc(R_IN, 7))
    edited = _poly(_arc_bunched(R_OUT, 7, 6)) + " " + _poly(_arc(R_IN, 7))
    return slanted, square, edited


def cross_dir(name, mx, my):
    if name == "control_slanted":
        return 0.0, 1.0
    dx, dy = mx - CX * MM, my - CY * MM
    n = math.hypot(dx, dy)
    return dx / n, dy / n


def width_along(name, a, c):
    ux, uy = cross_dir(name, (a[0] + c[0]) / 2, (a[1] + c[1]) / 2)
    return abs((c[0] - a[0]) * ux + (c[1] - a[1]) * uy)


def slants(name, blocks):
    out = []
    for b in blocks:
        for p in b["paths"]:
            for a, c in zip(p, p[1:]):
                if width_along(name, a, c) < 3.0 * MM:        # not a column crossing
                    continue
                ux, uy = cross_dir(name, (a[0] + c[0]) / 2, (a[1] + c[1]) / 2)
                sx, sy = c[0] - a[0], c[1] - a[1]
                cos = abs(sx * ux + sy * uy) / math.hypot(sx, sy)
                out.append(math.degrees(math.acos(min(1.0, cos))))
    return out


def draw(path, rails_d, blocks, scale=6):
    from PIL import Image, ImageDraw
    from cli_anything_inkstitch.artifact.gate import flatten_path
    from cli_anything_inkstitch.artifact.design_model import split_subpaths
    img = Image.new("RGB", (int(W_MM * scale), int(H_MM * scale)), "white")
    s = scale / MM
    d = ImageDraw.Draw(img)
    for sub in split_subpaths(rails_d):
        pts = [(x * s, y * s) for x, y in flatten_path(sub)]
        d.line(pts, fill=(180, 180, 180), width=1)
    for b in blocks:
        for p in b["paths"]:
            d.line([(x * s, y * s) for x, y in p], fill=(20, 60, 200), width=1)
    img.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, type=Path)
    args = ap.parse_args()
    from cli_anything_inkstitch.artifact.design_model import (
        apply_edits, extract_stitch_blocks, stitch_plan_svg)

    out = args.out.resolve()
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    slanted, square, edited = designs()
    report = {}
    for name, start_d, edit_d in (("control_slanted", slanted, None),
                                  ("control_square", square, None),
                                  ("edited", square, edited)):
        work = out / "_work" / name
        work.mkdir(parents=True)
        svg = work / "design.svg"
        svg.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
            f'width="{W_MM * MM:.3f}" height="{H_MM * MM:.3f}" viewBox="0 0 {W_MM * MM:.3f} {H_MM * MM:.3f}">'
            f'<path id="s" style="fill:none;stroke:#1f3fbf;stroke-width:0.5" '
            f'inkstitch:satin_column="True" d="{start_d}"/></svg>\n')
        proj = work / "design.json"
        subprocess.run([sys.executable, "-m", "cli_anything_inkstitch", "--json", "document", "open",
                        "--svg", str(svg), "--project", str(proj)], check=True, capture_output=True)
        edit_result = None
        if edit_d is not None:
            edit_result = apply_edits(str(proj), [{"op": "set_path", "id": "s", "d": edit_d}])["results"][0]
        from lxml import etree
        final_d = etree.parse(str(svg)).getroot().xpath("//*[@id='s']")[0].get("d")
        blocks = extract_stitch_blocks(stitch_plan_svg(str(proj)))["blocks"]
        sl = sorted(slants(name, blocks))
        n_st = sum(len(p) for b in blocks for p in b["paths"])
        report[name] = {
            "stitches": n_st,
            "crossings": len(sl),
            "slant_median_deg": round(statistics.median(sl), 1) if sl else None,
            "slant_p90_deg": round(sl[int(0.9 * (len(sl) - 1))], 1) if sl else None,
            "slant_max_deg": round(sl[-1], 1) if sl else None,
            "rungs_added": (edit_result or {}).get("rungs_added", 0),
            "subpaths_in_d": final_d.count("M"),
        }
        draw(out / f"{name}.png", final_d, blocks)
        print(name, report[name])
    shutil.rmtree(out / "_work")
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
