"""P2-1: `validate decode` reports what a machine file holds.

Known answers come from patterns built here with pyembroidery (the writer the
engine uses, lib/output.py write_embroidery_file) and from the P1-5 decode of
cap_logo (docs/evidence/P1-5/results.json).
"""

from __future__ import annotations

import json
import pathlib
import shutil

import pyembroidery as pe
import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.engine_output import decode_machine_file

REF = pathlib.Path(__file__).parent / "fixtures" / "reference"
# how the engine writes (lib/output.py write_embroidery_file)
ENGINE_WRITE = {"trims": True, "full_jump": True}


def _cli(*args):
    return CliRunner().invoke(root, ["--json", *args])


def _pattern():
    """Two colours. Colour 1: a 10-stitch run of 2 mm stitches, one 14 mm
    stitch, a trim, then 3 more. Colour 2: 5 stitches. Units: 0.1 mm."""
    p = pe.EmbPattern()
    p.add_thread(pe.EmbThread("#ff0000"))
    p.add_thread(pe.EmbThread("#0000ff"))
    for i in range(11):
        p.add_stitch_absolute(pe.STITCH, i * 20, 0)       # 0 .. 20 mm
    p.add_stitch_absolute(pe.STITCH, 200 + 140, 0)        # one 14 mm stitch
    p.add_command(pe.TRIM)
    for i in range(3):
        p.add_stitch_absolute(pe.STITCH, 340, 100 + i * 20)
    p.add_command(pe.COLOR_CHANGE)
    for i in range(5):
        p.add_stitch_absolute(pe.STITCH, 0, 200 + i * 20)
    p.add_command(pe.END)
    return p


@pytest.mark.parametrize("fmt", ["dst", "pes", "jef", "exp"])
def test_known_pattern(tmp_path, fmt):
    path = tmp_path / f"p.{fmt}"
    pe.write(_pattern(), str(path), dict(ENGINE_WRITE))
    got = decode_machine_file(str(path))
    assert got["color_changes"] == 1
    assert got["trims"] >= 1                      # PES/EXP may add their own
    # the 14 mm stitch is one thread whether stored whole or split into
    # jump + stitch (DST > ~12.1 mm, JEF > 12.7 mm)
    assert got["longest_thread_mm"] == pytest.approx(14.0, abs=0.05)
    assert got["longest_stitch_mm"] <= 14.05
    box = got["bounding_box"]
    assert (box["width_mm"], box["height_mm"]) == pytest.approx((34.0, 28.0), abs=0.05)


def test_split_long_stitch_is_a_jump_plus_stitch_in_dst(tmp_path):
    # the control for longest_thread_mm: DST really does split it
    path = tmp_path / "p.dst"
    pe.write(_pattern(), str(path), dict(ENGINE_WRITE))
    got = decode_machine_file(str(path))
    assert got["jumps"] >= 1 and got["longest_stitch_mm"] < 12.2


def test_jef_trims_read_as_written(tmp_path):
    """JEF stores a trim as three zero-length jumps; the default reader drops
    them and calls long jumps trims (P1-5). Decode must not."""
    path = tmp_path / "p.jef"
    pe.write(_pattern(), str(path), dict(ENGINE_WRITE))
    ours = decode_machine_file(str(path))
    default = pe.read(str(path))
    default_trims = sum(1 for *_xy, c in default.stitches if (c & pe.COMMAND_MASK) == pe.TRIM)
    assert ours["trims"] == 1
    assert default_trims != ours["trims"]          # the trap is real


def test_cli_and_errors(tmp_path):
    path = tmp_path / "p.dst"
    pe.write(_pattern(), str(path), dict(ENGINE_WRITE))
    r = _cli("validate", "decode", str(path))
    assert r.exit_code == 0, r.output
    assert json.loads(r.stdout)["format"] == "dst"
    junk = tmp_path / "x.svg"
    junk.write_text("<svg/>")
    r = _cli("validate", "decode", str(junk))
    assert r.exit_code != 0 and "cannot decode" in r.output


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_engine_export_matches_the_p1_5_decode(tmp_path):
    svg = tmp_path / "cap_logo.svg"
    shutil.copy(REF / "cap_logo.svg", svg)
    proj = str(tmp_path / "p.json")
    assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    for fmt, trims in (("dst", 3), ("pes", 5), ("jef", 3)):
        out = tmp_path / f"c.{fmt}"
        r = _cli("export", "file", "--project", proj, "--format", fmt, "--out", str(out),
                 "--no-engine-check")
        assert r.exit_code == 0, r.output
        got = json.loads(_cli("validate", "decode", str(out)).stdout)
        assert (got["stitches"], got["trims"], got["color_changes"]) == (4874, trims, 2)
        # the logo is a 50 mm disc (ring outer radius 25 mm)
        box = got["bounding_box"]
        assert (box["width_mm"], box["height_mm"]) == pytest.approx((50.0, 50.0), abs=0.15)
