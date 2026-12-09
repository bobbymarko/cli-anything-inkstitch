"""Reference designs (ROADMAP P0-2, tools/reference_designs.py).

The fixtures are the fixed inputs every later task measures against, so these
tests pin what they are (px-unit documents carrying the params each one is
meant to exercise) and that the measurement reads files correctly.
"""
from __future__ import annotations

import json

import pytest
from lxml import etree

import tools_path  # noqa: F401  (puts tools/ on sys.path)
import reference_designs as rd
from cli_anything_inkstitch.binary import discover

INK = "{http://inkstitch.org/namespace}"


def _load(name):
    return etree.parse(str(rd.FIXTURES / f"{name}.svg")).getroot()


def _params(root, id_):
    el = root.find(f".//*[@id='{id_}']")
    assert el is not None, f"missing element {id_}"
    return {k[len(INK):]: v for k, v in el.attrib.items() if k.startswith(INK)}


@pytest.mark.parametrize("name", list(rd.DESIGNS))
def test_fixture_exists_and_is_px_unit(name):
    # CLAUDE.md rule 5: px-unit documents keep the engine's correction transform identity.
    root = _load(name)
    w, h = float(root.get("width")), float(root.get("height"))
    vb = [float(v) for v in root.get("viewBox").split()]
    assert vb == pytest.approx([0, 0, w, h])


def test_every_design_carries_the_params_it_exists_to_test():
    logo = _load("cap_logo")
    assert _params(logo, "logo_fill")["fill_method"] == "tatami_fill"
    assert _params(logo, "logo_border")["satin_column"] == "True"
    # text-to-satin output: several satin columns besides the border
    satins = [e for e in logo.iter() if e.get(f"{INK}satin_column") == "True"]
    assert len(satins) > 4

    lettering = _load("small_lettering")
    assert sum(1 for e in lettering.iter() if e.get(f"{INK}satin_column") == "True") > 10

    patch = _load("round_patch")
    assert _params(patch, "patch_border")["satin_column"] == "True"
    assert _params(patch, "patch_fill")["fill_method"] == "tatami_fill"

    wide = _load("wide_shape")
    assert "max_stitch_length_mm" not in _params(wide, "wide_satin")
    assert float(_params(wide, "wide_split")["max_stitch_length_mm"]) == 7.0
    assert float(_params(wide, "wide_split")["zigzag_underlay_max_stitch_length_mm"]) == 7.0
    assert _params(wide, "wide_fill")["fill_method"] == "tatami_fill"

    curves = _load("tight_curves")
    assert _params(curves, "snake_satin")["satin_column"] == "True"
    assert _params(curves, "rose_fill")["fill_method"] == "tatami_fill"


def test_satin_geometry_has_two_rails_and_enough_rungs():
    # Engine reads rails/rungs from subpaths (lib/elements/satin_column.py
    # rail_indices); >= 3 rungs keeps it out of the ambiguous '#' case.
    d = rd.satin_d(rd._band(20, 10, 40, 4), 14 * rd.MM, 5)
    subpaths = d.count("M ")
    assert subpaths >= 2 + 3


def test_decode_against_a_known_pattern(tmp_path):
    """Control for the measurement itself (CLAUDE.md 4a): one 14 mm stitch.

    CSV keeps it whole; DST caps stitches at ~12.1 mm and encodes it as a
    jump + stitch, so DST jump/longest counts are not the engine's plan.
    """
    import pyembroidery as pe
    pat = pe.EmbPattern()
    pat.add_thread("#ff0000")
    pat.add_stitch_absolute(pe.STITCH, 0, 0)
    pat.add_stitch_absolute(pe.STITCH, 140, 0)     # 14 mm (file units 0.1 mm)
    pat.add_stitch_absolute(pe.STITCH, 140, 20)    # 2 mm
    pat.add_command(pe.TRIM)
    pat.add_stitch_absolute(pe.JUMP, 140, 60)
    pat.add_stitch_absolute(pe.STITCH, 140, 60)
    pat.add_stitch_absolute(pe.STITCH, 150, 60)
    pat.add_command(pe.END)
    csv, dst = tmp_path / "t.csv", tmp_path / "t.dst"
    pe.write(pat, str(csv))
    pe.write(pat, str(dst))

    plan = rd.decode(csv)
    assert plan["longest_stitch_mm"] == pytest.approx(14.0)
    assert plan["trims"] == 1
    assert plan["width_mm"] == pytest.approx(15.0)

    machine = rd.decode(dst)
    assert machine["longest_stitch_mm"] < 12.2      # the 14 mm stitch was split
    assert machine["jumps"] > plan["jumps"]


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_render_wide_shape_split_satin_is_read_by_the_engine(tmp_path):
    """Behavioral proof (CLAUDE.md rule 3): the engine reads the split param.

    Same 14 mm band; plain satin sews ~14 mm stitches, max_stitch_length_mm=7
    must cap them. Rendered one element at a time from the CSV plan.
    """
    rd.render(["wide_shape"], tmp_path)
    stats = json.loads((tmp_path / "wide_shape" / "stats.json").read_text())
    assert stats["plan"]["stitches"] > 1000
    assert stats["plan"]["longest_stitch_mm"] == pytest.approx(14.0, abs=0.5)
    assert stats["plan"]["color_changes"] == 2
    for f in ("wide_shape.dst", "wide_shape.csv", "wide_shape.plan.svg", "wide_shape.sim.png"):
        assert (tmp_path / "wide_shape" / f).stat().st_size > 0

    proj = tmp_path / "wide_shape" / "wide_shape.json"
    longest = {}
    for id_ in ("wide_satin", "wide_split"):
        out = tmp_path / f"{id_}.csv"
        rd.cli("export", "file", "--project", str(proj), "--format", "csv", "--out", str(out), "--id", id_)
        longest[id_] = rd.decode(out)["longest_stitch_mm"]
    assert longest["wide_satin"] > 13.0
    assert longest["wide_split"] <= 7.5
