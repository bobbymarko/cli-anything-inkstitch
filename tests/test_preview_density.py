"""P2-2: `preview density` — low / ok / high over the design.

Known answer for coverage: parallel thread rows at spacing s cover
min(1, 0.37 / s) of the area they cross (0.37 mm = the engine's render
thread, lib/svg/rendering.py stitch_height). docs/evidence/P2-2/controls.py
runs the same check through the engine for fills and satins.
"""

from __future__ import annotations

import json
import pathlib
import shutil

import pytest
from click.testing import CliRunner
from lxml import etree
from shapely.geometry import box

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import coverage as cov

REF = pathlib.Path(__file__).parent / "fixtures" / "reference"
needs_binary = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")


def _rows(spacing, x0=0.0, x1=20.0, y0=0.0, y1=20.0):
    paths, y = [], y0 + spacing / 2
    while y < y1:
        paths.append([(x0, y), (x1, y)])
        y += spacing
    return paths


# spacings that divide the 2 mm cell: otherwise a cell holds 1 or 2 rows
# and its coverage aliases
@pytest.mark.parametrize("spacing", [0.25, 0.4, 0.5, 1.0, 2.0])
def test_parallel_rows_cover_thread_over_spacing(spacing):
    grid = cov.coverage_grid(_rows(spacing), box(0, 0, 20, 20), 1.0, 2.0)
    got = cov.judged_summary(grid)["median_coverage"]
    assert got == pytest.approx(min(1.0, cov.THREAD_WIDTH_MM / spacing), abs=0.04)


def test_low_threshold_is_the_0_6_mm_row_spacing_edge():
    assert cov.LOW_COVERAGE == pytest.approx(0.37 / 0.6, abs=0.005)
    ok = cov.coverage_grid(_rows(0.5), box(0, 0, 20, 20), 1.0, 2.0)
    sparse = cov.coverage_grid(_rows(0.8), box(0, 0, 20, 20), 1.0, 2.0)
    assert cov.judged_summary(ok)["low_cells"] == 0
    assert cov.judged_summary(sparse)["low_share"] > 0.9
    assert len(cov.low_regions(sparse)) == 1


def test_thread_outside_the_art_does_not_count():
    # rows over the whole square, art only the left half: the right half's
    # thread neither raises coverage nor creates judged cells
    grid = cov.coverage_grid(_rows(0.25), box(0, 0, 10, 20), 1.0, 2.0)
    s = cov.judged_summary(grid)
    assert s["median_coverage"] == pytest.approx(1.0, abs=0.01)
    assert s["judged_cells"] <= 50


def test_art_area_of_a_ring_satin_has_its_hole():
    NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
    ring = ("M 30,20 A 10,10 0 1 1 10,20 A 10,10 0 1 1 30,20 Z "
            "M 27,20 A 7,7 0 1 1 13,20 A 7,7 0 1 1 27,20 Z")
    doc = etree.fromstring(
        f'<svg {NS}><path id="r" d="{ring}" fill="none" stroke="#000" '
        f'inkstitch:satin_column="True"/></svg>'.encode())
    area = cov.art_area(doc)
    import math
    assert area.area == pytest.approx(math.pi * (100 - 49), rel=0.02)


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


@needs_binary
def test_sparse_fill_is_low_and_the_normal_one_is_not(tmp_path):
    svg = tmp_path / "d.svg"
    svg.write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
        'width="60mm" height="40mm" viewBox="0 0 60 40">'
        '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
        '<path id="good" d="M3,5 L27,5 L27,35 L3,35 Z" fill="#00aa00"/>'
        '<path id="sparse" d="M32,5 L57,5 L57,35 L32,35 Z" fill="#aa0000" '
        'inkstitch:row_spacing_mm="1.0"/></svg>')
    proj = str(tmp_path / "p.json")
    assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    r = _cli("preview", "density", "--project", proj, "--out", str(tmp_path / "h.png"))
    assert r.exit_code == 0, r.output
    p = json.loads(r.stdout)
    assert (tmp_path / "h.png").exists()
    lows = p["low"]
    assert lows and lows[0]["area_mm2"] > 400
    x0, y0, x1, y1 = lows[0]["bbox_mm"]
    assert x0 >= 31 and x1 <= 58            # the sparse square only
    assert all(lo["bbox_mm"][2] <= 31 or lo["bbox_mm"][0] >= 31 for lo in lows)
    assert not any(lo["bbox_mm"][2] <= 28 for lo in lows)     # nothing in the good one


@needs_binary
def test_reference_design_has_no_low_cells(tmp_path):
    svg = tmp_path / "cap_logo.svg"
    shutil.copy(REF / "cap_logo.svg", svg)
    proj = str(tmp_path / "p.json")
    assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    p = json.loads(_cli("preview", "density", "--project", proj,
                        "--out", str(tmp_path / "h.png")).stdout)
    assert p["coverage"]["judged_cells"] > 1000
    assert p["coverage"]["low_cells"] == 0 and p["high"] == []
