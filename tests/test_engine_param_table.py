"""P1-32: the engine's param types and defaults ship with the package.

Without a source checkout the CLI runs on the bootstrap schema, whose
hand-written types and defaults were wrong in places (CLAUDE.md rule 2):
auto_fill max_stitch_length_mm 3.0 where lib/elements/fill_stitch.py
FillStitch.max_stitch_length defaults to 4.0; cross_stitch fill_coverage a
float 1.0 where FillStitch.fill_coverage reads an int percent (default 50);
`ties` a boolean where the engine reads a dropdown index; guided_fill_strategy
labels where the engine stores an index. schema/engine_params.json carries the
mined read contract and bootstrap_schema() lets it win.
"""

from __future__ import annotations

import json
import pathlib

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.schema.bootstrap import (
    PARAM_TABLE_KEYS, PARAM_TABLE_PATH, STITCH_TYPES, bootstrap_schema, load_param_table)
from cli_anything_inkstitch.schema.validate import (
    range_warnings, ripple_skip_warning, validate_param)

ENGINE = pathlib.Path(__file__).parent.parent / "inkstitch"
needs_source = pytest.mark.skipif(not (ENGINE / "lib" / "elements").exists(),
                                  reason="inkstitch source checkout not present")


@needs_source
def test_shipped_table_matches_a_fresh_extraction():
    from cli_anything_inkstitch.schema.extract import extract_schema, param_table
    fresh = param_table(extract_schema(ENGINE))
    assert json.loads(PARAM_TABLE_PATH.read_text(encoding="utf-8")) == fresh, (
        "schema/engine_params.json is stale: run "
        "`schema extract --write-clamp-table` against the engine source")


@needs_source
def test_bootstrap_contract_equals_the_extracted_one():
    """Every bootstrap param reads exactly as the extracted schema says."""
    from cli_anything_inkstitch.schema.extract import extract_schema
    mined = extract_schema(ENGINE)["stitch_types"]
    boot = bootstrap_schema()["stitch_types"]
    checked = 0
    for st, body in boot.items():
        for name, spec in body["params"].items():
            got = mined[st]["params"].get(name)
            if got is None or name not in load_param_table()["stitch_types"].get(st, {}):
                continue
            for k in PARAM_TABLE_KEYS:
                assert spec.get(k) == got.get(k), (st, name, k)
            checked += 1
    assert checked > 80


def test_known_wrong_hand_values_are_corrected():
    s = bootstrap_schema()["stitch_types"]
    assert s["auto_fill"]["params"]["max_stitch_length_mm"]["default"] == 4.0
    assert s["running_stitch"]["params"]["running_stitch_length_mm"]["value_kind"] == "multi_float"
    cov = s["cross_stitch"]["params"]["fill_coverage"]
    assert (cov["type"], cov["default"]) == ("int", 50)
    assert s["auto_fill"]["params"]["ties"]["type"] == "dropdown"
    assert s["guided_fill"]["params"]["guided_fill_strategy"]["options"][:2] == [
        "Copy", "Parallel Offset"]
    assert bootstrap_schema()["source"]["engine_params_from"] == load_param_table()["inkstitch_version"]


def test_wrong_unit_and_label_values_are_refused_or_mapped():
    s = bootstrap_schema()["stitch_types"]
    with pytest.raises(UserError):
        validate_param(s["cross_stitch"], "fill_coverage", "0.5")   # int percent
    assert validate_param(s["cross_stitch"], "fill_coverage", "60") == "60"
    # the engine stores the dropdown index, not the label
    assert validate_param(s["guided_fill"], "guided_fill_strategy", "parallel_offset") == "1"
    assert validate_param(s["auto_fill"], "ties", "neither") == "3"


def test_merge_does_not_mutate_the_module_table():
    bootstrap_schema()
    for st in STITCH_TYPES.values():
        for spec in st["params"].values():
            assert "value_kind" not in spec


def test_missing_table_falls_back_to_hand_values(monkeypatch, tmp_path):
    import cli_anything_inkstitch.schema.bootstrap as b
    monkeypatch.setattr(b, "PARAM_TABLE_PATH", tmp_path / "absent.json")
    s = b.bootstrap_schema()
    assert "engine_params_from" not in s["source"]
    assert "value_kind" not in s["stitch_types"]["auto_fill"]["params"]["angle"]


