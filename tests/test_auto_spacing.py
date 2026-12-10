"""P4-1: `params auto-spacing` sets satin zigzag spacing from column width."""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import spacing as sp

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
NO_UNDERLAY = ('inkstitch:center_walk_underlay="False" inkstitch:contour_underlay="False" '
               'inkstitch:zigzag_underlay="False"')


def _col(i, y, w, extra=""):
    # a straight 30 mm column, rails at y and y + w (mm user units)
    return (f'<path id="{i}" d="M5,{y} L35,{y} M5,{y + w} L35,{y + w}" fill="none" '
            f'stroke="#000" stroke-width="0.3" inkstitch:satin_column="True" '
            f'{NO_UNDERLAY} {extra}/>')


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _project(tmp_path, body, name="d"):
    svg = tmp_path / f"{name}.svg"
    svg.write_text(f'<svg {NS} width="40mm" height="60mm" viewBox="0 0 40 60">{V4}{body}</svg>')
    proj = str(tmp_path / f"{name}.json")
    assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    return proj, svg


def _spacing_attr(svg, i):
    e = next(x for x in etree.parse(str(svg)).getroot().iter() if x.get("id") == i)
    return e.get("{http://inkstitch.org/namespace}zigzag_spacing_mm")


class TestRule:
    def test_bands(self):
        assert sp.spacing_for(1.0) == 0.45          # narrow opens
        assert sp.spacing_for(4.0) == 0.4           # Wilcom's worked example: 4 mm at 0.4
        assert sp.spacing_for(10.0) == 0.36         # wide closes to 90 %

    def test_thread_weight_and_percent(self):
        assert sp.spacing_for(4.0, thread_weight=30) == 0.42
        assert sp.spacing_for(4.0, thread_weight=60) == 0.36
        assert sp.spacing_for(4.0, percent=110) == 0.44

    def test_clamped_to_satin_range(self):
        assert sp.spacing_for(10.0, thread_weight=100, percent=50) == sp.MIN_MM
        assert sp.spacing_for(1.0, thread_weight=30, percent=200) == sp.MAX_MM


