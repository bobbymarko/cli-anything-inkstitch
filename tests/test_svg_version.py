"""P1-30: what `document open` stamps as inkstitch_svg_version, and how tools
judge "changed".

The CLI stamped version 3 (hand-written, "matches lib/update.py") while the
engine's current version is 4. To the engine every document this CLI opened
was outdated, so the first engine run "upgraded" it: it returned the whole
document (reported as `changed: true` though nothing changed) and wrote
max_stitch_length_mm="3" onto every fill (lib/update.py _update_to_four), so
fills sewed at 3 mm instead of the engine's 4 mm default.
"""

from __future__ import annotations

import ast
import json
import pathlib

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.svg.document import (
    INKSTITCH_SVG_VERSION, LEGACY_UNVERSIONED_STAMP, load_svg)

ENGINE = pathlib.Path(__file__).parent.parent / "inkstitch"
needs_binary = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")

PLAIN = """<svg xmlns="http://www.w3.org/2000/svg" width="20mm" height="20mm" viewBox="0 0 75.590551 75.590551">
 {meta}<path id="sq" d="M10,10 H60 V60 H10 Z" {paint}/>
</svg>"""


def _stamp(tmp_path, text):
    p = tmp_path / "d.svg"
    p.write_text(text)
    root_el = load_svg(p).getroot()
    return [el.text for el in root_el.iter()
            if isinstance(el.tag, str) and etree.QName(el).localname == "inkstitch_svg_version"]


@pytest.mark.skipif(not (ENGINE / "lib" / "update.py").exists(),
                    reason="inkstitch source checkout not present")
def test_version_is_the_engines():
    tree = ast.parse((ENGINE / "lib" / "update.py").read_text())
    mined = next(node.value.value for node in tree.body
                 if isinstance(node, ast.Assign)
                 and any(getattr(t, "id", None) == "INKSTITCH_SVG_VERSION" for t in node.targets))
    assert INKSTITCH_SVG_VERSION == mined


def test_new_document_gets_the_current_version(tmp_path):
    assert _stamp(tmp_path, PLAIN.format(meta="", paint='fill="#c00"')) == [str(INKSTITCH_SVG_VERSION)]


@pytest.mark.parametrize("attr", ['xmlns:inkstitch="http://inkstitch.org/namespace" inkstitch:fill_method="tatami_fill"',
                                  'embroider_angle="45"'])
def test_unversioned_document_with_params_keeps_the_legacy_stamp(tmp_path, attr):
    text = PLAIN.format(meta="", paint=f'fill="#c00" {attr}')
    if "xmlns:inkstitch" in attr:
        text = text.replace('<svg xmlns="http://www.w3.org/2000/svg"',
                            '<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"')
        text = text.replace(' xmlns:inkstitch="http://inkstitch.org/namespace" inkstitch:', ' inkstitch:')
    assert _stamp(tmp_path, text) == [str(LEGACY_UNVERSIONED_STAMP)]


def test_an_existing_version_is_kept(tmp_path):
    meta = "<metadata><inkstitch_svg_version>2</inkstitch_svg_version></metadata>"
    assert _stamp(tmp_path, PLAIN.format(meta=meta, paint='fill="#c00"')) == ["2"]


def _open(tmp_path, text, name="d"):
    svg, proj = tmp_path / f"{name}.svg", tmp_path / f"{name}.json"
    svg.write_text(text)
    r = CliRunner().invoke(root, ["--json", "document", "open", "--project", str(proj), "--svg", str(svg)])
    assert r.exit_code == 0, r.output
    return svg, str(proj)


def _auto_satin(proj):
    r = CliRunner().invoke(root, ["--json", "tools", "auto-satin", "--project", proj, "--ids", "sq"])
    assert r.exit_code == 0, r.output
    return json.loads(r.stdout)


V3 = "<metadata><inkstitch_svg_version>3</inkstitch_svg_version></metadata>"
# the engine only runs its upgrade on a document that has Ink/Stitch params
# (lib/update.py update_inkstitch_document)
V3_PARAMS = ("""<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"
 width="20mm" height="20mm" viewBox="0 0 75.590551 75.590551">
 """ + V3 + """<path id="sq" d="M10,10 H60 V60 H10 Z" {paint} inkstitch:running_stitch_length_mm="2"/>
</svg>""")


@needs_binary
class TestChangedMeansTheArtChanged:
    def test_fresh_document_tool_that_does_nothing_reports_no_change(self, tmp_path):
        _svg, proj = _open(tmp_path, PLAIN.format(meta="", paint='fill="#c00"'))
        p = _auto_satin(proj)
        assert p["changed"] is False
        assert "satin" in p.get("engine_message", "")

    def test_version_bump_alone_is_not_a_change(self, tmp_path):
        # a v3 document with Ink/Stitch params on a stroke: the engine's
        # 3 -> 4 update touches only <metadata> (version + its settings'
        # defaults), yet returns the whole document
        _svg, proj = _open(tmp_path, V3_PARAMS.format(paint='fill="none" stroke="#000"'))
        p = _auto_satin(proj)
        assert p["changed"] is False, p
        assert p["engine_metadata_written"]["inkstitch_svg_version"] == str(INKSTITCH_SVG_VERSION)
        # and it stays settled: the engine's stamp is the one kept
        p = _auto_satin(proj)
        assert p["changed"] is False and "engine_metadata_written" not in p, p

    def test_a_real_engine_edit_is_still_a_change(self, tmp_path):
        # control: a v3 document with a fill gets max_stitch_length_mm="3"
        # written by the same update, which IS a change to the art
        svg, proj = _open(tmp_path, V3_PARAMS.format(paint='fill="#c00"'))
        p = _auto_satin(proj)
        assert p["changed"] is True, p
        assert 'max_stitch_length_mm="3"' in svg.read_text()


@needs_binary
def test_fresh_fills_sew_at_the_engines_default_length(tmp_path):
    """Differential, the real workflow: open a plain fill, `params set` it,
    export. Stamped 3 (the old `document open`), the engine's 3 -> 4 update
    then caps the fill at 3 mm stitches; stamped current, it sews at the
    engine's 4 mm default."""
    import pyembroidery
    wide = PLAIN.replace('<path id="sq" d="M10,10 H60 V60 H10 Z"',
                         '<path id="sq" d="M10,10 H180 V60 H10 Z"').replace(
        'width="20mm" height="20mm" viewBox="0 0 75.590551 75.590551"',
        'width="60mm" height="20mm" viewBox="0 0 226.77 75.590551"')
    longest = {}
    for name, meta in (("fresh", ""), ("old_stamp", V3)):
        _svg, proj = _open(tmp_path, wide.format(meta=meta, paint='fill="#c00"'), name)
        r = CliRunner().invoke(root, ["--json", "params", "set", "--project", proj, "--id", "sq",
                                      "--stitch-type", "auto_fill"])
        assert r.exit_code == 0, r.output
        out = tmp_path / f"{name}.dst"
        r = CliRunner().invoke(root, ["--json", "export", "file", "--project", proj, "--format", "dst",
                                      "--out", str(out), "--no-engine-check"])
        assert r.exit_code == 0, r.output
        pat = pyembroidery.read(str(out))
        st = [(x, y) for x, y, c in pat.stitches if c == pyembroidery.STITCH]
        longest[name] = max(((b[0] - a[0]) ** 2 + (b[1] - a[1]) ** 2) ** 0.5 / 10
                            for a, b in zip(st, st[1:]) if abs(b[1] - a[1]) < 1)
    assert longest["old_stamp"] <= 3.05, longest
    assert 3.5 < longest["fresh"] <= 4.05, longest
