"""P6-1 font batch: one file per name, each fitted to a size box.

The lettering is the engine's Batch Lettering (lib/extensions/batch_lettering.py),
which takes one scale for the whole batch; embroidery/batch.py measures each
name and renders it at its own scale.
"""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import batch as bl

META = {"name": "Fake", "dir": "/x", "size": 20, "min_scale": 0.5, "max_scale": 1.3}


class TestNames:
    def test_text_one_per_line(self, tmp_path):
        p = tmp_path / "n.txt"
        p.write_text("﻿BO\n\n  Jo Ann  \nALEXANDER\n", encoding="utf-8")
        assert bl.read_names(p) == ["BO", "Jo Ann", "ALEXANDER"]

    def test_csv_column(self, tmp_path):
        p = tmp_path / "n.csv"
        p.write_text("id,name\n1,Ana\n2,\n3,\"Smith, J\"\n", encoding="utf-8")
        assert bl.read_names(p) == ["1", "2", "3"]               # first column by default
        assert bl.read_names(p, "name") == ["Ana", "Smith, J"]
        with pytest.raises(ValueError):
            bl.read_names(p, "nope")

    def test_slug_and_clamp(self):
        assert bl.slug("Jo Ann-Smith!") == "Jo_Ann_Smith"
        assert bl.clamp_pct(10, META) == 50 and bl.clamp_pct(500, META) == 130
        assert bl.clamp_pct(77, META) == 77


class FakeEngine:
    """Width proportional to scale plus a fixed 0.4 mm (pull compensation is
    physical mm), height 20 mm at 100 %."""

    def __init__(self, widths_at_100):
        self.w = widths_at_100
        self.calls = []

    def run(self, binary, texts, font_name, pct, formats, align, trim):
        self.calls.append((tuple(texts), pct))
        return {i: {f: json.dumps([t, pct]).encode() for f in formats} for i, t in enumerate(texts)}

    def extents(self, data, ext):
        t, pct = json.loads(data)
        return {"width_mm": self.w[t] * pct / 100 + 0.4, "height_mm": 20 * pct / 100, "stitches": 1}


@pytest.fixture
def fake(monkeypatch):
    eng = FakeEngine({"BO": 40.0, "ALEXANDER": 180.0, "Jo": 50.0})
    monkeypatch.setattr(bl, "run_engine", eng.run)
    monkeypatch.setattr(bl, "extents_mm", eng.extents)
    return eng


class TestFit:
    def test_each_name_gets_its_own_scale(self, fake):
        rows = bl.batch("bin", ["BO", "ALEXANDER"], META, max_w=100, max_h=20,
                        formats=["dst", "pes"])
        by = {r["name"]: r for r in rows}
        assert by["BO"]["scale_pct"] == 100                       # height-bound
        assert by["ALEXANDER"]["scale_pct"] == 55                 # width-bound
        assert all(r["fits"] for r in rows)
        assert set(by["BO"]["files"]) == {"dst", "pes"}

    def test_steps_down_when_pull_comp_makes_it_over(self, fake):
        # measured 180.4 mm at 100 %: 99.3 mm box -> 55 %, which sews 99.4 mm (the
        # 0.4 mm doesn't scale), so one step down to 54 %
        rows = bl.batch("bin", ["ALEXANDER"], META, max_w=99.3, max_h=None, formats=["dst"])
        assert rows[0]["scale_pct"] == 54 and rows[0]["fits"]
        assert [pct for _t, pct in fake.calls] == [100, 55, 54]

    def test_below_the_font_minimum_is_reported_not_shrunk(self, fake):
        rows = bl.batch("bin", ["ALEXANDER"], META, max_w=50, max_h=None, formats=["dst"])
        r = rows[0]
        assert r["scale_pct"] == 50 and not r["fits"]
        assert "below the font's minimum 50 %" in r["warning"]

    def test_names_sharing_a_scale_share_a_call(self, fake):
        bl.batch("bin", ["Jo", "Jo"], META, max_w=None, max_h=20, formats=["dst"])
        assert fake.calls[1] == (("Jo", "Jo"), 100)

    def test_needs_a_box(self, fake):
        with pytest.raises(ValueError):
            bl.batch("bin", ["Jo"], META, max_w=None, max_h=None, formats=["dst"])


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngine:
    def test_every_name_fits_where_one_scale_would_not(self, tmp_path):
        """Differential: the engine's own single scale (100 %) sews ALEXANDER
        over a 100 mm box; fitted per name, both names sew inside it, and the
        long name gets the smaller scale."""
        names = tmp_path / "names.txt"
        names.write_text("BO\nALEXANDER\n", encoding="utf-8")
        binary = discover()
        meta = bl.font_meta(bl_font_dir(binary))
        one = bl.run_engine(binary, ["ALEXANDER"], meta["name"], 100, ["dst"], "center", "off")
        assert bl.extents_mm(one[0]["dst"], "dst")["width_mm"] > 100           # control
        out = tmp_path / "out"
        res = CliRunner().invoke(root, ["--json", "font", "batch", "--font", "barstitch_bold",
                                        "--names", str(names), "--max-width-mm", "100",
                                        "--max-height-mm", "20", "--out-dir", str(out),
                                        "--formats", "dst,svg"])
        assert res.exit_code == 0, res.output
        d = json.loads(res.output)
        assert d["all_fit"]
        by = {r["name"]: r for r in d["names"]}
        assert by["ALEXANDER"]["scale_pct"] < by["BO"]["scale_pct"]
        for r in d["names"]:
            assert r["width_mm"] <= 100.05 and r["height_mm"] <= 20.05
            assert sorted(p.rsplit(".", 1)[1] for p in r["files"]) == ["dst", "svg"]
        # the files on disk are the measured ones
        got = bl.extents_mm((out / "002-ALEXANDER.dst").read_bytes(), "dst")
        assert got["width_mm"] == by["ALEXANDER"]["width_mm"]

    def test_suggests_a_font_that_fits_when_the_name_cannot(self, tmp_path):
        """P6-2 differential: in a 50 mm box ALEXANDER would need ~27 % of
        Barstitch Bold (range 50-130 %), so it sews over the box at the font's
        minimum; the suggested font, measured by the engine, sews inside it.
        A character the font lacks is flagged (the engine sews its default
        glyph silently)."""
        names = tmp_path / "names.txt"
        names.write_text("ALEXANDER\nBO~\n", encoding="utf-8")
        res = CliRunner().invoke(root, ["--json", "font", "batch", "--font", "barstitch_bold",
                                        "--names", str(names), "--max-width-mm", "50",
                                        "--max-height-mm", "20", "--out-dir",
                                        str(tmp_path / "out"), "--suggest", "2"])
        assert res.exit_code == 0, res.output
        by = {r["name"]: r for r in json.loads(res.output)["names"]}
        alex = by["ALEXANDER"]
        assert not alex["fits"] and alex["width_mm"] > 50 and alex["scale_pct"] == 50   # control
        top = alex["suggestions"][0]
        assert top["font"] != "barstitch_bold"
        assert top["verified"]["fits"] and top["verified"]["width_mm"] <= 50.05
        bo = by["BO~"]
        assert bo["missing_glyphs"] == ["~"] and not bo["fits"]


def bl_font_dir(binary):
    from cli_anything_inkstitch.embroidery.lettering import resolve_font
    return resolve_font("barstitch_bold", binary)
