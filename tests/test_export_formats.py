"""P1-5: trims and color changes survive export to DST, PES and JEF.

Ground truth is the engine's own stitch plan, exported as CSV. Each machine
file is decoded and every planned TRIM / COLOR_CHANGE must be there at the same
point in the stitch sequence (events are keyed by how many stitches precede
them, so formats that place the origin differently -- PES -- still compare).

JEF has no trim command: Ink/Stitch's writer (pyembroidery JefWriter, trims=True)
stores a trim as three zero-length jumps. pyembroidery's JEF *reader* only finds
them with trims=True, trim_at=3; by default it drops zero jumps and guesses trims
from jumps longer than 3 mm, which loses real trims and invents one per split
long stitch. So JEF is decoded with those settings here.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root

pytestmark = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")

FIXTURE = Path(__file__).parent / "fixtures" / "reference" / "cap_logo.svg"   # 3 trims, 2 color changes
JEF_AS_WRITTEN = {"trims": True, "trim_at": 3, "trim_distance": None}


def _events(path, settings=None):
    import pyembroidery as pe
    pat = pe.read(str(path), settings) if settings else pe.read(str(path))
    n, out = 0, {"trim": [], "color_change": [], "stitches": 0}
    for _x, _y, c in pat.stitches:
        c &= pe.COMMAND_MASK
        if c == pe.STITCH:
            n += 1
        elif c == pe.TRIM:
            out["trim"].append(n)
        elif c == pe.COLOR_CHANGE:
            out["color_change"].append(n)
    out["stitches"] = n
    return out


def _all_found(ref, got, tol=2):
    left = list(got)
    for p in ref:
        j = next((k for k, q in enumerate(left) if abs(p - q) <= tol), None)
        if j is None:
            return False
        left.pop(j)
    return True


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    work = tmp_path_factory.mktemp("fmt")
    svg, proj = work / "cap_logo.svg", work / "cap_logo.json"
    shutil.copy(FIXTURE, svg)
    runner = CliRunner()
    r = runner.invoke(root, ["--json", "document", "open", "--svg", str(svg), "--project", str(proj)])
    assert r.exit_code == 0, r.output
    files = {}
    for fmt in ("csv", "dst", "pes", "jef"):
        out = work / f"cap_logo.{fmt}"
        r = runner.invoke(root, ["--json", "export", "file", "--project", str(proj),
                                 "--format", fmt, "--out", str(out)])
        assert r.exit_code == 0, r.output
        assert json.loads(r.stdout)["bytes"] > 0
        files[fmt] = out
    return files


def test_plan_has_the_events_this_test_relies_on(exported):
    plan = _events(exported["csv"])
    assert len(plan["trim"]) == 3 and len(plan["color_change"]) == 2


@pytest.mark.parametrize("fmt", ["dst", "pes", "jef"])
def test_every_planned_trim_and_color_change_survives(exported, fmt):
    plan = _events(exported["csv"])
    got = _events(exported[fmt], JEF_AS_WRITTEN if fmt == "jef" else None)
    assert got["stitches"] == plan["stitches"]
    assert _all_found(plan["trim"], got["trim"]), (plan["trim"], got["trim"])
    assert _all_found(plan["color_change"], got["color_change"]), (plan["color_change"], got["color_change"])


def test_jef_trims_are_three_zero_jumps_in_the_file(exported):
    raw = exported["jef"].read_bytes()
    assert raw.count(b"\x80\x02\x00\x00" * 3) == 3


def test_default_jef_reader_misreports_trims(exported):
    """Pins the decoder pitfall: read with defaults, JEF loses a planned trim here. If this
    starts failing, pyembroidery changed its JEF defaults -- revisit P2-1's decoder settings."""
    plan = _events(exported["csv"])
    assert not _all_found(plan["trim"], _events(exported["jef"])["trim"])
