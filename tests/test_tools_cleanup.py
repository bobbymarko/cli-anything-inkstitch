"""P2-4: `tools cleanup` exposes the engine's Cleanup options and a dry run.

Known answer: a document with one object of each removable kind next to a
keeper of the same kind (lib/extensions/cleanup.py Cleanup.effect: fills
under fill_threshold mm², strokes/satins under *_threshold mm, empty d,
empty groups).
"""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root

pytestmark = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
DOC = f"""<svg {NS} width="60mm" height="40mm" viewBox="0 0 60 40">
<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>
<path id="big_fill" d="M5,5 L25,5 L25,25 L5,25 Z" fill="#f00"/>
<path id="tiny_fill" d="M40,5 L41,5 L41,6 L40,6 Z" fill="#f00"/>
<path id="long_stroke" d="M5,30 L50,30" fill="none" stroke="#000" stroke-width="0.3"/>
<path id="short_stroke" d="M40,20 L40.5,20" fill="none" stroke="#000" stroke-width="0.3"/>
<path id="empty_d" d="" fill="#f00"/>
<g id="empty_group"/>
</svg>"""
REMOVABLE = ["empty_d", "empty_group", "short_stroke", "tiny_fill"]


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


@pytest.fixture
def proj(tmp_path):
    svg = tmp_path / "d.svg"
    svg.write_text(DOC)
    p = str(tmp_path / "d.json")
    assert _cli("document", "open", "--project", p, "--svg", str(svg)).exit_code == 0
    return p, svg


def test_dry_run_lists_and_changes_nothing(proj):
    p, svg = proj
    before = svg.read_text()
    r = _cli("tools", "cleanup", "--project", p, "--dry-run")
    assert r.exit_code == 0, r.output
    assert json.loads(r.stdout)["would_remove"] == REMOVABLE
    assert svg.read_text() == before


def test_real_run_removes_exactly_the_dry_run_list_and_undoes(proj):
    p, svg = proj
    r = _cli("tools", "cleanup", "--project", p)
    assert r.exit_code == 0, r.output
    assert json.loads(r.stdout)["removed"] == REMOVABLE
    text = svg.read_text()
    assert "big_fill" in text and "long_stroke" in text
    assert not any(f'id="{i}"' in text for i in REMOVABLE)
    assert _cli("session", "undo", "--project", p).exit_code == 0
    assert all(f'id="{i}"' in svg.read_text() for i in REMOVABLE)


def test_keep_flags_and_thresholds_reach_the_engine(proj):
    p, _svg = proj
    got = json.loads(_cli("tools", "cleanup", "--project", p, "--dry-run", "--keep-fills",
                          "--keep-empty-groups").stdout)["would_remove"]
    assert got == ["empty_d", "short_stroke"]
    # a 0.4 mm² threshold spares the 1 mm² fill; a 0.3 mm one the 0.5 mm stroke
    got = json.loads(_cli("tools", "cleanup", "--project", p, "--dry-run",
                          "--fill-threshold-mm2", "0.4", "--stroke-threshold-mm", "0.3").stdout)
    assert got["would_remove"] == ["empty_d", "empty_group"]
