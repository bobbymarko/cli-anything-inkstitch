"""P1-6a (AUDIT H1): ids that aren't in the SVG are refused before the engine runs.

Ink/Stitch reads a missing --id as "nothing selected" and then works on the whole
document (lib/extensions/base.py get_nodes). Before the fix `export file --id typo`
wrote the entire design, `tools auto-satin --ids typo` re-routed every satin, and
one bad id among good ones was dropped silently.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root

WIDE = Path(__file__).parent / "fixtures" / "reference" / "wide_shape.svg"   # wide_satin, wide_split, wide_fill


def _never(*_a, **_k):
    raise AssertionError("the engine must not run for an unknown id")


@pytest.fixture
def proj(tmp_path):
    svg, p = tmp_path / "d.svg", tmp_path / "d.json"
    shutil.copy(WIDE, svg)
    r = CliRunner().invoke(root, ["--json", "document", "open", "--svg", str(svg), "--project", str(p)])
    assert r.exit_code == 0, r.output
    return str(p), tmp_path


def _run(*args):
    return CliRunner().invoke(root, ["--json", *args], catch_exceptions=False)


def _err(r):
    return json.loads(r.stdout)["error"]


CASES = [
    ("export", ["export", "file", "--format", "dst", "--out", "{t}/x.dst", "--id", "nope"]),
    ("export", ["export", "file", "--format", "dst", "--out", "{t}/x.dst", "--id", "wide_fill", "--id", "nope"]),
    ("preview", ["preview", "generate", "--out", "{t}/p.svg", "--id", "nope"]),
    ("preview", ["preview", "stats", "--id", "nope"]),
    ("tools", ["tools", "auto-satin", "--ids", "nope"]),
    ("tools", ["tools", "auto-satin", "--ids", "wide_satin,nope"]),
    ("tools", ["tools", "auto-run", "--ids", "nope"]),
    ("tools", ["tools", "convert-to-satin", "--ids", "nope"]),
    ("tools", ["tools", "flip-satin", "--id", "nope"]),
]


@pytest.mark.parametrize("module,args", CASES)
def test_unknown_id_is_refused_before_the_engine(proj, module, args):
    p, t = proj
    args = [a.replace("{t}", str(t)) for a in args]
    target = {"export": "cli_anything_inkstitch.commands.export.run_extension_full",
              "preview": "cli_anything_inkstitch.commands.preview.run_extension_full",
              "tools": "cli_anything_inkstitch.commands.tools.run_extension_full"}[module]
    svg_before = (t / "d.svg").read_bytes()
    with patch(target, side_effect=_never):
        r = _run(*args[:2], "--project", p, *args[2:])
    assert r.exit_code == 1, r.output
    assert _err(r)["type"] == "UserError" and "'nope'" in _err(r)["message"]
    assert "wide_fill" not in _err(r)["message"] and "wide_satin" not in _err(r)["message"]
    assert (t / "d.svg").read_bytes() == svg_before          # nothing rewritten
    assert not (t / "x.dst").exists()


def test_all_missing_ids_are_named(proj):
    p, t = proj
    with patch("cli_anything_inkstitch.commands.export.run_extension_full", side_effect=_never):
        r = _run("export", "file", "--project", p, "--format", "dst", "--out", str(t / "x.dst"),
                 "--id", "a1", "--id", "wide_fill", "--id", "b2")
    assert "'a1', 'b2'" in _err(r)["message"]


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_a_real_id_still_exports_only_that_element(proj):
    """Differential: the whole band design vs --id wide_fill (its 1473-stitch tatami)."""
    p, t = proj
    whole = _run("export", "file", "--project", p, "--format", "csv", "--out", str(t / "a.csv"))
    one = _run("export", "file", "--project", p, "--format", "csv", "--out", str(t / "b.csv"),
               "--id", "wide_fill")
    assert whole.exit_code == 0 and one.exit_code == 0
    n_whole, n_one = json.loads(whole.stdout)["stitches"], json.loads(one.stdout)["stitches"]
    assert n_whole == 2627 and n_one == 1473
