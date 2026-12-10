"""P1-21: what the engine sews at each end of the hand-picked usual ranges.

Each case is one element in a mm-unit document (viewBox in mm, so plan
coordinates are mm). Stitch lengths are segment lengths WITHIN one plan path
(a path is a continuous stitch section; jumps start a new path), so travel the
engine jumps is never counted as a stitch. Controls with a known answer run
first: Ink/Stitch defaults (fill max 4 mm, lib/elements/fill_stitch.py
max_stitch_length; running 2.5 mm, lib/elements/stroke.py
running_stitch_length) must come back as those lengths, or the measurement is
wrong. The documents declare inkstitch_svg_version 4 (lib/update.py
INKSTITCH_SVG_VERSION): at 3, _update_to_four stamps max_stitch_length_mm=3 on
every fill and the "default" control silently measures 3 mm.

Usage: python docs/evidence/P1-21/measure.py > docs/evidence/P1-21/measure.json
"""
import json
import math
import os
import sys
import tempfile
from pathlib import Path

from click.testing import CliRunner

from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks, stitch_plan_svg
from cli_anything_inkstitch.cli import root

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
SQUARE = '<path id="e" d="M5,5 L35,5 L35,35 L5,35 Z" fill="#ff0000" {a}/>'
LINE = '<path id="e" d="M5,20 L35,20" fill="none" stroke="#000000" stroke-width="0.3" {a}/>'
# 5 mm radius circle: curve fidelity of long running stitches
CIRCLE = ('<path id="e" d="M25,20 A5,5 0 1 1 15,20 A5,5 0 1 1 25,20" fill="none" '
          'stroke="#000000" stroke-width="0.3" {a}/>')
SATIN = ('<path id="e" d="M10,10 L30,10 M10,14 L30,14" fill="none" stroke="#000000" '
         'stroke-width="0.3" inkstitch:satin_column="True" {a}/>')


def plan(shape, attrs):
    with tempfile.TemporaryDirectory() as d:
        svg = Path(d) / "d.svg"
        a = " ".join(f'inkstitch:{k}="{v}"' for k, v in attrs.items())
        svg.write_text(f'<svg {NS} width="40mm" height="40mm" viewBox="0 0 40 40">'
                       f'<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
                       f'{shape.format(a=a)}</svg>')
        proj = str(Path(d) / "p.json")
        r = CliRunner().invoke(root, ["--json", "document", "open", "--project", proj, "--svg", str(svg)])
        assert r.exit_code == 0, r.output
        return extract_stitch_blocks(stitch_plan_svg(proj))


def lengths(blocks):
    out = []
    for b in blocks["blocks"]:
        for p in b["paths"]:
            pts = p["points"] if isinstance(p, dict) else p
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                out.append(math.hypot(x1 - x0, y1 - y0))
    return out


def summary(ls):
    s = sorted(ls)
    pct = lambda q: round(s[min(len(s) - 1, int(q * len(s)))], 3)
    return {"stitches": len(s), "p50_mm": pct(0.5), "p95_mm": pct(0.95), "max_mm": round(s[-1], 3)}


def circle_error(blocks, cx=20.0, cy=20.0, r=5.0):
    """Largest distance from the true circle to the stitched polygon (chord sag)."""
    worst = 0.0
    for b in blocks["blocks"]:
        for p in b["paths"]:
            pts = p["points"] if isinstance(p, dict) else p
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                mx, my = (x0 + x1) / 2, (y0 + y1) / 2
                worst = max(worst, r - math.hypot(mx - cx, my - cy))
    return round(worst, 3)


CASES = [
    ("control fill default", SQUARE, {"fill_method": "auto_fill"}),
    ("control running default", LINE, {}),
]
for v in ["0.1", "0.5", "1", "1.5", "2", "3", "5", "7", "10"]:
    CASES.append((f"fill max_stitch_length_mm={v}", SQUARE,
                  {"fill_method": "auto_fill", "max_stitch_length_mm": v}))
for v in ["0.15", "0.2", "0.25", "0.4", "0.6", "1", "2", "5"]:
    CASES.append((f"fill row_spacing_mm={v}", SQUARE,
                  {"fill_method": "auto_fill", "row_spacing_mm": v}))
for v in ["0.1", "0.5", "1", "1.5", "2.5", "4", "6", "10"]:
    CASES.append((f"running line running_stitch_length_mm={v}", LINE, {"running_stitch_length_mm": v}))
    CASES.append((f"running circle r5 running_stitch_length_mm={v}", CIRCLE, {"running_stitch_length_mm": v}))
for v in ["0.1", "0.2", "0.3", "0.4", "0.6", "1", "5"]:
    CASES.append((f"satin 4mm zigzag_spacing_mm={v}", SATIN, {"zigzag_spacing_mm": v}))

if __name__ == "__main__":
    out = []
    for name, shape, attrs in CASES:
        b = plan(shape, attrs)
        row = {"case": name, **summary(lengths(b))}
        if shape is CIRCLE:
            row["circle_sag_mm"] = circle_error(b)
        out.append(row)
        print(json.dumps(row), file=sys.stderr)
    json.dump(out, sys.stdout, indent=1)
