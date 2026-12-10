"""P2-7: preview stitch-sim draws each colour block in its own thread colour
and draws a long stitch the format split into jump + stitch as thread.

Known answers come from patterns built here and written with the engine's
writer settings (`{"trims": True, "full_jump": True}`).
"""

from __future__ import annotations

import json

import pyembroidery as pe
import pytest
from click.testing import CliRunner
from PIL import Image

from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery.needle_path import (
    read_pattern, split_limit_mm, thread_blocks,
)

ENGINE_WRITE = {"trims": True, "full_jump": True}


def _pattern(runs, colors=("#ff0000",)):
    """runs: list of (color index, [(x_mm, y_mm), ...], how_reached)."""
    p = pe.EmbPattern()
    for c in colors:
        p.add_thread(pe.EmbThread(c))
    cur = None
    for ci, pts, how in runs:
        if cur is not None and ci != cur:
            p.add_command(pe.COLOR_BREAK)
        elif how == "trim":
            p.add_command(pe.TRIM)
        if how in ("trim", "jump") or (cur is not None and ci != cur):
            p.add_stitch_absolute(pe.JUMP, pts[0][0] * 10, pts[0][1] * 10)
        cur = ci
        for x, y in pts:
            p.add_stitch_absolute(pe.STITCH, x * 10, y * 10)
    p.add_command(pe.END)
    return p


def _kinds(path):
    return [(round(abs(b[0] - a[0]), 1), k)
            for blk in thread_blocks(read_pattern(str(path)), path.suffix[1:])
            for a, b, k in blk["segments"]]


def test_split_limit_is_read_from_the_writer():
    assert split_limit_mm("dst") == pytest.approx(12.1)
    assert split_limit_mm("jef") == pytest.approx(12.7)
    assert split_limit_mm("pes") > 200


def test_dst_split_stitch_is_thread_and_short_jumps_are_travel(tmp_path):
    f = tmp_path / "a.dst"
    # a 14 mm stitch (split by the DST writer), then untrimmed 8 mm travel
    pe.write(_pattern([(0, [(0, 0), (2, 0), (16, 0), (18, 0)], None),
                       (0, [(26, 0), (28, 0)], "jump")]), str(f), ENGINE_WRITE)
    kinds = _kinds(f)
    assert (14.0, "split") in kinds
    assert (8.0, "travel") in kinds
    assert not any(k == "stitch" and d > 12.1 for d, k in kinds)


def test_pes_holds_the_long_stitch_whole(tmp_path):
    f = tmp_path / "a.pes"
    pe.write(_pattern([(0, [(0, 0), (2, 0), (16, 0), (18, 0)], None)]), str(f), ENGINE_WRITE)
    assert (14.0, "stitch") in _kinds(f)


def test_diagonal_within_the_axis_limit_is_not_split(tmp_path):
    # 10 x 11 mm = 14.9 mm long, but no axis over 12.1: DST stores it whole
    f = tmp_path / "a.dst"
    pe.write(_pattern([(0, [(0, 0), (10, 11), (12, 11)], None)]), str(f), ENGINE_WRITE)
    kinds = [k for blk in thread_blocks(read_pattern(str(f)), "dst") for *_, k in blk["segments"]]
    assert kinds == ["stitch", "stitch"]


def test_trimmed_move_is_a_jump_not_travel(tmp_path):
    f = tmp_path / "a.dst"
    pe.write(_pattern([(0, [(0, 0), (2, 0)], None), (0, [(10, 0), (12, 0)], "trim")]),
             str(f), ENGINE_WRITE)
    kinds = [k for _, k in _kinds(f)]
    assert "travel" not in kinds and "jump" in kinds


def _sim(tmp_path, f, *extra):
    out = tmp_path / "sim.png"
    r = CliRunner().invoke(root, ["--json", "preview", "stitch-sim", "--dst", str(f),
                                  "--out", str(out), "--width", "400", "--height", "400",
                                  "--background", "#ffffff", *extra])
    assert r.exit_code == 0, r.output
    return json.loads(r.output), Image.open(out).convert("RGB")


def test_each_colour_block_is_drawn_in_its_thread(tmp_path):
    f = tmp_path / "two.pes"
    pe.write(_pattern([(0, [(0, 0), (20, 0)], None), (1, [(0, 10), (20, 10)], None)],
                      colors=("#ff0000", "#0000ff")), str(f), ENGINE_WRITE)
    res, img = _sim(tmp_path, f)
    # PES snaps threads to its palette; the file's own colours are the answer
    stored = [t.hex_color() for t in pe.read(str(f)).threadlist]
    assert res["colors"] == stored and len(set(stored)) == 2
    px = {img.getpixel((x, y)) for x in range(img.width) for y in range(img.height)}
    for c in stored:                                     # old code: threadlist[0] only
        assert tuple(int(c[i:i + 2], 16) for i in (1, 3, 5)) in px


def test_split_satin_stitch_is_drawn_solid(tmp_path):
    f = tmp_path / "a.dst"
    pe.write(_pattern([(0, [(0, 0), (2, 0), (16, 0), (18, 0), (18, 4)], None)]),
             str(f), ENGINE_WRITE)
    res, img = _sim(tmp_path, f, "--thread-color", "#ff0000")
    assert res["split_stitches"] == 1
    # the top row of red is the 18 mm line along y=0. Old code drew its
    # 14 mm middle as a dashed grey jump, leaving a gap in the red.
    w, h = img.size
    red = (255, 0, 0)
    top = min(y for y in range(h) for x in range(w) if img.getpixel((x, y)) == red)
    xs = [x for x in range(w) if img.getpixel((x, top)) == red]
    assert len(xs) >= 0.95 * (max(xs) - min(xs) + 1)
    assert max(xs) - min(xs) > 0.8 * w
