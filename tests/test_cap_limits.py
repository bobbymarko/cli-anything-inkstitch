"""P3-2: cap size and bill-seam checks in `validate lint` (cap.py)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch import cap
from cli_anything_inkstitch.artifact.gate import _finding
from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root

REF = Path(__file__).parent / "fixtures" / "reference"


def _checks(w, h, ctx):
    return {f["check"] for f in cap.findings(w, h, ctx, _finding)}


def test_no_cap_context_no_cap_checks():
    assert cap.limits({"material": "denim"}) is None
    assert _checks(500, 500, {}) == set()


def test_height_limit_by_style():
    assert _checks(80, 53, {"cap_style": "structured"}) == set()
    assert _checks(80, 54, {"cap_style": "structured"}) == {"cap_height"}
    # low-profile unstructured front takes less
    assert _checks(80, 52, {"cap_style": "unstructured"}) == {"cap_height"}


def test_width_limit_by_frame():
    ctx = {"cap_style": "structured", "cap_frame": "standard"}
    assert _checks(114, 40, ctx) == set()
    assert _checks(116, 40, ctx) == {"cap_width"}
    assert _checks(116, 40, {**ctx, "cap_frame": "wide-angle"}) == set()
    assert _checks(300, 40, {**ctx, "cap_frame": "flat"}) == set()   # the hoop check's job


def test_bill_gap():
    ctx = {"cap_style": "structured"}
    assert _checks(50, 40, {**ctx, "cap_bill_gap_mm": "12"}) == set()
    assert _checks(50, 40, {**ctx, "cap_bill_gap_mm": "6"}) == {"cap_bill_gap"}
    assert _checks(50, 40, ctx) == set()                              # gap unknown
    assert _checks(50, 40, {"cap_style": "beanie", "cap_bill_gap_mm": "2"}) == set()


def test_limits_are_tunable_through_context():
    ctx = {"cap_style": "structured", "cap_max_height_mm": "60"}
    assert _checks(80, 58, ctx) == set()
    ctx = {"cap_style": "structured", "cap_bill_gap_mm": "8", "cap_min_bill_gap_mm": "6"}
    assert _checks(50, 40, ctx) == set()


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_lint_measures_the_plan(tmp_path):
    """cap_logo's plan is 50 x 50 mm (P1-5): fits a structured front, but
    not a 45 mm limit, and its extent is reported against the limits."""
    svg = tmp_path / "cap_logo.svg"
    shutil.copy(REF / "cap_logo.svg", svg)
    proj = str(tmp_path / "p.json")
    run = CliRunner()
    assert run.invoke(root, ["--json", "document", "open", "--project", proj,
                             "--svg", str(svg)]).exit_code == 0

    def lint(*ctx):
        assert run.invoke(root, ["--json", "document", "set-context", "--project", proj,
                                 *ctx]).exit_code == 0
        r = run.invoke(root, ["--json", "validate", "lint", "--project", proj])
        return json.loads(r.stdout)

    p = lint("--cap-style", "structured", "--cap-frame", "standard")
    assert p["cap"]["max_height_mm"] == 53.3
    SIZE = ("cap_height", "cap_width", "cap_bill_gap")
    assert not [f for f in p["warnings"] if f["check"] in SIZE]
    p = lint("--set", "cap_max_height_mm=45", "--set", "cap_bill_gap_mm=5")
    got = {f["check"]: f for f in p["warnings"] if f["check"] in SIZE}
    assert set(got) == {"cap_height", "cap_bill_gap"}
    assert got["cap_height"]["height_mm"] == pytest.approx(50, abs=1.0)
