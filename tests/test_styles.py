"""P6-4: named styles (embroidery/styles.py, `params save-style` / `apply-style`)."""

from __future__ import annotations

import json
import pathlib

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
# two satins, two fills (different angles), one running stitch
BODY = (
    '<path id="s1" d="M10,10 L50,10 M10,14 L50,14" fill="none" stroke="#000" '
    'stroke-width="0.3" inkstitch:satin_column="True"/>'
    '<path id="s2" d="M10,40 L50,40 M10,44 L50,44" fill="none" stroke="#000" '
    'stroke-width="0.3" inkstitch:satin_column="True"/>'
    '<path id="f1" d="M10,20 L50,20 L50,35 L10,35 Z" fill="#f00"/>'
    '<path id="f2" d="M55,20 L75,20 L75,35 L55,35 Z" fill="#00f"/>'
    '<path id="r1" d="M10,50 L70,50" fill="none" stroke="#0a0" stroke-width="0.2"/>'
)


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    # conftest isolates the schema cache (bootstrap fallback); styles are
    # validated against the mined schema, so extract the real one
    src = pathlib.Path(__file__).parent.parent / "inkstitch"
    if not (src / "lib" / "elements").exists():
        pytest.skip("inkstitch source checkout not present")
    from cli_anything_inkstitch.schema.extract import extract_schema, write_cache
    write_cache(extract_schema(src))


def _cli(*a):
    r = CliRunner().invoke(root, ["--json", *a])
    return r


def _ok(*a):
    r = _cli(*a)
    assert r.exit_code == 0, r.output
    return json.loads(r.output)


def _project(tmp_path, name="d", body=BODY):
    svg = tmp_path / f"{name}.svg"
    svg.write_text(f'<svg {NS} width="80mm" height="60mm" viewBox="0 0 80 60">{V4}{body}</svg>')
    proj = str(tmp_path / f"{name}.json")
    _ok("document", "open", "--project", proj, "--svg", str(svg))
    return proj, svg


def _attrs(svg, i):
    e = next(x for x in etree.parse(str(svg)).getroot().iter() if x.get("id") == i)
    return {etree.QName(k).localname: v for k, v in e.attrib.items() if "inkstitch" in k}


def _house_look(proj):
    _ok("params", "set", "--project", proj, "--ids", "s1,s2",
        "--pull_compensation_mm", "0.35", "--zigzag_spacing_mm", "0.5",
        "--contour_underlay", "True")
    _ok("params", "set", "--project", proj, "--id", "f1", "--angle", "30",
        "--row_spacing_mm", "0.3", "--fill_underlay", "False")
    _ok("params", "set", "--project", proj, "--id", "f2", "--angle", "120",
        "--row_spacing_mm", "0.3", "--fill_underlay", "False")


def test_builtin_styles_resolve_against_the_mined_schema():
    from cli_anything_inkstitch.embroidery import styles as sty
    from cli_anything_inkstitch.schema.cache import load_schema
    schema = load_schema()
    files = sorted(sty.BUILTIN_STYLE_DIR.glob("*.json"))
    assert {f.stem for f in files} >= {"cap-structured", "cap-unstructured", "cap-beanie"}
    for f in files:
        resolved = sty.resolve(json.loads(f.read_text()), schema)
        assert set(resolved) == {"satin_column", "auto_fill"}, f


def test_save_captures_shared_params_and_reports_the_shape_specific_ones(tmp_path):
    proj, _ = _project(tmp_path)
    _house_look(proj)
    out = _ok("params", "save-style", "--project", proj, "--name", "House Look")
    st = out["stitch_types"]
    assert st["satin_column"] == {"contour_underlay": "True",
                                  "pull_compensation_mm": "0.35",
                                  "zigzag_spacing_mm": "0.5"}
    assert st["auto_fill"] == {"fill_underlay": "False", "row_spacing_mm": "0.3"}
    # the angle differs per fill: shape-specific, left out and reported
    assert [v["param"] for v in out["varies"]] == ["angle"]
    # never the type-defining attribute
    assert "satin_column" not in st["satin_column"]
    assert pathlib.Path(out["path"]).name == "house-look.json"
    # same name again needs --force
    assert _cli("params", "save-style", "--project", proj, "--name", "House Look").exit_code != 0
    _ok("params", "save-style", "--project", proj, "--name", "House Look", "--force")


