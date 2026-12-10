"""P2-3: `validate lint` — physical-constraint checks.

Each check has a pair: a document that must trigger it and one that must not
(the control). Reference designs: cap_logo, round_patch and tight_curves lint
clean; wide_shape's plain 14 mm satin is the one real error.
"""

from __future__ import annotations

import json
import pathlib
import shutil

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch import lint as L

REF = pathlib.Path(__file__).parent / "fixtures" / "reference"
needs_binary = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
NS = ('xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
      'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"')
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _lint(tmp_path, body, w=60, h=40, name="d"):
    svg = tmp_path / f"{name}.svg"
    svg.write_text(f'<svg {NS} width="{w}mm" height="{h}mm" viewBox="0 0 {w} {h}">{V4}{body}</svg>')
    proj = str(tmp_path / f"{name}.json")
    assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    r = _cli("validate", "lint", "--project", proj)
    assert r.exit_code == 0, r.output
    p = json.loads(r.stdout)
    return p, {f["check"] for f in p["errors"] + p["warnings"]}


# ---- pure parts (no engine) ----

def test_short_runs_need_four_in_a_row():
    def path(step, n):
        return [(i * step, 0.0) for i in range(n)]
    assert [f["check"] for f in L._plan_findings([path(0.2, 6)], 1.0)] == ["stitch_short"]
    assert L._plan_findings([path(0.2, 4)], 1.0) == []          # 3 short: a lock stitch
    assert L._plan_findings([path(1.0, 20)], 1.0) == []


def test_half_stitch_lock_is_not_a_short_run():
    # lock_stitch.py half_stitch "0 0.5 1 0.5 0" on a 0.56 mm reference
    # stitch (P4-1 found it on small_lettering at 0.45 mm spacing)
    lead = [(0.0, 0.0), (1.0, 0.0), (1.56, 0.0)]
    lock = [(1.84, 0.0), (2.12, 0.0), (1.84, 0.0), (1.56, 0.0)]
    tail = [(3.0, 0.0), (4.0, 0.0)]
    assert L._plan_findings([lead + lock + tail], 1.0) == []
    assert L._plan_findings([lead + lock], 1.0) == []           # at the very end of a path
    # four short steps that do not come back are still flagged
    walk = [(1.56 + 0.28 * k, 0.0) for k in range(1, 5)]
    assert [f["check"] for f in L._plan_findings([lead + walk + tail], 1.0)] == ["stitch_short"]


def test_short_stitch_beside_a_lock_is_not_a_short_run():
    # P5-4: one 0.23 mm final stitch, then the end lock -- 5 short steps,
    # 4 of them the lock (lock_stitch.py half_stitch)
    lead = [(0.0, 0.0), (1.0, 0.0), (1.33, 0.0)]
    last = [(1.56, 0.0)]
    lock = [(1.84, 0.0), (2.12, 0.0), (1.84, 0.0), (1.56, 0.0)]
    assert L._plan_findings([lead + last + lock], 1.0) == []
    # a lock at the START of a run, then one short stitch
    assert L._plan_findings([lead[:2] + [(1.56, 0.0)] + lock + [(1.8, 0.0), (3.0, 0.0)]],
                            1.0) == []
    # but four real short steps before the lock are still a hammering
    walk = [(1.0 + 0.14 * k, 0.0) for k in range(1, 5)]
    lock2 = [(w[0] + 0.28 * d, 0.0) for w in [walk[-1]] for d in (1, 2, 1, 0)]
    assert [f["check"] for f in L._plan_findings([lead[:2] + walk + lock2], 1.0)] \
        == ["stitch_short"]


def test_long_stitch_severity():
    warn = L._plan_findings([[(0, 0), (9, 0)]], 1.0)
    err = L._plan_findings([[(0, 0), (13, 0)]], 1.0)
    assert warn[0]["severity"] == "warning" and err[0]["severity"] == "error"
    assert L._plan_findings([[(0, 0), (7.9, 0)]], 1.0) == []


