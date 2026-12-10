"""P1-32: every stitch type's defining attribute must be one the engine reads.

`params set --stitch-type legacy_fill` wrote auto_fill="False" and
`--stitch-type manual_stitch` wrote manual_stitch="True". Since svg version 4
the engine reads neither: only lib/update.py converts them, and only in a
document stamped older (_update_to_four; _update_to_one/_update_to_two). Once
P1-30 stamped new documents with the current version, legacy_fill sewed a
plain tatami fill (manual_stitch already sewed a running stitch). The
bootstrap's `cross_stitch_half` type was invented outright: fill_method
"cross_stitch_half" is no engine option and also sews tatami
(docs/evidence/P1-32/cross_stitch_half.py).

The engine-backed tests here drive the same element two ways and compare the
stitch plans (CLAUDE.md rule 3).
"""

from __future__ import annotations

import pathlib

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks, stitch_plan_svg
from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.schema.bootstrap import STITCH_TYPES, bootstrap_schema

ENGINE = pathlib.Path(__file__).parent.parent / "inkstitch"
needs_source = pytest.mark.skipif(not (ENGINE / "lib" / "elements").exists(),
                                  reason="inkstitch source checkout not present")
needs_binary = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")

# Types whose definer is knowingly not an engine option (none since P1-37:
# bean_stitch wrote stroke_method="bean_stitch", which the engine sews as a
# plain running stitch; it now writes bean_stitch_repeats="1").
KNOWN_INVENTED: set[str] = set()

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
# Stamped current (lib/update.py INKSTITCH_SVG_VERSION 4) so that a document
# born with inkstitch attrs is not "upgraded" (P1-30: it would get 3 mm fills).
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
FILL = (f'<svg {NS} width="40mm" height="40mm" viewBox="0 0 40 40">{V4}'
        '<path id="e" d="M5,5 L35,5 L35,30 L5,35 Z" fill="#ff0000" {a}/></svg>')
STROKE = (f'<svg {NS} width="40mm" height="40mm" viewBox="0 0 40 40">{V4}'
          '<path id="e" d="M5,5 L35,5 L35,30" fill="none" stroke="#000000" '
          'stroke-width="0.3" {a}/></svg>')


def _cli(*args):
    return CliRunner().invoke(root, ["--json", *args])


def _open(tmp_path, name, svg_text):
    svg = tmp_path / f"{name}.svg"
    svg.write_text(svg_text)
    proj = str(tmp_path / f"{name}.json")
    r = _cli("document", "open", "--project", proj, "--svg", str(svg))
    assert r.exit_code == 0, r.output
    return proj, svg


def _plan(proj):
    blocks = extract_stitch_blocks(stitch_plan_svg(proj))
    return [tuple(round(c, 3) for c in pt) for b in blocks["blocks"] for p in b["paths"]
            for pt in (p["points"] if isinstance(p, dict) else p)]


def _plan_of(tmp_path, name, template, *set_args, attrs=""):
    proj, svg = _open(tmp_path, name, template.format(a=attrs))
    if set_args:
        r = _cli("params", "set", "--project", proj, "--id", "e", *set_args)
        assert r.exit_code == 0, r.output
    return _plan(proj), svg.read_text()


def test_no_invented_cross_stitch_half():
    assert "cross_stitch_half" not in STITCH_TYPES
    assert "cross_stitch_method" in bootstrap_schema()["stitch_types"]["cross_stitch"]["params"]


def test_every_method_definer_is_an_engine_option():
    """A definer on a combo param must be one of the mined options (the
    shipped param table carries them, so this needs no source)."""
    for st, body in bootstrap_schema()["stitch_types"].items():
        da = body.get("defining_attribute")
        if not da or st in KNOWN_INVENTED:
            continue
        spec = body["params"].get(da["name"]) or {}
        if spec.get("type") == "combo":
            assert da["value"] in spec["options"], (st, da)


def test_no_definer_is_a_pre_v4_attr():
    for st, body in STITCH_TYPES.items():
        da = body.get("defining_attribute") or {}
        assert da.get("name") not in ("manual_stitch",), st
        assert da != {"name": "auto_fill", "value": "False"}, st


@needs_source
def test_bootstrap_definers_match_the_extracted_schema():
    from cli_anything_inkstitch.schema.extract import extract_schema
    mined = extract_schema(ENGINE)["stitch_types"]
    for st, body in STITCH_TYPES.items():
        if st == "auto_fill":
            continue  # bootstrap keeps auto_fill="True" (ignored, harmless); mined aliases tatami
        assert body["defining_attribute"] == mined[st]["defining_attribute"], st


