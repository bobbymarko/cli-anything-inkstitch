"""shapes-to-satin --wide-as-fill: a shape too wide and uneven for satin stays a fill.

Why (P5-4 review): an imported cap logo's sun, a disc, was planned as one 17 mm satin column.
The rule is the one `element describe` already gives as width_advice
(embroidery/wide_shapes.py advise): over 7 mm and widest >= 2x narrowest -> fill.
"""

from __future__ import annotations

import json
import math
from types import SimpleNamespace

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.commands.tools import _wide_fill_reason
from cli_anything_inkstitch.trace.glyph_columns import PlannedColumn

try:
    import scipy.spatial  # noqa: F401

    import cli_anything_inkstitch.planner.art_columns  # noqa: F401
    HAVE_PLANNER = True
except ImportError:
    HAVE_PLANNER = False


def _col(widths):
    ys = [float(i) for i in range(len(widths))]
    return PlannedColumn(left=[(0.0, y) for y in ys], right=[(w, y) for w, y in zip(widths, ys)])


def _shape(*cols):
    return SimpleNamespace(columns=list(cols))


class TestRule:
    def test_uneven_wide_column_is_a_fill(self):
        assert "width runs" in _wide_fill_reason(_shape(_col([3, 6, 10, 14, 17, 14, 10, 6, 3])), {})

    def test_even_wide_column_stays_satin(self):
        # over 7 mm but even: split satin is the advice, not fill
        assert _wide_fill_reason(_shape(_col([9.0] * 8)), {}) is None

    def test_narrow_column_stays_satin_however_uneven(self):
        assert _wide_fill_reason(_shape(_col([0.5, 2, 4, 6, 4, 2, 0.5])), {}) is None

    def test_one_bad_column_makes_the_shape_a_fill(self):
        assert _wide_fill_reason(_shape(_col([2.0] * 6), _col([4, 8, 16, 8, 4, 4])), {})

    def test_override_satin_wins(self):
        assert _wide_fill_reason(_shape(_col([3, 6, 10, 14, 17, 14, 10, 6, 3])),
                                 {"stitch": "satin"}) is None


@pytest.mark.skipif(not HAVE_PLANNER, reason="satin planner extra not installed")
class TestCommand:
    @staticmethod
    def _run(tmp_path, *flags):
        from cli_anything_inkstitch.cli import root
        k = 96 / 25.4
        r = 9 * k                                   # an 18 mm disc and a 40 x 2 mm bar
        pts = " L ".join(f"{30 * k + r * math.cos(a * math.pi / 32):.3f},"
                         f"{15 * k + r * math.sin(a * math.pi / 32):.3f}" for a in range(64))
        bar = f"M {5 * k},{30 * k} L {45 * k},{30 * k} L {45 * k},{32 * k} L {5 * k},{32 * k} Z"
        svg = tmp_path / "d.svg"
        svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="60mm" height="40mm" '
                       f'viewBox="0 0 {60 * k:.4f} {40 * k:.4f}">'
                       f'<path id="disc" d="M {pts} Z" style="fill:#f08a24"/>'
                       f'<path id="bar" d="{bar}" style="fill:#1f3a68"/></svg>', encoding="utf-8")
        proj = tmp_path / "d.json"
        assert CliRunner().invoke(root, ["document", "open", "--project", str(proj),
                                         "--svg", str(svg)]).exit_code == 0
        res = CliRunner().invoke(root, ["--json", "tools", "shapes-to-satin", "--project",
                                        str(proj), *flags])
        assert res.exit_code == 0, res.output
        return {s["shape"]: s for s in json.loads(res.output)["shapes"]}

    def test_disc_stays_fill_bar_becomes_satin(self, tmp_path):
        shapes = self._run(tmp_path)
        assert shapes["disc"]["stitch"] == "fill" and "width runs" in shapes["disc"]["wide_as_fill"]
        assert shapes["bar"]["stitch"] == "satin" and "wide_as_fill" not in shapes["bar"]

    def test_off_switch_keeps_the_planner_satin(self, tmp_path):
        shapes = self._run(tmp_path, "--no-wide-as-fill")
        assert shapes["disc"]["stitch"] == "satin"      # control: the planner did plan a satin
