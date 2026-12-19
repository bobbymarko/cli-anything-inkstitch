"""Chroma's fill start/end positions must survive into the SVG.

A digitiser picks where a shape starts and ends so the fill crosses it in one
pass. Chroma stores that as the object's first and last stitch, and Ink/Stitch
reads it as a command (fill_stitch.py get_starting_point / get_ending_point),
so it is recoverable -- and lost unless something carries it.
"""

from __future__ import annotations

import re

import pytest

import tools_path  # noqa: F401  (puts tools/ on sys.path)
from rde_start_end import apply
from rde_synth import build, fill_rows, object_payload, rect
from rde_to_inkstitch import convert
from svg_scale import scale_svg

CYAN = [((4, 141, 173), "1295", "Cyan")]


def _design(tmp_path, name="d.rde"):
    """One square whose fill deliberately runs bottom-left to top-right."""
    stitches = fill_rows(0, 0, 200, 200)
    return build(tmp_path / name, CYAN,
                 [object_payload(0, stitches, [rect(0, 0, 200, 200)])]), stitches


def _commands(svg):
    return {m.group(1): (float(m.group(2)), float(m.group(3)))
            for m in re.finditer(
                # lxml picks its own prefix for the xlink namespace.
                r'href="#inkstitch_(\w+)"[^>]*?\sx="([-\d.]+)"\s+y="([-\d.]+)"', svg)}


def test_start_and_end_land_on_the_first_and_last_stitch(tmp_path):
    design, stitches = _design(tmp_path)
    svg_path = tmp_path / "d.svg"
    svg, _ = convert(str(design), start_end=False)
    svg_path.write_text(svg)

    assert apply(str(design), str(svg_path)) == 1
    cmds = _commands(svg_path.read_text())
    assert set(cmds) == {"starting_point", "ending_point"}

    # The .rde is in 0.1 mm units and the SVG in px, both from the same origin.
    px = 0.1 * 96 / 25.4
    xs = [s[0] for s in stitches]
    ys = [s[1] for s in stitches]
    for cmd, stitch in (("starting_point", stitches[0]), ("ending_point", stitches[-1])):
        want = ((stitch[0] - min(xs)) * px, (stitch[1] - min(ys)) * px)
        assert cmds[cmd] == pytest.approx(want, abs=0.05)


def test_a_scaled_design_gets_them_in_scaled_places(tmp_path):
    """A youth size is the same design at another scale; the factor is
    recovered from the document rather than remembered by the caller."""
    design, stitches = _design(tmp_path)
    full = tmp_path / "full.svg"
    svg, _ = convert(str(design), start_end=False)
    full.write_text(svg)
    half = tmp_path / "half.svg"
    half.write_text(scale_svg(svg, 0.5))

    apply(str(design), str(full))
    apply(str(design), str(half))
    a, b = _commands(full.read_text()), _commands(half.read_text())
    for cmd in ("starting_point", "ending_point"):
        assert b[cmd] == pytest.approx((a[cmd][0] / 2, a[cmd][1] / 2), abs=0.05)


def test_convert_attaches_them_by_default(tmp_path):
    """Bob (via four-threads, 12-07): the converter does this by default, so a
    fill never sews out and back from an entry Ink/Stitch picked itself."""
    stitches = fill_rows(0, 0, 100, 100)
    design = build(tmp_path / "f.rde", CYAN,
                   [object_payload(0, stitches, [rect(0, 0, 100, 100)])])
    svg, counts = convert(str(design))
    assert counts["fill"] == 1
    cmds = _commands(svg)
    assert set(cmds) == {"starting_point", "ending_point"}
    px = 0.1 * 96 / 25.4
    xs = [s[0] for s in stitches]
    ys = [s[1] for s in stitches]
    for cmd, stitch in (("starting_point", stitches[0]), ("ending_point", stitches[-1])):
        want = ((stitch[0] - min(xs)) * px, (stitch[1] - min(ys)) * px)
        assert cmds[cmd] == pytest.approx(want, abs=0.05)
    assert _commands(convert(str(design), start_end=False)[0]) == {}


def test_convert_is_byte_stable(tmp_path):
    """rde_regress digests the SVG, so two conversions of one design must be
    identical: command ids come from the path id, not a random token."""
    design, _ = _design(tmp_path)
    assert convert(str(design))[0] == convert(str(design))[0]


from cli_anything_inkstitch.binary import discover  # noqa: E402


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_engine_sews_from_the_commanded_start_to_the_commanded_end(tmp_path):
    """The engine side of the default: exported with the commands, the fill's
    first-to-last stitch matches the commanded start-to-end, and the plan
    differs from the export without them. The export is re-centred, so the
    test compares the start->end vector rather than absolute points."""
    from rde_export_check import commanded_points, stitch_runs
    import os
    import subprocess

    # Sewn bottom to top: the opposite of where Ink/Stitch starts on its own,
    # so the commands have something to change.
    stitches = fill_rows(0, 0, 100, 100)[::-1]
    design = build(tmp_path / "r.rde", CYAN,
                   [object_payload(0, stitches, [rect(0, 0, 100, 100)])])

    def export(start_end):
        p = tmp_path / f"e{int(start_end)}.svg"
        p.write_text(convert(str(design), start_end=start_end)[0])
        out = subprocess.run([str(discover()), "--extension=output", "--format=csv", str(p)],
                             capture_output=True, text=True, timeout=600,
                             env={**os.environ, "INKSTITCH_OFFLINE_SCRIPT": "true"})
        runs = stitch_runs(out.stdout)
        assert len(runs) == 1, out.stderr[-500:]
        return p.read_text(), runs[0]

    svg_on, run_on = export(True)
    _, run_off = export(False)
    assert run_on != run_off

    _, cmds = commanded_points(svg_on)
    (c,) = cmds.values()
    want = (c["ending_point"][0] - c["starting_point"][0], c["ending_point"][1] - c["starting_point"][1])
    got = (run_on[-1][0] - run_on[0][0], run_on[-1][1] - run_on[0][1])
    assert got == pytest.approx(want, abs=1.5)


def test_apply_skips_fills_that_already_have_them(tmp_path):
    """convert() attaches start/end by default; running rde_start_end on its
    output must not add a second pair."""
    design = build(tmp_path / "f.rde", CYAN,
                   [object_payload(0, fill_rows(0, 0, 100, 100), [rect(0, 0, 100, 100)])])
    svg_path = tmp_path / "d.svg"
    svg_path.write_text(convert(str(design))[0])
    before = svg_path.read_text()
    assert before.count('#inkstitch_starting_point"') == 1
    assert apply(str(design), str(svg_path)) == 0
    assert svg_path.read_text().count("#inkstitch_starting_point\"") == before.count("#inkstitch_starting_point\"")
