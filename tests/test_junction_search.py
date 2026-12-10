"""P1-26: a letter that fails its column plan is re-planned with its junctions cut other ways
(trace/glyph_columns.py _search_junctions, planner/autostrokes.py letter_strokes `choices`).

Pinned here:
* a letter that passes as planned is never re-planned: its columns are identical with and without
  the search (so its sewing can't change);
* letters the old rule stacked now plan cleanly: DejaVu Sans Bold "F" (6 mm), "Q" and "E" (20 mm);
* the stacked detector is unchanged: without the search those letters still fail it;
* the quality gate rejects a re-cut that passes the checks but lies on itself (Liberation Sans Bold
  "a" at 20 mm: its bowl closed back across the stem, 90 top-layer crossings where it had 0);
* differential, engine-backed: the re-cut 20 mm "Q" sews a different plan with 0 top-layer
  crossings where the old satin plan had 44 (docs/evidence/P1-26/README.md).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root

FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
LIB = "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"

try:
    import fontTools  # noqa: F401
    import scipy  # noqa: F401
    import shapely  # noqa: F401
    import svgelements  # noqa: F401
    HAVE = Path(FONT).exists()
except ImportError:
    HAVE = False
needs_planner = pytest.mark.skipif(not HAVE, reason="planner deps or DejaVu Sans Bold missing")


def _plan(ch, h, font=FONT, search=True):
    from cli_anything_inkstitch.trace.glyph_columns import plan_text
    (lt,) = plan_text(font, ch, h, search_junctions=search)
    return lt


def _cols(lt):
    return [(c.left, c.right) for c in lt.columns]


@needs_planner
class TestSearch:
    @pytest.mark.parametrize("ch", ["H", "o", "N", "k", "6", "S"])
    def test_a_passing_letter_is_not_re_planned(self, ch):
        a, b = _plan(ch, 6.0, search=False), _plan(ch, 6.0)
        assert a.ok and b.ok
        assert _cols(a) == _cols(b)
        assert "junction_choices" not in b.check

    @pytest.mark.parametrize("ch,h,n", [("F", 6.0, 3), ("Q", 20.0, 2), ("E", 20.0, 4)])
    def test_stacked_letters_are_re_cut(self, ch, h, n):
        from cli_anything_inkstitch.trace.glyph_columns import STACKED_SHARE_MAX, _search_gate
        old, new = _plan(ch, h, search=False), _plan(ch, h)
        assert old.ok is False                       # the detector still fails the old cut
        assert new.ok, (new.error, new.check)
        assert "junction_choices" in new.check
        assert len(new.columns) == n
        assert new.check.get("stacked_share", 0.0) <= STACKED_SHARE_MAX
        assert _search_gate(new.check["search_quality"])

    @pytest.mark.skipif(not Path(LIB).exists(), reason="Liberation Sans Bold missing")
    def test_gate_rejects_a_column_lying_on_itself(self):
        lt = _plan("a", 20.0, font=LIB)
        assert lt.ok is False and "junction_choices" not in lt.check

    def test_quality_measures_on_a_control(self):
        """Known answers: two separate bars, no overlap, square rungs."""
        from cli_anything_inkstitch.trace.glyph_columns import PlannedColumn, PlannedLetter, plan_quality
        bar = PlannedColumn([(0, 0), (0, 10)], [(2, 0), (2, 10)])
        other = PlannedColumn([(4, 0), (4, 10)], [(6, 0), (6, 10)])
        outline = [[(0, 0), (2, 0), (2, 10), (0, 10)], [(4, 0), (6, 0), (6, 10), (4, 10)]]
        q = plan_quality(PlannedLetter("x", [bar, other], outline, True))
        assert q == {"bare_pct": 0.0, "overlap_squares": 0.0, "tilt_deg": 0.0, "width_ratio": 1.0,
                     "self_crossed": 0, "self_overlap_squares": 0.0}
        # half of `other` laid on `bar`: 1 mm x 10 mm over 2 x 2 mm squares = 2.5
        on = PlannedColumn([(1, 0), (1, 10)], [(3, 0), (3, 10)])
        q = plan_quality(PlannedLetter("x", [bar, on], [outline[0]], True))
        assert q["overlap_squares"] == pytest.approx(2.5)


def _top_layer_crossings(tmp_path, tag, search):
    """Every satin of a 20 mm DejaVu "Q", sewn by the engine with underlay and lock stitches off
    (docs/evidence/P1-26/strip_measure.py), counted as in docs/evidence/P1-10/top_layer_crossings.py."""
    import tempfile

    from lxml import etree
    from shapely.geometry import LineString
    from shapely.strtree import STRtree

    from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks
    from cli_anything_inkstitch.trace import glyph_columns as gc

    d = tmp_path / tag
    d.mkdir()
    k = 96 / 25.4
    svg = d / "t.svg"
    svg.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="40mm" height="40mm" '
                   f'viewBox="0 0 {40 * k:.4f} {40 * k:.4f}"></svg>')
    proj = str(d / "t.json")
    run = CliRunner().invoke
    assert run(root, ["document", "open", "--project", proj, "--svg", str(svg)]).exit_code == 0
    real = gc._search_junctions
    if not search:
        gc._search_junctions = lambda *a, **kw: None
    try:
        r = run(root, ["--json", "tools", "text-to-satin", "--project", proj, "--font", FONT, "--text", "Q",
                       "--height-mm", "20", "--fallback", "satin", "--no-route"], catch_exceptions=False)
    finally:
        gc._search_junctions = real
    assert r.exit_code == 0, r.output
    NS = "{http://inkstitch.org/namespace}"
    tree = etree.parse(json.loads(Path(proj).read_text())["svg_path"])
    ids = []
    for e in tree.getroot().iter():
        if (e.get(NS + "satin_column") or "").lower() == "true":
            for a in ("contour_underlay", "center_walk_underlay", "zigzag_underlay"):
                e.set(NS + a, "False")
            e.set(NS + "ties", "3")      # lib/elements/element.py ties: 3 = neither
            ids.append(e.get("id"))
    m = d / "m.svg"
    tree.write(str(m))
    mproj = str(d / "m.json")
    assert run(root, ["document", "open", "--project", mproj, "--svg", str(m)]).exit_code == 0
    total, plans = 0, []
    for cid in ids:
        with tempfile.NamedTemporaryFile(suffix=".svg") as f:
            r = run(root, ["--json", "preview", "generate", "--project", mproj, "--out", f.name, "--id", cid],
                    catch_exceptions=False)
            assert r.exit_code == 0, r.output
            plan = extract_stitch_blocks(Path(f.name).read_bytes())
        for b in plan["blocks"]:
            for path in b["paths"]:
                plans.append(path)
                segs = [LineString([path[i], path[i + 1]]) for i in range(len(path) - 1) if path[i] != path[i + 1]]
                tree_ = STRtree(segs)
                total += sum(1 for i, s in enumerate(segs) for j in tree_.query(s)
                             if int(j) > i + 1 and s.crosses(segs[int(j)]))
    return total, plans


@needs_planner
@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngineSewsTheReCut:
    def test_re_cut_Q_sews_without_crossing_itself(self, tmp_path):
        old, old_plan = _top_layer_crossings(tmp_path, "old", search=False)
        new, new_plan = _top_layer_crossings(tmp_path, "new", search=True)
        assert old_plan != new_plan
        assert old > 0          # measured 44: the tail column laid along the ring
        assert new == 0


@needs_planner
class TestJoinSeams:
    """P1-26b: in a re-cut letter, a stroke split into two columns with no drawn corner between them
    (a hard seam) is joined into one column with rails on the outline."""

    def test_B_bowls_are_one_column_each(self):
        from cli_anything_inkstitch.trace.glyph_columns import plan_text, seam_report
        (split,) = plan_text(FONT, "B", 6.0, join_seams=False)
        (joined,) = plan_text(FONT, "B", 6.0)
        assert split.ok and joined.ok
        assert seam_report(split)["hard_seams"] == 2 and len(split.columns) == 5
        assert seam_report(joined)["hard_seams"] == 0 and len(joined.columns) == 3
        assert joined.check["joined_strokes"]

    @pytest.mark.parametrize("ch", ["H", "o", "N", "k", "6", "S", "3", "m"])
    def test_a_letter_that_passes_as_planned_is_not_joined(self, ch):
        a, b = _plan(ch, 6.0, search=False), _plan(ch, 6.0)
        assert _cols(a) == _cols(b) and "joined_strokes" not in b.check