class TestCommand:
    def test_dry_run_reports_and_writes_nothing(self, tmp_path):
        proj, svg = _project(tmp_path, _col("n", 5, 1) + _col("s", 15, 4) + _col("w", 30, 9))
        r = _cli("params", "auto-spacing", "--project", proj, "--dry-run")
        assert r.exit_code == 0, r.output
        d = json.loads(r.output)
        got = {e["id"]: (e["band"], e["new"], e["changed"]) for e in d["elements"]}
        assert got == {"n": ("narrow", "0.45", True), "s": ("standard", "0.4", False),
                       "w": ("wide", "0.36", True)}
        assert d["changed"] == 2
        assert all(_spacing_attr(svg, i) is None for i in "nsw")

    def test_writes_only_what_changes_and_undo_reverts_all(self, tmp_path):
        proj, svg = _project(tmp_path, _col("n", 5, 1) + _col("s", 15, 4) + _col("w", 30, 9))
        assert _cli("params", "auto-spacing", "--project", proj).exit_code == 0
        assert (_spacing_attr(svg, "n"), _spacing_attr(svg, "s"), _spacing_attr(svg, "w")) == \
            ("0.45", None, "0.36")              # standard stays unset: the engine default
        assert _cli("session", "undo", "--project", proj).exit_code == 0
        assert all(_spacing_attr(svg, i) is None for i in "nsw")

    def test_keeps_an_explicit_spacing_unless_overwrite(self, tmp_path):
        proj, svg = _project(tmp_path, _col("n", 5, 1, 'inkstitch:zigzag_spacing_mm="0.3"'))
        d = json.loads(_cli("params", "auto-spacing", "--project", proj).output)
        assert d["changed"] == 0 and "skipped" in d["elements"][0]
        assert _spacing_attr(svg, "n") == "0.3"
        assert _cli("params", "auto-spacing", "--project", proj, "--overwrite").exit_code == 0
        assert _spacing_attr(svg, "n") == "0.45"

    def test_split_satin_is_judged_by_its_split_length(self, tmp_path):
        proj, _ = _project(tmp_path, _col("x", 5, 12, 'inkstitch:max_stitch_length_mm="4"'))
        e = json.loads(_cli("params", "auto-spacing", "--project", proj,
                            "--dry-run").output)["elements"][0]
        assert (e["band"], e["new"], e["split_mm"]) == ("standard", "0.4", 4.0)

    def test_non_satin_ids_are_reported(self, tmp_path):
        proj, _ = _project(tmp_path, _col("n", 5, 1) + '<rect id="r" x="1" y="40" width="5" '
                           'height="5" fill="#f00"/>')
        d = json.loads(_cli("params", "auto-spacing", "--project", proj, "--ids", "n,r",
                            "--dry-run").output)
        assert d["skipped"] == [{"id": "r", "reason": "not a satin column"}]


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngineReadsIt:
    """The engine must sew the spacing we write (CLAUDE.md rule 3), measured
    against a known answer first (rule 4a)."""

    @staticmethod
    def _rail_spacing(proj, y):
        # mean distance between successive penetrations on the rail at y:
        # zigzag_spacing_mm is peak to peak, so one penetration per rail per
        # spacing (satin_column.py plot_points_on_rails). Lock stitches sit on
        # the rail too: count only x well inside the column ends.
        from cli_anything_inkstitch.artifact.design_model import stitch_sequence
        seq = stitch_sequence(proj)
        xs = sorted({round(p[0], 3) for b in seq["blocks"] for path in b["paths"]
                     for p in path if abs(p[1] - y) < 0.05 and 8 < p[0] < 32})
        return (xs[-1] - xs[0]) / (len(xs) - 1)

    def test_known_answer_control(self, tmp_path):
        # the measure itself, on spacings set by hand
        for s in (0.4, 0.6):
            proj, _ = _project(tmp_path, _col("c", 5, 4, f'inkstitch:zigzag_spacing_mm="{s}"'),
                               name=f"c{s}")
            assert self._rail_spacing(proj, 5) == pytest.approx(s, rel=0.03)

    def test_plan_follows_the_written_spacing(self, tmp_path):
        proj, _ = _project(tmp_path, _col("n", 5, 1) + _col("w", 30, 9))
        before = (self._rail_spacing(proj, 5), self._rail_spacing(proj, 30))
        assert before == (pytest.approx(0.4, rel=0.03), pytest.approx(0.4, rel=0.03))
        assert _cli("params", "auto-spacing", "--project", proj).exit_code == 0
        after = (self._rail_spacing(proj, 5), self._rail_spacing(proj, 30))
        assert after == (pytest.approx(0.45, rel=0.03), pytest.approx(0.36, rel=0.03))


# ---- P4-2: params auto-split ----

def _attrs(svg, i):
    e = next(x for x in etree.parse(str(svg)).getroot().iter() if x.get("id") == i)
    return {k.split("}")[1]: v for k, v in e.attrib.items() if "inkstitch" in k}