def test_hoop_fit_allows_rotation():
    hoop = {"width_mm": 100, "height_mm": 60, "name": "100x60"}
    assert L._hoop_findings([(0, 0), (55, 95)], 1.0, hoop) == []          # fits turned
    assert L._hoop_findings([(0, 0), (101, 10)], 1.0, hoop)[0]["check"] == "hoop"


def test_text_height_uses_capitals():
    def doc(h):
        return etree.fromstring(
            f'<svg {NS}><g id="text0" inkscape:label="AB"><g id="text0_l0" inkscape:label="A">'
            f'<path d="M0,0 L1,{h} L2,0 Z"/></g></g></svg>'.encode())
    assert L._text_findings(doc(3.0), 1.0)[0]["check"] == "text_small"
    assert L._text_findings(doc(5.0), 1.0) == []


# ---- through the engine ----

@needs_binary
def test_manual_stitch_with_dense_nodes_hammers(tmp_path):
    dense = " ".join(f"L{10 + i * 0.2:.1f},20" for i in range(1, 12))
    _p, checks = _lint(tmp_path, f'<path id="m" d="M10,20 {dense}" fill="none" stroke="#000" '
                                 f'stroke-width="0.3" inkstitch:stroke_method="manual_stitch"/>')
    assert "stitch_short" in checks
    sparse = " ".join(f"L{10 + i * 1.0:.1f},20" for i in range(1, 12))
    _p, checks = _lint(tmp_path, f'<path id="m" d="M10,20 {sparse}" fill="none" stroke="#000" '
                                 f'stroke-width="0.3" inkstitch:stroke_method="manual_stitch"/>', name="c")
    assert "stitch_short" not in checks


@needs_binary
def test_tiny_stroke(tmp_path):
    _p, checks = _lint(tmp_path, '<path id="t" d="M10,10 L10.5,10" fill="none" stroke="#000" '
                                 'stroke-width="0.3"/><path id="ok" d="M10,20 L30,20" fill="none" '
                                 'stroke="#000" stroke-width="0.3"/>')
    assert "tiny_object" in checks
    p, _ = _lint(tmp_path, '<path id="ok" d="M10,20 L30,20" fill="none" stroke="#000" '
                           'stroke-width="0.3"/>', name="c")
    assert p["warnings"] == [] and p["errors"] == []


@needs_binary
def test_design_bigger_than_the_hoop(tmp_path):
    p, checks = _lint(tmp_path, '<path id="f" d="M2,2 L118,2 L118,30 L2,30 Z" fill="#f00"/>', w=120)
    assert "hoop" in checks and not p["ok"]
    p, checks = _lint(tmp_path, '<path id="f" d="M2,2 L58,2 L58,30 L2,30 Z" fill="#f00"/>', name="c")
    assert "hoop" not in checks


@needs_binary
def test_wide_satin_is_long_unless_split(tmp_path):
    satin = ('<path id="s" d="M10,10 L50,10 M10,24 L50,24" fill="none" stroke="#000" '
             'stroke-width="0.3" inkstitch:satin_column="True" {a}/>')
    p, checks = _lint(tmp_path, satin.format(a=""))
    assert {"width_max", "stitch_long"} <= checks and not p["ok"]
    p, checks = _lint(tmp_path, satin.format(a='inkstitch:max_stitch_length_mm="7"'), name="c")
    assert not ({"width_max", "width_wide", "stitch_long"} & checks) and p["ok"]


@needs_binary
@pytest.mark.parametrize("name", ["cap_logo", "round_patch", "tight_curves"])
def test_reference_designs_lint_clean(tmp_path, name):
    svg = tmp_path / f"{name}.svg"
    shutil.copy(REF / f"{name}.svg", svg)
    proj = str(tmp_path / "p.json")
    assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    p = json.loads(_cli("validate", "lint", "--project", proj).stdout)
    assert p["ok"] and p["warnings"] == []
