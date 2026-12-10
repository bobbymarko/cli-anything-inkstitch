"""P1-32: what the engine sews across the ripple usual ranges.

One closed ripple stroke: a 10 mm radius circle in a mm-unit document, so plan
coordinates are mm. A closed ripple is concentric rings shrinking to the
centre (lib/stitches/ripple_stitch.py) joined into ONE spiral (seen on the
plotted plan; a first version clustered radii into rings and failed its
control). So: unwrap each point's angle about the centre; turns = total
angle / 2pi, and the gap is how far the radius drops over one full turn.

Control: line_count 10 (engine default) must give ~10 turns ~1 mm apart, or
the measurement is wrong.
Usage: python docs/evidence/P1-32/ripple.py > docs/evidence/P1-32/ripple.json
"""
import json
import math
import tempfile
from pathlib import Path

from click.testing import CliRunner

from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks, stitch_plan_svg
from cli_anything_inkstitch.cli import root

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
CIRCLE = ('<path id="e" d="M30,20 A10,10 0 1 1 10,20 A10,10 0 1 1 30,20 Z" fill="none" '
          'stroke="#000000" stroke-width="0.3" inkstitch:stroke_method="ripple_stitch" {a}/>')


def points(attrs):
    with tempfile.TemporaryDirectory() as d:
        svg = Path(d) / "d.svg"
        a = " ".join(f'inkstitch:{k}="{v}"' for k, v in attrs.items())
        svg.write_text(f'<svg {NS} width="40mm" height="40mm" viewBox="0 0 40 40">'
                       '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
                       f'{CIRCLE.format(a=a)}</svg>')
        proj = str(Path(d) / "p.json")
        r = CliRunner().invoke(root, ["--json", "document", "open", "--project", proj, "--svg", str(svg)])
        assert r.exit_code == 0, r.output
        blocks = extract_stitch_blocks(stitch_plan_svg(proj))
        return [pt for b in blocks["blocks"] for p in b["paths"]
                for pt in (p["points"] if isinstance(p, dict) else p)]


def spiral(pts):
    """(turns, radial gaps over one turn) of a spiral about (20, 20)."""
    th, r, acc = [], [], 0.0
    prev = None
    for x, y in pts:
        a = math.atan2(y - 20, x - 20)
        if prev is not None:
            d = a - prev
            d = (d + math.pi) % (2 * math.pi) - math.pi
            acc += d
        prev = a
        th.append(abs(acc))
        r.append(math.hypot(x - 20, y - 20))
    gaps = []
    j = 0
    for i in range(len(th)):
        while j < len(th) and th[j] < th[i] + 2 * math.pi:
            j += 1
        if j >= len(th):
            break
        t = (th[i] + 2 * math.pi - th[j - 1]) / ((th[j] - th[j - 1]) or 1)
        gaps.append(r[i] - (r[j - 1] + t * (r[j] - r[j - 1])))
    return (th[-1] / (2 * math.pi) if th else 0.0), gaps


def case(attrs):
    pts = points(attrs)
    turns, gaps = spiral(pts)
    gaps = sorted(gaps)
    return {"attrs": attrs, "stitches": len(pts), "turns": round(turns, 2),
            "min_gap_mm": round(gaps[0], 2) if gaps else None,
            "median_gap_mm": round(gaps[len(gaps) // 2], 2) if gaps else None,
            "max_gap_mm": round(gaps[-1], 2) if gaps else None,
            "outer_mm": round(max(math.hypot(x - 20, y - 20) for x, y in pts), 2)}


CASES = (
    [{}]  # control: engine defaults (line_count 10)
    + [{"line_count": n} for n in (1, 2, 3, 5, 20, 30, 50, 100, 200)]
    + [{"exponent": e} for e in (0.1, 0.3, 0.5, 2, 3, 5, 10)]
    + [{"skip_start": s} for s in (1, 3, 5, 9, 10, 20)]
    + [{"skip_end": s} for s in (1, 3, 9, 10)]
    + [{"skip_start": 5, "skip_end": 5}, {"skip_start": -3}]
)

if __name__ == "__main__":
    print(json.dumps([case(c) for c in CASES], indent=1))
