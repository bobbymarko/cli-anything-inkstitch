"""P3-4: built-in cap presets and `params apply-preset --preset cap`."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root

PRESETS = Path(__file__).parent.parent / "src" / "cli_anything_inkstitch" / "presets"
NS = ('xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"')
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
SATIN = ('<path id="s" d="M10,10 L50,10 M10,14 L50,14" fill="none" stroke="#000" '
         'stroke-width="0.3" inkstitch:satin_column="True"/>')
FILL = '<path id="f" d="M10,20 L50,20 L50,35 L10,35 Z" fill="#f00"/>'


@pytest.fixture(autouse=True)
def _no_user_presets(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _project(tmp_path, name="d"):
    svg = tmp_path / f"{name}.svg"
    svg.write_text(f'<svg {NS} width="60mm" height="40mm" viewBox="0 0 60 40">{V4}{SATIN}{FILL}</svg>')
    proj = str(tmp_path / f"{name}.json")
    assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    return proj, svg


def _attrs(svg, i):
    from lxml import etree
    e = next(x for x in etree.parse(str(svg)).getroot().iter() if x.get("id") == i)
    return {k.split("}")[1]: v for k, v in e.attrib.items() if "inkstitch" in k}


def test_every_builtin_preset_validates_against_the_schema():
    from cli_anything_inkstitch.schema.cache import load_schema
    from cli_anything_inkstitch.schema.validate import validate_param
    schema = load_schema()["stitch_types"]
    files = sorted(PRESETS.glob("*.json"))
    assert len(files) >= 6
    for f in files:
        d = json.loads(f.read_text())
        st = schema[d["stitch_type"]]
        for k, v in d["params"].items():
            validate_param(st, k, v)             # raises on an unknown name or bad value
        assert d["why"] and d["sources"]


def test_builtins_are_listed(tmp_path):
    r = _cli("params", "list-presets")
    names = {p["name"]: p for p in json.loads(r.output)["presets"]}
    assert names["cap-structured-satin"]["builtin"] is True


def test_cap_preset_follows_context_and_element(tmp_path):
    proj, svg = _project(tmp_path)
    assert _cli("params", "apply-preset", "--project", proj, "--id", "s",
                "--preset", "cap").exit_code != 0          # no cap style yet
    _cli("document", "set-context", "--project", proj, "--cap-style", "trucker")
    r = _cli("params", "apply-preset", "--project", proj, "--id", "s", "--preset", "cap")
    assert r.exit_code == 0, r.output
    assert json.loads(r.output)["preset"] == "cap-structured-satin"   # trucker = structured
    a = _attrs(svg, "s")
    assert a["zigzag_underlay"] == "True" and a["pull_compensation_mm"] == "0.25"
    r = _cli("params", "apply-preset", "--project", proj, "--id", "f", "--preset", "cap")
    assert json.loads(r.output)["preset"] == "cap-structured-fill"
    assert _attrs(svg, "f")["fill_underlay_angle"] == "45 -45"


def test_user_preset_of_the_same_name_wins(tmp_path):
    d = tmp_path / "cfg" / "cli-anything-inkstitch" / "presets"
    d.mkdir(parents=True)
    (d / "cap-structured-satin.json").write_text(json.dumps(
        {"name": "cap-structured-satin", "stitch_type": "satin_column",
         "params": {"pull_compensation_mm": "0.4"}}))
    proj, svg = _project(tmp_path)
    _cli("document", "set-context", "--project", proj, "--cap-style", "structured")
    _cli("params", "apply-preset", "--project", proj, "--id", "s", "--preset", "cap")
    assert _attrs(svg, "s")["pull_compensation_mm"] == "0.4"


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
@pytest.mark.parametrize("elem", ["s", "f"])
def test_structured_preset_changes_the_plan(tmp_path, elem):
    """Differential: the preset's params must reach the engine's plan."""
    from cli_anything_inkstitch.engine_output import decode_machine_file

    def sew(proj, name):
        out = tmp_path / f"{name}.pes"
        assert _cli("export", "file", "--project", proj, "--format", "pes", "--out", str(out),
                    "--no-engine-check").exit_code == 0
        return decode_machine_file(str(out))

    plain, _ = _project(tmp_path, "plain")
    capped, _ = _project(tmp_path, "capped")
    _cli("document", "set-context", "--project", capped, "--cap-style", "structured")
    assert _cli("params", "apply-preset", "--project", capped, "--id", elem,
                "--preset", "cap").exit_code == 0
    a, b = sew(plain, "plain"), sew(capped, "capped")
    assert b["stitches"] > a["stitches"]                 # more underlay
    # pull comp grows the shape along its stitches. Measured: satin top edge
    # +0.2 mm (25.0 -> 25.2); fill rows +0.3 mm per end (40.0 -> 40.6: the
    # 0.15 mm plus the ~0.13 mm row rebuild the digitization skill describes)
    if elem == "s":
        assert b["bounding_box"]["height_mm"] > a["bounding_box"]["height_mm"]
    else:
        assert b["bounding_box"]["width_mm"] - a["bounding_box"]["width_mm"] > 0.4


def test_cap_preset_on_a_tatami_fill_element(tmp_path):
    """classify reports fill_method="tatami_fill" (3.3.0's default) by name;
    --preset cap must treat it as the fill it is (found running P3-6)."""
    proj, svg = _project(tmp_path)
    from lxml import etree
    tree = etree.parse(str(svg))
    f = next(x for x in tree.getroot().iter() if x.get("id") == "f")
    f.set("{http://inkstitch.org/namespace}fill_method", "tatami_fill")
    tree.write(str(svg))
    assert _cli("document", "open", "--project", proj, "--svg", str(svg), "--force").exit_code == 0
    _cli("document", "set-context", "--project", proj, "--cap-style", "structured")
    r = _cli("params", "apply-preset", "--project", proj, "--id", "f", "--preset", "cap")
    assert r.exit_code == 0, r.output
    assert json.loads(r.output)["preset"] == "cap-structured-fill"
    assert _attrs(svg, "f")["fill_method"] == "tatami_fill"
