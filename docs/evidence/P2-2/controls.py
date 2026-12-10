"""P2-2 known answers for coverage: shapes whose row spacing says what
coverage to expect (0.37 mm thread / spacing, capped at 1).

Usage: python docs/evidence/P2-2/controls.py > docs/evidence/P2-2/controls.json
"""
import json
import sys
import tempfile
from pathlib import Path

from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks, stitch_plan_svg
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery.coverage import (
    LOW_COVERAGE, THREAD_WIDTH_MM, art_area, coverage_grid, judged_summary, low_regions)

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
SQUARE = '<path id="e" d="M5,5 L35,5 L35,35 L5,35 Z" fill="#ff0000" inkstitch:fill_underlay="False" {a}/>'
SATIN = ('<path id="e" d="M5,15 L35,15 M5,23 L35,23" fill="none" stroke="#000000" stroke-width="0.3" '
         'inkstitch:satin_column="True" {a}/>')


def measure(shape, attrs, cell_mm=1.0):
    with tempfile.TemporaryDirectory() as d:
        svg = Path(d) / "d.svg"
        a = " ".join(f'inkstitch:{k}="{v}"' for k, v in attrs.items())
        svg.write_text(f'<svg {NS} width="40mm" height="40mm" viewBox="0 0 40 40">{V4}'
                       f'{shape.format(a=a)}</svg>')
        proj = str(Path(d) / "p.json")
        r = CliRunner().invoke(root, ["--json", "document", "open", "--project", proj, "--svg", str(svg)])
        assert r.exit_code == 0, r.output
        blocks = extract_stitch_blocks(stitch_plan_svg(proj))["blocks"]
        paths = [p["points"] if isinstance(p, dict) else p for b in blocks for p in b["paths"]]
        area = art_area(etree.parse(str(svg)).getroot())
        grid = coverage_grid(paths, area, 1.0, cell_mm)
        return {**judged_summary(grid), "low_regions": len(low_regions(grid))}


if __name__ == "__main__":
    out = {"thread_width_mm": round(THREAD_WIDTH_MM, 3), "low_coverage": round(LOW_COVERAGE, 3), "cases": []}
    for spacing in (0.25, 0.4, 0.5, 0.6, 0.8, 1.0, 1.5):
        exp = min(1.0, THREAD_WIDTH_MM / spacing)
        out["cases"].append({"shape": "fill", "row_spacing_mm": spacing, "expected": round(exp, 2),
                             **measure(SQUARE, {"row_spacing_mm": spacing})})
    for spacing in (0.4, 0.6, 1.0, 1.5):
        out["cases"].append({"shape": "satin 8 mm, no underlay", "zigzag_spacing_mm": spacing,
                             **measure(SATIN, {"zigzag_spacing_mm": spacing})})
    json.dump(out, sys.stdout, indent=1)