def test_usual_range_warns_on_list_valued_params():
    # running_stitch_length_mm is declared a string but read as a float list;
    # range_warnings used to skip it because its declared type is not numeric
    st = bootstrap_schema()["stitch_types"]["running_stitch"]
    assert range_warnings(st, "running_stitch_length_mm", "0.3")
    assert not range_warnings(st, "running_stitch_length_mm", "2.5")


# ---- ripple skips (engine: lib/stitches/ripple_stitch.py _adjust_skip) ----

@pytest.mark.parametrize("attrs,warns", [
    ({"skip_start": "3"}, False),
    ({"skip_start": "10"}, True),                       # default line_count 10
    ({"skip_start": "5", "skip_end": "5"}, True),
    ({"skip_start": "-6", "skip_end": "4"}, True),      # engine reads abs()
    ({"skip_start": "5", "line_count": "20"}, False),
    ({"skip_start": "20", "min_line_dist_mm": "1"}, False),  # count from geometry
    ({}, False),
])
def test_ripple_skip_warning(attrs, warns):
    assert bool(ripple_skip_warning(attrs)) is warns


SVG = """<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"
  width="40mm" height="40mm" viewBox="0 0 40 40">
  <path id="e" d="M30,20 A10,10 0 1 1 10,20 A10,10 0 1 1 30,20 Z" fill="none"
    stroke="#000000" stroke-width="0.3" inkstitch:stroke_method="ripple_stitch"/>
</svg>"""


def test_params_set_warns_when_skips_will_be_dropped(tmp_path):
    svg = tmp_path / "d.svg"
    svg.write_text(SVG)
    proj = str(tmp_path / "d.json")
    run = lambda *a: CliRunner().invoke(root, ["--json", *a])  # noqa: E731
    assert run("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    ok = json.loads(run("params", "set", "--project", proj, "--id", "e",
                        "--skip-start", "4").stdout)
    assert "range_warnings" not in ok
    r = run("params", "set", "--project", proj, "--id", "e", "--skip-end", "6")
    assert r.exit_code == 0, r.output
    msgs = [w["message"] for w in json.loads(r.stdout)["range_warnings"]]
    assert any("_adjust_skip" in m for m in msgs)


@pytest.mark.skipif(__import__("cli_anything_inkstitch.binary", fromlist=["discover"]).discover() is None,
                    reason="Ink/Stitch binary not installed")
def test_engine_drops_both_skips_when_they_cover_every_line(tmp_path):
    from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks, stitch_plan_svg

    def plan(name, extra):
        svg = tmp_path / f"{name}.svg"
        svg.write_text(SVG.replace('inkstitch:stroke_method="ripple_stitch"',
                                   f'inkstitch:stroke_method="ripple_stitch" {extra}')
                       .replace("<path", '<metadata><inkstitch_svg_version>4'
                                '</inkstitch_svg_version></metadata><path', 1))
        proj = str(tmp_path / f"{name}.json")
        r = CliRunner().invoke(root, ["--json", "document", "open", "--project", proj,
                                      "--svg", str(svg)])
        assert r.exit_code == 0, r.output
        b = extract_stitch_blocks(stitch_plan_svg(proj))
        return [tuple(pt) for bl in b["blocks"] for p in bl["paths"]
                for pt in (p["points"] if isinstance(p, dict) else p)]

    full = plan("full", "")
    some = plan("some", 'inkstitch:skip_start="4"')
    covered = plan("covered", 'inkstitch:skip_start="5" inkstitch:skip_end="5"')
    assert len(some) < len(full)        # control: a skip below the count is honoured
    assert covered == full              # 5 + 5 >= 10 lines: both dropped


@needs_source
def test_bootstrap_knows_the_engines_default_fill_method():
    """Found in P2-8: without the mined default a bootstrap schema assumed
    "auto_fill", so the gate called wide_shape's explicit
    fill_method="tatami_fill" (3.3.0's default, lib/elements/fill_stitch.py
    FillStitch._fill_methods[0]) an ignored method and failed the design."""
    from cli_anything_inkstitch.schema.extract import extract_schema
    mined = extract_schema(ENGINE)["fill_method_default"]
    assert bootstrap_schema()["fill_method_default"] == mined
    assert load_param_table()["fill_method_default"] == mined
