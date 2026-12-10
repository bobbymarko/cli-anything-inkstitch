"""P1-20: the engine's clamps ship with the package.

A binary-only install has no ./inkstitch source, so it runs on the bootstrap
schema. Before P1-20 that schema knew none of the clamps P1-6b mines
(schema/extract.py _engine_clamps), and `params set` happily wrote values the
engine silently replaces — e.g. fill row_spacing_mm 0.05, sewn at 0.1
(lib/elements/fill_stitch.py FillStitch.row_spacing). The clamps are now
mined into schema/engine_clamps.json and merged into the bootstrap schema.

The behavioural proof that a mined bound IS the engine's clamp lives in
tests/test_param_ranges.py::TestClampIsReal; the first test here pins the
shipped table to that same extraction.
"""

from __future__ import annotations

import json
import pathlib

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.cli import root as main
from cli_anything_inkstitch.schema.bootstrap import (
    CLAMP_TABLE_PATH, STITCH_TYPES, bootstrap_schema, load_clamp_table)
from cli_anything_inkstitch.schema.cache import load_schema

ENGINE = pathlib.Path(__file__).parent.parent / "inkstitch"
needs_source = pytest.mark.skipif(not (ENGINE / "lib" / "elements").exists(),
                                  reason="inkstitch source checkout not present")


@needs_source
def test_shipped_table_matches_a_fresh_extraction():
    from cli_anything_inkstitch.schema.extract import clamp_table, extract_schema
    fresh = clamp_table(extract_schema(ENGINE))
    shipped = json.loads(CLAMP_TABLE_PATH.read_text())
    assert shipped == fresh, (
        "schema/engine_clamps.json is stale: run "
        "`schema extract --write-clamp-table` against the engine source")


def test_table_is_shipped_and_cited():
    table = load_clamp_table()
    assert table["inkstitch_version"]
    clamps = [c for per in table["stitch_types"].values() for c in per.values()]
    assert len(clamps) > 50
    for c in clamps:
        assert "engine_min" in c or "engine_max" in c
        assert c["engine_clamp_source"].startswith("lib/")


def test_bootstrap_schema_carries_the_clamps():
    s = bootstrap_schema()
    rs = s["stitch_types"]["auto_fill"]["params"]["row_spacing_mm"]
    assert rs["engine_min"] == 0.1
    assert "FillStitch.row_spacing" in rs["engine_clamp_source"]
    assert s["source"]["engine_clamps_from"] == load_clamp_table()["inkstitch_version"]


def test_every_clamp_on_a_bootstrap_param_is_applied():
    s = bootstrap_schema()["stitch_types"]
    for st, per in load_clamp_table()["stitch_types"].items():
        for name, clamp in per.items():
            params = (s.get(st) or {}).get("params") or {}
            if name in params:
                for k, v in clamp.items():
                    assert params[name][k] == v, (st, name, k)


def test_merge_does_not_mutate_the_module_table():
    bootstrap_schema()
    for st in STITCH_TYPES.values():
        for spec in (st.get("params") or {}).values():
            assert "engine_min" not in spec and "engine_max" not in spec


def test_missing_table_falls_back_to_no_clamps(monkeypatch, tmp_path):
    import cli_anything_inkstitch.schema.bootstrap as b
    monkeypatch.setattr(b, "CLAMP_TABLE_PATH", tmp_path / "absent.json")
    s = b.bootstrap_schema()
    assert "engine_min" not in s["stitch_types"]["auto_fill"]["params"]["row_spacing_mm"]
    assert "engine_clamps_from" not in s["source"]


# ---- CLI on the bootstrap schema (conftest isolates the cache: no extraction) ----

SVG = """<svg xmlns="http://www.w3.org/2000/svg"
     xmlns:inkstitch="http://inkstitch.org/namespace"
     width="40mm" height="40mm" viewBox="0 0 40 40">
  <path id="e" d="M5,5 L35,5 L35,35 L5,35 Z" fill="#ff0000"
        inkstitch:fill_method="auto_fill" {attrs}/>
</svg>
"""


def _project(tmp_path, attrs=""):
    svg = tmp_path / "d.svg"
    svg.write_text(SVG.format(attrs=attrs))
    proj = str(tmp_path / "d.inkstitch-cli.json")
    r = CliRunner().invoke(main, ["--json", "document", "open", "--project", proj,
                                  "--svg", str(svg)])
    assert r.exit_code == 0, r.output
    return proj, svg


def _cli(*args):
    return CliRunner().invoke(main, ["--json", *args])


def test_isolated_cache_really_is_bootstrap():
    assert load_schema()["source"]["kind"] == "bootstrap"


@pytest.mark.parametrize("value", ["0.05", "-1"])
def test_bootstrap_params_set_refuses_row_spacing_below_engine_min(tmp_path, value):
    proj, svg = _project(tmp_path)
    r = _cli("params", "set", "--project", proj, "--id", "e", "--row-spacing-mm", value)
    assert r.exit_code == 1, r.output
    assert "engine's minimum 0.1" in r.output
    assert "row_spacing_mm" not in svg.read_text()


def test_bootstrap_params_set_accepts_the_minimum(tmp_path):
    proj, svg = _project(tmp_path)
    r = _cli("params", "set", "--project", proj, "--id", "e", "--row-spacing-mm", "0.1")
    assert r.exit_code == 0, r.output
    assert 'row_spacing_mm="0.1"' in svg.read_text()


def test_bootstrap_validate_static_flags_clamped_value(tmp_path):
    proj, _ = _project(tmp_path, 'inkstitch:row_spacing_mm="0.05"')
    payload = json.loads(_cli("validate", "static", "--project", proj).stdout)
    hits = [i for i in payload["issues"] if i.get("param") == "row_spacing_mm"]
    assert hits and hits[0]["severity"] == "error"
    assert payload["ok"] is False


def test_fill_pull_comp_below_the_engine_min_is_refused(tmp_path):
    # Fill pull compensation is in the bootstrap schema since P3-4 (the cap
    # presets set it). The engine clamps negatives to 0
    # (lib/elements/fill_stitch.py FillStitch.pull_compensation_px), so a
    # negative value is refused rather than written. (Before P3-4 it was
    # refused as an unknown param.)
    proj, svg = _project(tmp_path)
    r = _cli("params", "set", "--project", proj, "--id", "e",
             "--pull-compensation-mm", "-0.5")
    assert r.exit_code != 0, r.output
    assert "pull_compensation_mm" not in svg.read_text()
    r = _cli("params", "set", "--project", proj, "--id", "e",
             "--pull-compensation-mm", "0.15")
    assert r.exit_code == 0, r.output
    assert 'pull_compensation_mm="0.15"' in svg.read_text()