def test_apply_styles_each_element_by_its_own_type_and_undoes_in_one_step(tmp_path):
    src, _ = _project(tmp_path, "src")
    _house_look(src)
    _ok("params", "save-style", "--project", src, "--name", "house")
    proj, svg = _project(tmp_path, "dst")
    before = {i: _attrs(svg, i) for i in ("s1", "s2", "f1", "f2", "r1")}

    dry = _ok("params", "apply-style", "--project", proj, "--style", "house", "--dry-run")
    assert len(dry["changed"]) == 4
    assert {i: _attrs(svg, i) for i in before} == before

    out = _ok("params", "apply-style", "--project", proj, "--style", "house")
    assert {c["id"] for c in out["changed"]} == {"s1", "s2", "f1", "f2"}
    assert out["untouched"] == {"running_stitch": ["r1"]}
    assert _attrs(svg, "s2")["pull_compensation_mm"] == "0.35"
    assert _attrs(svg, "f1")["row_spacing_mm"] == "0.3"
    assert "angle" not in _attrs(svg, "f1")
    assert _attrs(svg, "r1") == before["r1"]
    # types unchanged
    ids = {e["id"]: e["stitch_type"] for e in _ok("element", "list", "--project", proj)["elements"]}
    assert ids["s1"] == "satin_column" and ids["f1"] == "auto_fill"

    _ok("session", "undo", "--project", proj)
    assert {i: _attrs(svg, i) for i in before} == before


def test_apply_to_selected_ids_only(tmp_path):
    proj, svg = _project(tmp_path)
    _ok("params", "apply-style", "--project", proj, "--style", "cap-structured", "--ids", "s1")
    assert _attrs(svg, "s1")["zigzag_underlay"] == "True"
    assert "zigzag_underlay" not in _attrs(svg, "s2")
    assert _cli("params", "apply-style", "--project", proj, "--style", "cap-structured",
                "--ids", "nope").exit_code != 0


def test_a_hand_edited_style_cannot_retype_or_smuggle_unknown_params(tmp_path):
    proj, svg = _project(tmp_path)
    d = tmp_path / "cfg" / "cli-anything-inkstitch" / "styles"
    d.mkdir(parents=True)
    (d / "bad.json").write_text(json.dumps(
        {"name": "bad", "stitch_types": {"running_stitch": {"stroke_method": "ripple_stitch"}}}))
    r = _cli("params", "apply-style", "--project", proj, "--style", "bad")
    assert r.exit_code != 0 and "defines a stitch type" in r.output
    (d / "typo.json").write_text(json.dumps(
        {"name": "typo", "stitch_types": {"satin_column": {"pull_comp_mm": "0.3"}}}))
    r = _cli("params", "apply-style", "--project", proj, "--style", "typo")
    assert r.exit_code != 0 and "unknown param" in r.output
    assert "pull_comp_mm" not in _attrs(svg, "s1")


def test_list_show_delete_and_brand_link(tmp_path):
    proj, _ = _project(tmp_path)
    _house_look(proj)
    _ok("brand", "create", "--name", "Summit Outfitters", "--thread", "Navy=#1b2a4a@1743")
    _ok("params", "save-style", "--project", proj, "--name", "summit", "--brand",
        "Summit Outfitters", "--description", "crisp satins")
    rows = {r["slug"]: r for r in _ok("params", "list-styles")["styles"]}
    assert rows["summit"]["brand"] == "Summit Outfitters"
    assert rows["cap-beanie"]["builtin"] is True
    assert [r["slug"] for r in _ok("params", "list-styles", "--brand", "summit outfitters")
            ["styles"]] == ["summit"]
    shown = _ok("params", "show-style", "--style", "cap-structured")
    assert shown["resolved"]["satin_column"]["pull_compensation_mm"] == "0.25"
    _ok("params", "delete-style", "--style", "summit")
    assert _cli("params", "delete-style", "--style", "cap-beanie").exit_code != 0
    assert _cli("params", "save-style", "--project", proj, "--name", "x",
                "--brand", "nobody").exit_code != 0


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_a_style_reaches_the_engine_exactly_as_hand_set_params(tmp_path):
    """Differential proof (CLAUDE.md rule 3): a design styled from a saved
    style sews the same plan as the design the style was learned from, and a
    different plan from the unstyled design."""
    from cli_anything_inkstitch.artifact.design_model import (
        extract_stitch_blocks,
        stitch_plan_svg,
    )

    body = BODY.replace('d="M10,20 L50,20 L50,35 L10,35 Z"',
                        'd="M10,20 L50,20 L50,35 L10,35 Z" inkstitch:angle="30"').replace(
        'd="M55,20 L75,20 L75,35 L55,35 Z"', 'd="M55,20 L75,20 L75,35 L55,35 Z" '
        'inkstitch:angle="120"')
    hand, _ = _project(tmp_path, "hand", body)
    _house_look(hand)
    _ok("params", "save-style", "--project", hand, "--name", "house")
    plain, _ = _project(tmp_path, "plain", body)
    styled, _ = _project(tmp_path, "styled", body)
    _ok("params", "apply-style", "--project", styled, "--style", "house")

    def plan(p):
        blocks = extract_stitch_blocks(stitch_plan_svg(p))["blocks"]
        return [tuple((round(x, 2), round(y, 2)) for path in b["paths"] for x, y in path)
                for b in blocks]

    assert plan(styled) == plan(hand)
    assert plan(styled) != plan(plain)
