"""P2-5: tools/evidence_compare.py writes before/after evidence.

Machine-file inputs need no engine; the known answer is the pattern built
here. A split long stitch (DST stores > ~12.1 mm as jump + stitch) must be
drawn as one stitch, like `validate decode`'s longest_thread_mm.
"""

from __future__ import annotations

import importlib.util
import json
import pathlib
import shutil

import pyembroidery as pe
import pytest

from cli_anything_inkstitch.binary import discover

ROOT = pathlib.Path(__file__).parent.parent
spec = importlib.util.spec_from_file_location("evidence_compare", ROOT / "tools" / "evidence_compare.py")
ec = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ec)


def _write(path, n, long_mm=None):
    p = pe.EmbPattern()
    p.add_thread(pe.EmbThread("#ff0000"))
    for i in range(n):
        p.add_stitch_absolute(pe.STITCH, i * 20, 0)
    if long_mm:
        p.add_stitch_absolute(pe.STITCH, (n - 1) * 20 + long_mm * 10, 0)
    p.add_command(pe.END)
    pe.write(p, str(path), {"trims": True, "full_jump": True})


def test_machine_files(tmp_path):
    a, b = tmp_path / "a.dst", tmp_path / "b.dst"
    _write(a, 10)
    _write(b, 15, long_mm=14)
    res = ec.compare(a, b, tmp_path / "out")
    assert (tmp_path / "out" / "compare.png").exists()
    saved = json.loads((tmp_path / "out" / "compare.json").read_text())
    assert saved["difference"]["stitches"] == res["after"]["stitches"] - res["before"]["stitches"]
    assert res["after"]["longest_thread_mm"] == pytest.approx(14.0, abs=0.05)


def test_split_stitch_is_drawn_as_one_thread(tmp_path):
    b = tmp_path / "b.dst"
    _write(b, 3, long_mm=14)
    segs = [s for blk in ec.threads_of(b) for s in blk["segments"]]
    longest = max(segs, key=lambda s: ((s[1][0] - s[0][0]) ** 2 + (s[1][1] - s[0][1]) ** 2))
    a, c, travel = longest
    assert abs(c[0] - a[0]) == pytest.approx(14.0, abs=0.05)   # one 14 mm thread
    assert travel                                              # stored via a jump


def test_cli_default_out_dir_is_the_task_folder(tmp_path, monkeypatch):
    a, b = tmp_path / "a.dst", tmp_path / "b.dst"
    _write(a, 5)
    _write(b, 6)
    monkeypatch.setattr(ec, "REPO", tmp_path)
    assert ec.main(["--task", "PX-1", "--before", str(a), "--after", str(b)]) == 0
    assert (tmp_path / "docs" / "evidence" / "PX-1" / "compare.json").exists()


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_svg_inputs_go_through_the_engine(tmp_path):
    ref = ROOT / "tests" / "fixtures" / "reference" / "cap_logo.svg"
    a = tmp_path / "cap_logo.svg"
    shutil.copy(ref, a)
    res = ec.compare(a, a, tmp_path / "out")
    assert res["before"]["stitches"] == 4874          # P1-5's decode of cap_logo
    assert all(v == 0 for v in res["difference"].values())
