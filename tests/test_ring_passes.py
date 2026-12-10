"""cap_logo's ring sews in two top-layer passes; the gate's fix must work
on a machine with only the bootstrap schema (found testing the cap design)."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root

FIXTURE = Path(__file__).parent / "fixtures" / "reference" / "cap_logo.svg"


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def test_nearest_point_params_are_settable_on_the_bootstrap_schema():
    from cli_anything_inkstitch.schema.bootstrap import bootstrap_schema
    params = bootstrap_schema()["stitch_types"]["satin_column"]["params"]
    # lib/elements/satin_column.py SatinColumn.start/end_at_nearest_point
    assert params["end_at_nearest_point"]["default"] is True
    assert params["start_at_nearest_point"]["default"] is True


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_end_at_nearest_point_false_sews_the_ring_in_one_pass(tmp_path):
    svg = tmp_path / "cap_logo.svg"
    shutil.copy(FIXTURE, svg)
    proj = str(tmp_path / "p.json")
    assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    before = json.loads(_cli("artifact", "gate", "--project", proj, "--engine").output)
    assert [e["check"] for e in before["errors"]] == ["satin_multi_pass"]
    r = _cli("params", "set", "--project", proj, "--id", "logo_border",
             "--end_at_nearest_point=False")
    assert r.exit_code == 0, r.output
    after = json.loads(_cli("artifact", "gate", "--project", proj, "--engine").output)
    assert after["ok"] and after["engine"]["multi_pass_columns"] == 0
    assert after["engine"]["stitches"] < before["engine"]["stitches"]   # no doubled overlap
