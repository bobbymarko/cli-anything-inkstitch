"""P1-32: the bootstrap's `cross_stitch_half` stitch type was invented.

It wrote fill_method="cross_stitch_half", which is no option of the engine's
fill_method combo (lib/elements/fill_stitch.py FillStitch.fill_method,
options mined into schema/engine_params.json). The engine compares
fill_method against known ids only (FillStitch.to_stitch_groups), so an
unknown id falls through to the tatami branch. Half crosses are
fill_method="cross_stitch" + cross_stitch_method="half_cross".

Controls: no fill_method (tatami, the engine default) and fill_method
"cross_stitch" with half_cross. Prints the plan signature of each.
Usage: python docs/evidence/P1-32/cross_stitch_half.py
"""
import tempfile
from pathlib import Path

from click.testing import CliRunner

from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks, stitch_plan_svg
from cli_anything_inkstitch.cli import root

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'


def plan(attrs):
    with tempfile.TemporaryDirectory() as d:
        svg = Path(d) / "d.svg"
        a = " ".join(f'inkstitch:{k}="{v}"' for k, v in attrs.items())
        svg.write_text(f'<svg {NS} width="40mm" height="40mm" viewBox="0 0 40 40">'
                       '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
                       f'<path id="e" d="M5,5 L35,5 L35,35 L5,35 Z" fill="#ff0000" {a}/></svg>')
        proj = str(Path(d) / "p.json")
        r = CliRunner().invoke(root, ["--json", "document", "open", "--project", proj, "--svg", str(svg)])
        assert r.exit_code == 0, r.output
        blocks = extract_stitch_blocks(stitch_plan_svg(proj))
        pts = [tuple(round(c, 3) for c in pt) for b in blocks["blocks"] for p in b["paths"]
               for pt in (p["points"] if isinstance(p, dict) else p)]
        return pts


if __name__ == "__main__":
    tatami = plan({})
    invented = plan({"fill_method": "cross_stitch_half"})
    half = plan({"fill_method": "cross_stitch", "cross_stitch_method": "half_cross"})
    print("tatami (no fill_method):        ", len(tatami), "points")
    print("fill_method=cross_stitch_half:  ", len(invented), "points, identical to tatami:", invented == tatami)
    print("cross_stitch + half_cross:      ", len(half), "points, identical to tatami:", half == tatami)
