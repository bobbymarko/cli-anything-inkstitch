"""P1-33: the closed satin rings of the reference designs keep every stitch,
locks included, between their rails, also at the seam.

P1-22's whole-design render seemed to show a tie-in tail sticking out past
cap_logo's ring at 3 o'clock. Measured on the engine's plan, nothing leaves
the ring: the tie-in lock sits on the centreline, the tie-off runs along the
last rung, and the outermost needle drop is the outer rail itself. What the
render showed is the seam rung: the column starts and ends on the 0 degree
rung, the circle's rightmost point, so its two full-width stitches reach
further right than the neighbouring zigzag peaks, which sit a fraction of a
degree off it (docs/evidence/P1-33/).

Control: the rails' radii are known by construction (tools/reference_designs.py).
"""

from __future__ import annotations

import math
import pathlib
import shutil

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks, stitch_plan_svg
from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root

REF = pathlib.Path(__file__).parent / "fixtures" / "reference"
MM = 96 / 25.4
pytestmark = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")

# fixture, ring colour, centre (mm), inner and outer rail radius (mm)
RINGS = [
    ("cap_logo", "#D4A017", 30.0, 22.0, 25.0),
    ("round_patch", "#111111", 42.5, 33.5, 37.5),
]
TOL_MM = 0.02


def _ring_points(tmp_path, fixture, color):
    svg = tmp_path / f"{fixture}.svg"
    shutil.copy(REF / f"{fixture}.svg", svg)
    proj = str(tmp_path / f"{fixture}.json")
    r = CliRunner().invoke(root, ["--json", "document", "open", "--project", proj, "--svg", str(svg)])
    assert r.exit_code == 0, r.output
    blocks = [b for b in extract_stitch_blocks(stitch_plan_svg(proj))["blocks"]
              if b["color"].upper() == color]
    assert len(blocks) == 1
    return [pt for p in blocks[0]["paths"] for pt in (p["points"] if isinstance(p, dict) else p)]


@pytest.mark.parametrize("fixture,color,c,r_in,r_out", RINGS)
def test_ring_stitches_stay_between_the_rails(tmp_path, fixture, color, c, r_in, r_out):
    pts = _ring_points(tmp_path, fixture, color)
    radii = [math.hypot(x / MM - c, y / MM - c) for x, y in pts]
    # the control: the satin does reach both rails
    assert abs(max(radii) - r_out) < TOL_MM and abs(min(radii) - r_in) < TOL_MM
    # tie-in and tie-off (the first and last few stitches) stay inside too
    for r in radii[:6] + radii[-8:]:
        assert r_in - TOL_MM <= r <= r_out + TOL_MM