def test_switching_type_strips_pre_v4_definers(tmp_path):
    proj, svg = _open(tmp_path, "old", FILL.format(a='inkstitch:auto_fill="False"'))
    r = _cli("params", "set", "--project", proj, "--id", "e", "--stitch-type", "contour_fill")
    assert r.exit_code == 0, r.output
    text = svg.read_text()
    assert "auto_fill" not in text and 'fill_method="contour_fill"' in text


@needs_binary
def test_legacy_fill_type_sews_legacy_not_tatami(tmp_path):
    tatami, _ = _plan_of(tmp_path, "tatami", FILL)
    legacy, text = _plan_of(tmp_path, "legacy", FILL, "--stitch-type", "legacy_fill")
    assert 'fill_method="legacy_fill"' in text and "auto_fill" not in text
    assert legacy != tatami
    # control: the engine's own legacy fill, written directly
    direct, _ = _plan_of(tmp_path, "direct", FILL, attrs='inkstitch:fill_method="legacy_fill"')
    assert legacy == direct


@needs_binary
def test_manual_stitch_type_sews_the_nodes(tmp_path):
    running, _ = _plan_of(tmp_path, "running", STROKE)
    manual, text = _plan_of(tmp_path, "manual", STROKE, "--stitch-type", "manual_stitch")
    assert 'stroke_method="manual_stitch"' in text
    assert manual != running
    # manual stitch puts a needle drop on each node and nowhere else
    nodes = {(5.0, 5.0), (35.0, 5.0), (35.0, 30.0)}
    assert set(manual) == nodes


@needs_binary
def test_cross_stitch_half_was_tatami(tmp_path):
    """Why the bootstrap type was removed: its fill_method sews tatami."""
    tatami, _ = _plan_of(tmp_path, "t", FILL)
    invented, _ = _plan_of(tmp_path, "i", FILL, attrs='inkstitch:fill_method="cross_stitch_half"')
    half, _ = _plan_of(tmp_path, "h", FILL, "--stitch-type", "cross_stitch",
                       "--cross-stitch-method", "half_cross")
    assert invented == tatami
    assert half != tatami


# ---- P1-37: bean_stitch -------------------------------------------------

def test_bean_definer_is_a_repeat_count_not_a_stroke_method():
    da = STITCH_TYPES["bean_stitch"]["defining_attribute"]
    assert da == {"name": "bean_stitch_repeats", "value": "1"}


def test_classify_reads_bean_from_the_repeats():
    from lxml import etree

    from cli_anything_inkstitch.svg.elements import classify

    def el(a):
        return etree.fromstring(STROKE.format(a=a).encode()).find(".//{*}path")
    assert classify(el("")) == "running_stitch"
    assert classify(el('inkstitch:bean_stitch_repeats="2"')) == "bean_stitch"
    assert classify(el('inkstitch:bean_stitch_repeats="0"')) == "running_stitch"
    assert classify(el('inkstitch:stroke_method="running_stitch" '
                       'inkstitch:bean_stitch_repeats="0 1"')) == "bean_stitch"
    # the old invented value, unbeaned, is what the engine sews: a running stitch
    assert classify(el('inkstitch:stroke_method="bean_stitch"')) == "running_stitch"


def test_set_type_keeps_existing_repeats_and_drops_the_invented_method(tmp_path):
    proj, svg = _open(tmp_path, "b", STROKE.format(
        a='inkstitch:stroke_method="bean_stitch" inkstitch:bean_stitch_repeats="2"'))
    r = _cli("params", "set", "--project", proj, "--id", "e", "--stitch-type", "bean_stitch")
    assert r.exit_code == 0, r.output
    text = svg.read_text()
    assert 'bean_stitch_repeats="2"' in text and "stroke_method" not in text


@needs_binary
def test_bean_stitch_type_beans(tmp_path):
    running, _ = _plan_of(tmp_path, "running", STROKE)
    bean, text = _plan_of(tmp_path, "bean", STROKE, "--stitch-type", "bean_stitch")
    assert 'bean_stitch_repeats="1"' in text and "stroke_method" not in text
    # control: the engine's own bean stitch, written directly
    direct, _ = _plan_of(tmp_path, "direct", STROKE, attrs='inkstitch:bean_stitch_repeats="1"')
    assert bean == direct
    # and it is not the plain running stitch the old stroke_method sewed
    assert bean != running and len(bean) > len(running)
    old, _ = _plan_of(tmp_path, "old", STROKE, attrs='inkstitch:stroke_method="bean_stitch"')
    assert old == running
