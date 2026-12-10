"""P6-2 font range warnings and better-fitting font suggestions.

embroidery/font_fit.py estimates a name's width from font.json (and the font
SVG where font.json gives no advance), mirroring lib/lettering/font.py; the
engine test holds the estimate to the decoded file.
"""

from __future__ import annotations

import lzma

import pytest

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.embroidery import font_fit as ff

PX = ff.PX_PER_MM


def meta(**kw):
    m = {"_id": "f", "_dir": "/nonexistent", "name": "F", "size": 10, "min_scale": 0.5,
         "max_scale": 2.0, "units_per_em": 100, "horiz_adv_x_default": 10 * PX,
         "horiz_adv_x_space": 5 * PX, "glyphs": list("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz")}
    m.update(kw)
    return m


class TestEstimate:
    def test_advances_default_space_and_scale(self):
        m = meta(horiz_adv_x={"A": 20 * PX})
        assert ff.estimate_mm(m, "AB") == pytest.approx((30, 10))
        assert ff.estimate_mm(m, "A B") == pytest.approx((35, 10))
        assert ff.estimate_mm(m, "AB", 0.5) == pytest.approx((15, 5))

    def test_engine_space_default_is_20px(self):
        # lib/lettering/font.py: word_spacing = font_metadata('horiz_adv_x_space', 20)
        m = meta(horiz_adv_x_space=None)
        assert ff.estimate_mm(m, "A A")[0] == pytest.approx(20 + 20 / PX)

    def test_kerning_new_and_legacy_keys(self):
        assert ff.estimate_mm(meta(kerning_pairs={"A B": 2 * PX}), "AB")[0] == pytest.approx(18)
        assert ff.estimate_mm(meta(kerning_pairs={"AB": 3 * PX}), "AB")[0] == pytest.approx(17)
        # the new key wins over the legacy one
        k = {"A B": 2 * PX, "AB": 3 * PX}
        assert ff.estimate_mm(meta(kerning_pairs=k), "AB")[0] == pytest.approx(18)
        # a space breaks the pair
        assert ff.estimate_mm(meta(kerning_pairs={"A B": 2 * PX}), "A B")[0] == pytest.approx(25)

    def test_letter_case_forced(self):
        m = meta(letter_case="upper", horiz_adv_x={"A": 30 * PX})
        assert ff.estimate_mm(m, "a")[0] == pytest.approx(30)
        assert ff.cased(meta(letter_case="lower"), "Jo") == "jo"
        assert ff.cased(meta(letter_case=""), "Jo") == "Jo"

    def test_missing_glyphs(self):
        m = meta(glyphs=list("ABC"))
        assert ff.missing_glyphs(m, "A Bé!") == ["!", "é"]
        assert ff.missing_glyphs(meta(glyphs=list("AB"), letter_case="upper"), "ab") == []

    def test_svg_right_edge_when_no_advance(self, tmp_path):
        # Bluenesia's case: no horiz_adv_x, no default; mm viewBox (2 in = 50.8 units)
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" '
               'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
               'width="2in" height="2in" viewBox="0 0 50.8 50.8">'
               '<g inkscape:label="GlyphLayer-A"><path d="M 1,0 L 6,10"/>'
               '<path d="M 0,0 L 99,0" inkscape:connection-end="#x"/></g>'
               '<g inkscape:label="GlyphLayer-B" transform="scale(2)"><path d="M 0,0 L 9,0"/></g>'
               '</svg>')
        (tmp_path / "ltr.svg.xz").write_bytes(lzma.compress(svg.encode()))
        m = meta(_dir=str(tmp_path), horiz_adv_x_default=None)
        edges = ff.glyph_right_edges(m)
        assert edges == {"A": pytest.approx(6 * PX)}        # connector skipped, B (transform) left out
        assert ff.estimate_mm(m, "A")[0] == pytest.approx(6)
        assert ff.estimate_mm(m, "B")[0] == pytest.approx(50 / PX)   # units_per_em / 2 fallback


class TestCheckAndSuggest:
    def test_limited_by(self):
        m = meta()                                           # 10 mm per letter, 10 mm tall
        assert ff.check(m, "ABCD", 30, None)["limited_by"] == "box"
        assert ff.check(m, "ABCDEFGHIJ", 30, None)["limited_by"] == "font_min"   # needs 30 %
        c = ff.check(m, "AB", 100, 100)
        assert c["limited_by"] == "font_max" and c["scale"] == 2.0

    def test_suggest_excludes_and_ranks(self):
        like = meta(_id="like", keywords=["script", "satin"], min_scale=0.9)
        fonts = [
            like,
            meta(_id="narrow_block", keywords=["block"], horiz_adv_x_default=5 * PX),
            meta(_id="narrow_script", keywords=["script"], horiz_adv_x_default=5 * PX),
            meta(_id="tall_script", keywords=["script", "satin"], horiz_adv_x_default=5 * PX,
                 size=20),
            meta(_id="applique", keywords=["script", "applique"], horiz_adv_x_default=5 * PX),
            meta(_id="no_glyphs", keywords=["script", "satin"], glyphs=list("XYZ")),
            meta(_id="too_wide", keywords=["script", "satin"], horiz_adv_x_default=40 * PX),
        ]
        got = [s["font"] for s in ff.suggest(fonts, "ABCDEFGH", 50, 12, like=like, count=10)]
        assert "like" not in got and "applique" not in got and "no_glyphs" not in got
        assert "too_wide" not in got                          # would need 16 %, min 50 %
        assert got == ["tall_script", "narrow_script", "narrow_block"]

    def test_width_margin(self):
        # needs exactly 50 % (the minimum) on the estimate: offered only if the
        # estimate may be WIDTH_MARGIN narrow and still fit
        like = meta(_id="like")
        m = meta(_id="edge", horiz_adv_x_default=20 * PX)   # 4 letters = 80 mm at 100 %
        assert ff.check(m, "ABCD", 40, None)["limited_by"] == "box"
        assert ff.suggest([m], "ABCD", 40, None, like=like) == []
        assert [s["font"] for s in ff.suggest([m], "ABCD", 40 * ff.WIDTH_MARGIN, None,
                                              like=like)] == ["edge"]


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestAgainstEngine:
    """The estimate against the decoded Batch Lettering file at 100 %, on a font
    with an advance table (Barstitch Bold) and one without (Bluenesia Satin:
    advances from the mm-viewBox SVG). Control: the same files measured for
    two different names must differ by about the estimated difference."""

    @pytest.mark.parametrize("font_id", ["barstitch_bold", "bluenesia_satin"])
    def test_estimate_close_and_on_the_wide_side(self, font_id):
        from cli_anything_inkstitch.embroidery import batch as bl
        b = discover()
        b = getattr(b, "path", b)
        m = next(m for m in ff.catalog(b) if m["_id"] == font_id)
        names = ["BO", "ALEXANDER"]
        res = bl.run_engine(b, names, m["name"], 100, ["dst"], "left", "off")
        eng = [bl.extents_mm(res[i]["dst"], "dst")["width_mm"] for i in range(2)]
        est = [ff.estimate_mm(m, n)[0] for n in names]
        for e, s in zip(eng, est):
            assert -1.0 <= s - e <= 4.0, (font_id, eng, est)
        assert (est[1] - est[0]) == pytest.approx(eng[1] - eng[0], abs=3.0)
