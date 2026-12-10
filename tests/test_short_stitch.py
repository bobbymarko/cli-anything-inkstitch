"""P4-5: `params auto-short-stitch` gives tight satin curves a second inset level."""

from __future__ import annotations

import json
import math

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import short_stitch as ss

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
INK = "{http://inkstitch.org/namespace}"

needs_engine = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")


def _arc(cx, cy, r):
    return " ".join(f"{cx + r * math.cos(math.radians(a)):.3f},{cy + r * math.sin(math.radians(a)):.3f}"
                    for a in range(0, 271, 3))


def _ring(i, cx, r_in, w=3.0, extra=""):
    # a 270 deg arc satin, inner radius r_in, width w (mm user units)
    return (f'<path id="{i}" d="M {_arc(cx, 20, r_in)} M {_arc(cx, 20, r_in + w)}" fill="none" '
            f'stroke="#000" inkstitch:satin_column="True" {extra}/>')


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _project(tmp_path, body):
    svg = tmp_path / "d.svg"
    svg.write_text(f'<svg {NS} width="60mm" height="40mm" viewBox="0 0 60 40">{V4}{body}</svg>')
    proj = str(tmp_path / "d.json")
    assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    return proj, svg


def _inset(svg, i):
    return etree.parse(str(svg)).getroot().find(f".//*[@id='{i}']").get(INK + "short_stitch_inset")


class TestGaps:
    def test_straight_zigzag_measures_its_spacing(self):
        # known answer: rails at y=0 and y=3, ends 0.2 mm apart along x,
        # alternating rails -> each rail's spacing is 0.4
        pts = [(0.2 * k, 3.0 * (k % 2)) for k in range(30)]
        gaps = ss.same_side_gaps(pts, 1.0)
        assert gaps and all(abs(g - 0.4) < 1e-9 for g in gaps)
        assert ss.crowded(gaps) == 0

    def test_lock_retrace_is_not_crowding(self):
        # a half-stitch lock runs out and back along one line: its ends land
        # back on the end two before (gap 0), which is not zigzag
        lock = [(0, 0), (0, 0.75), (0, 1.5), (0, 0.75), (0, 0)]
        assert ss.crowded(ss.same_side_gaps(lock, 0.5)) == 0

    def test_crowded_counts_close_ends(self):
        assert ss.crowded([0.4, 0.15, 0.19, 0.2, 0.3]) == 2


class TestBootstrapContract:
    def test_two_level_inset_is_settable(self, tmp_path):
        # the bootstrap schema must know the param, or `params set` refuses it
        # and text-to-satin drops every param of the element (P1-38's lesson)
        proj, svg = _project(tmp_path, _ring("r", 12, 1.0))
        r = _cli("params", "set", "--project", proj, "--id", "r", "--short-stitch-inset", "15 30")
        assert r.exit_code == 0, r.output
        assert _inset(svg, "r") == "15 30"


@needs_engine
class TestAgainstTheEngine:
    def test_control_straight_column(self, tmp_path):
        # known answer through the engine: a straight 3.5 mm column at the
        # default 0.4 mm spacing has every rail gap at 0.4
        body = ('<path id="c" d="M5,8 L35,8 M5,11.5 L35,11.5" fill="none" stroke="#000" '
                'inkstitch:satin_column="True"/>')
        _proj, svg = _project(tmp_path, body)
        m = ss.measure_element(discover(), str(svg), "c", 1.0, 1.4, None)
        assert m["crowded"] == 0
        assert abs(m["min_gap_mm"] - 0.4) < 0.02

    def test_tight_ring_gets_second_level_wide_ring_is_left(self, tmp_path):
        proj, svg = _project(tmp_path, _ring("tight", 12, 1.0) + _ring("wide", 40, 5.0))
        r = _cli("params", "auto-short-stitch", "--project", proj)
        assert r.exit_code == 0, r.output
        out = {e["id"]: e for e in json.loads(r.output)["elements"]}
        # measured: 16 of 46 inner gaps under 0.2 mm with the default "15"
        assert out["tight"]["before"]["crowded"] >= 10
        assert out["tight"]["new"] == ss.TWO_LEVEL_INSET
        assert out["tight"]["after"]["crowded"] == 0
        assert out["wide"]["before"]["crowded"] == 0 and not out["wide"]["changed"]
        assert _inset(svg, "tight") == "15 30" and _inset(svg, "wide") is None
        # again: nothing left to do
        r = _cli("params", "auto-short-stitch", "--project", proj)
        assert json.loads(r.output)["changed"] == 0

    def test_the_engine_sews_the_change(self, tmp_path):
        # differential: the full plan (underlay on) differs once the inset is
        # written, so the engine reads the value we write
        from cli_anything_inkstitch.artifact.design_model import stitch_sequence
        proj, _svg = _project(tmp_path, _ring("tight", 12, 1.0))
        before = stitch_sequence(proj)["blocks"]
        assert _cli("params", "auto-short-stitch", "--project", proj).exit_code == 0
        after = stitch_sequence(proj)["blocks"]
        assert [b["paths"] for b in before] != [b["paths"] for b in after]

    def test_dry_run_and_existing_value(self, tmp_path):
        proj, svg = _project(tmp_path, _ring("tight", 12, 1.0, extra='inkstitch:short_stitch_inset="10"'))
        r = _cli("params", "auto-short-stitch", "--project", proj)
        e = json.loads(r.output)["elements"][0]
        assert not e["changed"] and "overwrite" in e["skipped"]
        r = _cli("params", "auto-short-stitch", "--project", proj, "--overwrite", "--dry-run")
        e = json.loads(r.output)["elements"][0]
        assert e["changed"] and _inset(svg, "tight") == "10"
        r = _cli("params", "auto-short-stitch", "--project", proj, "--overwrite")
        assert _inset(svg, "tight") == ss.TWO_LEVEL_INSET
