"""P3-3: `tools sequence --cap` — bottom-up, centre-out, colours kept.

Document order is stitch order (lib/elements/utils/nodes.py iterate_nodes),
so the differential is the order the engine sews the squares in.
"""

from __future__ import annotations

import json

import pyembroidery as pe
import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root

NS = ('xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
      'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"')
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'


def sq(i, x, y, color="#ff0000", s=8):
    return f'<rect id="{i}" x="{x}" y="{y}" width="{s}" height="{s}" fill="{color}"/>'


# top row first in the document, each row left to right; x centre = 50
BODY = (sq("tl", 10, 10) + sq("tc", 46, 10) + sq("tr", 82, 10) +
        sq("bl", 10, 40) + sq("bc", 46, 40) + sq("br", 82, 40))


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _project(tmp_path, body, name="d"):
    svg = tmp_path / f"{name}.svg"
    svg.write_text(f'<svg {NS} width="100mm" height="60mm" viewBox="0 0 100 60">{V4}{body}</svg>')
    proj = str(tmp_path / f"{name}.json")
    assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    return proj, svg


def _order(svg):
    from lxml import etree
    return [e.get("id") for e in etree.parse(str(svg)).getroot().iter("{*}rect")]


def test_cap_order_bottom_row_first_centre_out(tmp_path):
    proj, svg = _project(tmp_path, BODY)
    r = _cli("tools", "sequence", "--project", proj, "--cap")
    assert r.exit_code == 0, r.output
    assert _order(svg) == ["bc", "bl", "br", "tc", "tl", "tr"]
    assert json.loads(r.output)["moved"] > 0


def test_dry_run_changes_nothing_and_undo_restores(tmp_path):
    proj, svg = _project(tmp_path, BODY)
    before = svg.read_bytes()
    r = _cli("tools", "sequence", "--project", proj, "--cap", "--dry-run")
    assert json.loads(r.output)["runs"][0]["after"] == ["bc", "bl", "br", "tc", "tl", "tr"]
    assert svg.read_bytes() == before
    _cli("tools", "sequence", "--project", proj, "--cap")
    assert _cli("session", "undo", "--project", proj).exit_code == 0
    assert _order(svg) == ["tl", "tc", "tr", "bl", "bc", "br"]


def test_colours_never_pass_each_other(tmp_path):
    # red, blue, red: three runs of one unit each; nothing may move
    body = sq("a", 10, 40) + sq("b", 46, 40, "#0000ff") + sq("c", 82, 10)
    proj, svg = _project(tmp_path, body)
    r = _cli("tools", "sequence", "--project", proj, "--cap")
    assert json.loads(r.output)["moved"] == 0 and _order(svg) == ["a", "b", "c"]
    # a blue outline after the red fills stays last
    body = BODY + '<path id="o" d="M5,5 L95,5 L95,55 L5,55 Z" fill="none" stroke="#0000ff"/>'
    proj, svg = _project(tmp_path, body, name="o")
    _cli("tools", "sequence", "--project", proj, "--cap")
    from lxml import etree
    ids = [e.get("id") for e in etree.parse(str(svg)).getroot()
           if isinstance(e.tag, str) and e.get("id") and e.tag.endswith(("rect", "path"))]
    assert ids[-1] == "o"


def test_letters_inside_a_group_are_ordered(tmp_path):
    body = f'<g id="text0">{sq("l0", 10, 40)}{sq("l1", 46, 40)}{sq("l2", 82, 40)}</g>'
    proj, svg = _project(tmp_path, body)
    _cli("tools", "sequence", "--project", proj, "--cap")
    assert _order(svg) == ["l1", "l0", "l2"]


def test_needs_a_mode(tmp_path):
    proj, _ = _project(tmp_path, BODY)
    assert _cli("tools", "sequence", "--project", proj).exit_code != 0


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_engine_sews_the_new_order(tmp_path):
    def sewn(proj, name):
        out = tmp_path / f"{name}.pes"
        r = _cli("export", "file", "--project", proj, "--format", "pes", "--out", str(out),
                 "--no-engine-check")
        assert r.exit_code == 0, r.output
        boxes = {"tl": (10, 10), "tc": (46, 10), "tr": (82, 10),
                 "bl": (10, 40), "bc": (46, 40), "br": (82, 40)}
        pat = pe.read(str(out))
        xs = [s[0] for s in pat.stitches if s[2] == pe.STITCH]
        ys = [s[1] for s in pat.stitches if s[2] == pe.STITCH]
        # pattern coordinates are 0.1 mm, centred; shift to the document frame
        ox = (min(xs) + max(xs)) / 2 / 10 - 50
        oy = (min(ys) + max(ys)) / 2 / 10 - 29
        order = []
        for x, y, c in pat.stitches:
            if c != pe.STITCH:
                continue
            px, py = x / 10 - ox, y / 10 - oy
            for k, (bx, by) in boxes.items():
                if bx - 1 <= px <= bx + 9 and by - 1 <= py <= by + 9 and k not in order:
                    order.append(k)
        return order

    proj, _ = _project(tmp_path, BODY)
    assert sewn(proj, "before") == ["tl", "tc", "tr", "bl", "bc", "br"]
    _cli("tools", "sequence", "--project", proj, "--cap")
    assert sewn(proj, "after") == ["bc", "bl", "br", "tc", "tl", "tr"]


def test_trims_follow_the_new_neighbours(tmp_path):
    """Every unit but the run's last ends in a trim after a reorder; the
    last keeps the trim state the old last unit had (embroidery/sequence.py:
    small_lettering's words otherwise laid 16.6 mm of untrimmed thread)."""
    from lxml import etree
    body = BODY.replace('id="br"', 'id="br" inkstitch:trim_after="True"')
    proj, svg = _project(tmp_path, body)
    r = _cli("tools", "sequence", "--project", proj, "--cap")
    root = etree.parse(str(svg)).getroot()
    trim = {e.get("id"): e.get("{http://inkstitch.org/namespace}trim_after")
            for e in root.iter("{*}rect")}
    order = _order(svg)
    assert all(trim[i] == "True" for i in order[:-1])
    assert trim[order[-1]] == "True"          # br, the old last, was trimmed
    assert json.loads(r.output)["runs"][0]["trims_changed"] == 5


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_reordered_words_lay_no_untrimmed_thread(tmp_path):
    from cli_anything_inkstitch.engine_output import decode_machine_file
    # two "words" (groups) of touching letters, neither ends in a trim; the
    # bottom word is second. Before: the jump between words lays thread (the
    # control); after: the words swap and the first one ends in a trim.
    body = (f'<g id="w0">{sq("a0", 40, 10)}{sq("a1", 48.5, 10)}</g>'
            f'<g id="w1">{sq("b0", 40, 40)}{sq("b1", 48.5, 40)}</g>')
    proj, svg = _project(tmp_path, body)

    def longest(name):
        out = tmp_path / f"{name}.dst"
        assert _cli("export", "file", "--project", proj, "--format", "dst", "--out", str(out),
                    "--no-engine-check").exit_code == 0
        return decode_machine_file(str(out))["longest_thread_mm"]

    before = longest("before")
    assert before > 20
    assert _cli("tools", "sequence", "--project", proj, "--cap").exit_code == 0
    assert _order(svg)[:2] == ["b0", "b1"] or _order(svg)[:2] == ["b1", "b0"]
    after = longest("after")
    assert after < 8.5          # measured 22.0 -> 4.0
