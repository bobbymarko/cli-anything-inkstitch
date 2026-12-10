"""P1-10: a letter whose satin columns are stacked on top of each other fails its plan.

DejaVu Sans Bold "B" at 6 mm (the small_lettering reference design) planned
two of its bowl columns over each other. The planner's own check passed it
(it counts only consecutive crossed rungs, and allowed 48 mm2 of overlap),
and the engine sewed both layers crossing at an angle: the twisted "B".
trace/glyph_columns.py flag_stacked now fails such a plan, so text-to-satin
sews that letter with the --fallback (fill by default) and says so.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.trace.glyph_columns import (
    STACKED_SHARE_MAX, PlannedColumn, PlannedLetter, flag_stacked, stacked_columns)

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
try:
    import cli_anything_inkstitch.planner.art_columns  # noqa: F401
    HAVE_PLANNER = True
except ImportError:
    HAVE_PLANNER = False
needs_planner = pytest.mark.skipif(not (HAVE_PLANNER and Path(FONT).exists()),
                                   reason="needs the lettering extra and DejaVu Sans Bold")


def _col(x0, y0, x1, y1, vertical=True):
    """A rectangular column, rungs across its narrow side."""
    if vertical:
        return PlannedColumn([(x0, y0), (x0, y1)], [(x1, y0), (x1, y1)])
    return PlannedColumn([(x0, y0), (x1, y0)], [(x0, y1), (x1, y1)])


def _letter(*cols):
    return PlannedLetter("X", list(cols), [], True, {})


class TestStackedColumns:
    def test_a_column_laid_over_another_is_stacked(self):
        stem = _col(0, 0, 2, 10)
        over = _col(0, 2, 2, 5)                # wholly on the stem: 6 mm2
        w = stacked_columns(_letter(stem, over))
        assert w["column"] == 1 and w["under"] == 0
        assert w["share"] == 1.0 and w["overlap_mm2"] == 6.0

    def test_a_bar_through_a_stem_is_a_crossing_not_a_stack(self):
        stem = _col(4, 0, 6, 10)
        bar = _col(0, 4, 10, 6, vertical=False)  # comes out on both sides
        assert stacked_columns(_letter(stem, bar)) is None

    def test_a_small_tuck_is_ignored(self):
        stem = _col(0, 0, 2, 10)
        arm = _col(1.8, 4, 8, 6, vertical=False)  # 0.4 mm2 under the stem
        assert stacked_columns(_letter(stem, arm)) is None

    def test_a_junction_overlap_below_the_share_passes(self):
        stem = _col(0, 0, 2, 10)
        arm = _col(1, 4, 8, 6, vertical=False)   # 2 mm2 of 14: share 0.14
        w = stacked_columns(_letter(stem, arm))
        assert w["share"] < STACKED_SHARE_MAX
        assert flag_stacked(_letter(stem, arm)).ok

    def test_flag_fails_the_plan_and_says_why(self):
        lt = flag_stacked(_letter(_col(0, 0, 2, 10), _col(0, 2, 2, 5)))
        assert lt.ok is False
        assert lt.check["stacked_share"] == 1.0
        assert "column 1" in lt.error and "column 0" in lt.error

    def test_flag_keeps_an_earlier_failure_reason(self):
        lt = _letter(_col(0, 0, 2, 10), _col(0, 2, 2, 5))
        lt.ok, lt.error = False, "earlier"
        assert flag_stacked(lt).error == "earlier"


@needs_planner
class TestOnTheFont:
    def test_6mm_B_fails(self):
        # as the planner's own junction rule cuts it; the junction search (P1-26) re-cuts it,
        # see tests/test_junction_search.py
        from cli_anything_inkstitch.trace.glyph_columns import plan_text
        (b,) = plan_text(FONT, "B", 6.0, search_junctions=False)
        assert b.ok is False
        assert b.check["stacked_share"] > STACKED_SHARE_MAX

    @pytest.mark.parametrize("ch", ["H", "I", "l", "o", "E", "N", "k", "n"])
    def test_letters_that_plan_cleanly_still_pass(self, ch):
        from cli_anything_inkstitch.trace.glyph_columns import plan_text
        (lt,) = plan_text(FONT, ch, 6.0)
        assert lt.ok, (ch, lt.error, lt.check)

    def test_20mm_E_is_flagged_as_stacked(self):
        """The stem column fans across the middle arm, under the arm's own
        column (sewn: the stem's stitches run across the arm's)."""
        from cli_anything_inkstitch.trace.glyph_columns import plan_text
        (e,) = plan_text(FONT, "E", 20.0, search_junctions=False)
        assert e.ok is False and e.check["stacked_share"] > STACKED_SHARE_MAX


def _project(tmp_path):
    k = 96 / 25.4
    svg = tmp_path / "t.svg"
    svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="60mm" height="20mm" '
                   f'viewBox="0 0 {60 * k:.4f} {20 * k:.4f}"></svg>')
    proj = tmp_path / "t.json"
    r = CliRunner().invoke(root, ["document", "open", "--project", str(proj), "--svg", str(svg)])
    assert r.exit_code == 0, r.output
    return str(proj)


def _tts(proj, *extra, json_mode=True):
    args = (["--json"] if json_mode else []) + [
        # "G": still stacked after the junction search (P1-26 re-cuts the "B" these tests used)
        "tools", "text-to-satin", "--project", proj, "--font", FONT, "--text", "Gr",
        "--height-mm", "6", "--no-route", *extra]
    return CliRunner().invoke(root, args, catch_exceptions=False)


@needs_planner
class TestTextToSatin:
    def test_payload_names_the_letter_and_sews_it_as_fill(self, tmp_path):
        r = _tts(_project(tmp_path))
        assert r.exit_code == 0, r.output
        p = json.loads(r.stdout)
        assert p["failed_plans"] == ["G"]
        (b,) = [x for x in p["letters"] if x["letter"] == "G"]
        assert b["stitch"] == "fill" and "on top of column" in b["error"]
        assert b["stacked_share"] > STACKED_SHARE_MAX
        (rr,) = [x for x in p["letters"] if x["letter"] == "r"]
        assert rr["stitch"] == "satin"
        assert "warning:" not in r.stderr          # --json: the payload carries it

    def test_human_mode_warns_and_points_at_shipped_fonts(self, tmp_path):
        r = _tts(_project(tmp_path), json_mode=False)
        assert r.exit_code == 0
        assert "'G' sewn as fill" in r.stderr and "font compose" in r.stderr

    def test_fallback_satin_keeps_the_columns(self, tmp_path):
        p = json.loads(_tts(_project(tmp_path), "--fallback", "satin").stdout)
        (b,) = [x for x in p["letters"] if x["letter"] == "G"]
        assert b["stitch"] == "satin" and b["plan_ok"] is False


@needs_planner
@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngineSewsTheFallback:
    def test_fill_and_satin_fallbacks_sew_different_plans(self, tmp_path):
        """Differential: the flagged G goes to the engine as a fill, not as
        the stacked satin columns (--fallback satin is the old behaviour)."""
        import io

        import pyembroidery

        def sew(fallback):
            d = tmp_path / fallback
            d.mkdir()
            proj = _project(d)
            assert _tts(proj, "--fallback", fallback).exit_code == 0
            out = d / "x.dst"
            r = CliRunner().invoke(root, ["--json", "export", "file", "--project", proj,
                                          "--format", "dst", "--out", str(out),
                                          "--no-engine-check"], catch_exceptions=False)
            assert r.exit_code == 0, r.output
            pat = pyembroidery.read_dst(io.BytesIO(out.read_bytes()))
            return [(s[0], s[1]) for s in pat.stitches if s[2] == pyembroidery.STITCH]

        fill, satin = sew("fill"), sew("satin")
        assert fill and satin and fill != satin