class TestAutoSplitCommand:
    def test_only_columns_wider_than_the_limit(self, tmp_path):
        proj, svg = _project(tmp_path, _col("n", 5, 4) + _col("w", 20, 12))
        d = json.loads(_cli("params", "auto-split", "--project", proj).output)
        assert [(e["id"], e["split"]) for e in d["elements"]] == [("n", False), ("w", True)]
        assert _attrs(svg, "w")["max_stitch_length_mm"] == "7"
        assert _attrs(svg, "w")["split_method"] == "staggered"
        assert "max_stitch_length_mm" not in _attrs(svg, "n")

    def test_methods_write_the_engine_settings(self, tmp_path):
        proj, svg = _project(tmp_path, _col("w", 20, 12))
        assert _cli("params", "auto-split", "--project", proj, "--method", "random",
                    "--jitter", "10", "--max-mm", "6").exit_code == 0
        a = _attrs(svg, "w")
        assert (a["max_stitch_length_mm"], a["split_method"], a["random_split_phase"],
                a["random_split_jitter_percent"]) == ("6", "default", "True", "10")
        assert _cli("params", "auto-split", "--project", proj, "--method", "random",
                    "--staggers", "3").exit_code != 0       # staggers belongs to staggered

    def test_zigzag_underlay_is_split_too(self, tmp_path):
        proj, svg = _project(tmp_path, _col("w", 20, 12).replace(
            'inkstitch:zigzag_underlay="False"', 'inkstitch:zigzag_underlay="True"'))
        assert _cli("params", "auto-split", "--project", proj).exit_code == 0
        assert _attrs(svg, "w")["zigzag_underlay_max_stitch_length_mm"] == "7"

    def test_existing_split_kept_unless_overwrite_and_undo(self, tmp_path):
        proj, svg = _project(tmp_path, _col("w", 20, 12, 'inkstitch:max_stitch_length_mm="5"'))
        d = json.loads(_cli("params", "auto-split", "--project", proj).output)
        assert d["split"] == 0 and _attrs(svg, "w")["max_stitch_length_mm"] == "5"
        assert _cli("params", "auto-split", "--project", proj, "--overwrite").exit_code == 0
        assert _attrs(svg, "w")["max_stitch_length_mm"] == "7"
        assert _cli("session", "undo", "--project", proj).exit_code == 0
        assert _attrs(svg, "w")["max_stitch_length_mm"] == "5"
        assert "split_method" not in _attrs(svg, "w")


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngineSplits:
    @staticmethod
    def _plan(proj):
        from cli_anything_inkstitch.artifact.design_model import stitch_sequence
        return [p for b in stitch_sequence(proj)["blocks"] for path in b["paths"] for p in path]

    @classmethod
    def _longest(cls, proj):
        import math
        pts = cls._plan(proj)
        return max(math.dist(a, b) for a, b in zip(pts, pts[1:]))

    @classmethod
    def _modal_share(cls, proj, y0, y1):
        # penetrations strictly inside the column are where the splits fall;
        # the share at the commonest position says whether they line up
        from collections import Counter
        c = Counter(round(p[1], 1) for p in cls._plan(proj) if y0 + 0.3 < p[1] < y1 - 0.3)
        return c.most_common(1)[0][1] / sum(c.values())

    def test_known_answer_control(self, tmp_path):
        proj, _ = _project(tmp_path, _col("w", 20, 12), name="plain")
        assert self._longest(proj) > 12              # rail to rail, slanted
        proj, _ = _project(tmp_path, _col("w", 20, 12, 'inkstitch:max_stitch_length_mm="6"'),
                           name="hand")
        assert self._longest(proj) <= 6.05

    def test_auto_split_caps_the_plan(self, tmp_path):
        proj, _ = _project(tmp_path, _col("w", 20, 12).replace(
            'inkstitch:zigzag_underlay="False"', 'inkstitch:zigzag_underlay="True"'))
        assert self._longest(proj) > 11
        assert _cli("params", "auto-split", "--project", proj).exit_code == 0
        assert self._longest(proj) <= 7.05

    def test_staggered_splits_do_not_line_up(self, tmp_path):
        simple, _ = _project(tmp_path, _col("w", 20, 12), name="simple")
        stag, _ = _project(tmp_path, _col("w", 20, 12), name="stag")
        assert _cli("params", "auto-split", "--project", simple, "--method", "simple").exit_code == 0
        assert _cli("params", "auto-split", "--project", stag).exit_code == 0
        # simple: every row splits at the same place (measured 151 of 157
        # inner points); staggered: six places in turn (at most 39 of 233)
        assert self._modal_share(simple, 20, 32) > 0.9
        assert self._modal_share(stag, 20, 32) < 0.25
