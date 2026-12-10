"""P3-5: small cap text rules in `validate lint` (cap.text_findings)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch import cap
from cli_anything_inkstitch.artifact.gate import _finding
from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root as cli_root

REF = Path(__file__).parent / "fixtures" / "reference"
NS = ('xmlns="http://www.w3.org/2000/svg" '
      'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"')
CAP = {"cap_style": "structured"}


def _doc(height_mm, width_mm, params=None):
    """One lettering group "A" whose letter is one satin column (1 unit = 1 mm)."""
    x0, x1 = 10.0, 10.0 + width_mm
    d = f"M {x0},0 L {x0},{height_mm} M {x1},0 L {x1},{height_mm}"
    root = etree.fromstring(
        f'<svg {NS}><g id="text0" inkscape:label="A"><g id="text0_l0" inkscape:label="A">'
        f'<path id="c0" d="{d}"/></g></g></svg>'.encode())
    design = {"objects": [{"id": "c0", "kind": "satin", "params": params or {},
                           "rails": [f"M {x0},0 L {x0},{height_mm}",
                                     f"M {x1},0 L {x1},{height_mm}"]}]}
    return root, design


def _checks(root, design, ctx=CAP):
    return {f["check"]: f for f in cap.text_findings(root, design, 1.0, 1.0, ctx, _finding)}


def test_not_a_cap_no_cap_text_checks():
    root, design = _doc(3, 0.5)
    assert _checks(root, design, {}) == {}


def test_minimum_text_height():
    walk = {"center_walk_underlay": "True"}
    assert "cap_text_small" in _checks(*_doc(6.0, 1.5, walk))
    assert "cap_text_small" not in _checks(*_doc(6.5, 1.5, walk))
    root, design = _doc(6.0, 1.5, walk)
    assert "cap_text_small" not in _checks(root, design, {**CAP, "cap_min_text_mm": "5"})


def test_center_walk_on_narrow_columns():
    assert "cap_text_underlay" in _checks(*_doc(8, 1.5))
    assert "cap_text_underlay" in _checks(*_doc(8, 1.5, {"center_walk_underlay": "True",
                                                          "zigzag_underlay": "True"}))
    assert "cap_text_underlay" not in _checks(*_doc(8, 1.5, {"center_walk_underlay": "True"}))
    assert "cap_text_underlay" not in _checks(*_doc(8, 2.5))         # wide enough


def test_widening_suggestion_adds_to_the_fabric_pull_comp():
    f = _checks(*_doc(8, 0.8, {"center_walk_underlay": "True",
                               "pull_compensation_mm": "0.2"}))["cap_text_narrow"]
    (col,) = f["columns"]
    assert col["width_mm"] == pytest.approx(0.8, abs=0.01)
    assert col["suggest_pull_compensation_mm"] == pytest.approx(0.3)   # 0.2 + 0.1 per side
    assert "cap_text_narrow" not in _checks(*_doc(8, 1.2, {"center_walk_underlay": "True"}))
    # following the suggestion clears it
    assert "cap_text_narrow" not in _checks(*_doc(8, 0.8, {"center_walk_underlay": "True",
                                                            "pull_compensation_mm": "0.3"}))


def test_small_text_preset_validates():
    from cli_anything_inkstitch.schema.cache import load_schema
    from cli_anything_inkstitch.schema.validate import validate_param
    p = Path(cap.__file__).parent / "presets" / "cap-small-text-satin.json"
    d = json.loads(p.read_text())
    st = load_schema()["stitch_types"]["satin_column"]
    for k, v in d["params"].items():
        validate_param(st, k, v)


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_small_lettering_on_a_cap(tmp_path, monkeypatch):
    """small_lettering: "EST 2026" (4.2 mm) and "Brooklyn NY" (6.3 mm) are
    under 6.35 mm; its columns already carry center walk; the 0.76-0.98 mm
    columns get widening suggestions, and following them clears the warning."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    svg = tmp_path / "s.svg"
    shutil.copy(REF / "small_lettering.svg", svg)
    proj = str(tmp_path / "p.json")
    run = CliRunner()

    def cli(*a):
        r = run.invoke(cli_root, ["--json", *a])
        assert r.exit_code == 0, r.output
        return json.loads(r.output)

    cli("document", "open", "--project", proj, "--svg", str(svg))
    lint = cli("validate", "lint", "--project", proj)
    assert not [f for f in lint["warnings"] if f["check"].startswith("cap_text")]
    cli("document", "set-context", "--project", proj, "--cap-style", "structured")
    got = {}
    for f in cli("validate", "lint", "--project", proj)["warnings"]:
        got.setdefault(f["check"], {})[f["object"]] = f
    assert set(got["cap_text_small"]) == {"text0", "text1"}
    assert "cap_text_underlay" not in got
    narrow = got["cap_text_narrow"]["text1"]["columns"]
    assert all(c["width_mm"] < 1.0 for c in narrow)
    for c in narrow:
        cli("params", "set", "--project", proj, "--id", c["id"],
            "--pull-compensation-mm", str(c["suggest_pull_compensation_mm"]))
    again = cli("validate", "lint", "--project", proj)["warnings"]
    assert not [f for f in again if f["check"] == "cap_text_narrow"
                and f["object"] == "text1"]
