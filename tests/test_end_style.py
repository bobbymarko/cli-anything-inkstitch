"""P4-6: slanted column ends follow the slant (`--end-style path`, Ruky 2026-12-10).

Measured as the median angle between the stitches and the end cut over the
last 4 mm of a free slanted end, with stitches interpolated between rungs as
the engine does (rail points in proportion)."""

from __future__ import annotations

import json
import math
import statistics
from pathlib import Path

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.trace import glyph_columns as gc

FONT = next((p for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                         "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
             if Path(p).exists()), None)
try:
    import cli_anything_inkstitch.planner.art_columns  # noqa: F401
    HAVE_PLANNER = True
except ImportError:
    HAVE_PLANNER = False
needs_planner = pytest.mark.skipif(not (HAVE_PLANNER and FONT), reason="needs the lettering extra and a TTF")
needs_engine = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")


def _line_deg(a, b):
    d = (a - b + math.pi / 2) % math.pi - math.pi / 2
    return abs(math.degrees(d))


def off_cut(pairs, depth=4.0, step=0.1):
    """Median stitch angle off the end cut (pairs[0]) over the first `depth` mm."""
    mids = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in pairs]
    s = [0.0]
    for a, b in zip(mids, mids[1:]):
        s.append(s[-1] + math.dist(a, b))
    cut = gc._rung_angle(pairs[0])
    out, t = [], step
    while t < depth:
        i = next(i for i, v in enumerate(s) if v >= t)
        f = (t - s[i - 1]) / ((s[i] - s[i - 1]) or 1)
        L = [pairs[i - 1][0][j] * (1 - f) + pairs[i][0][j] * f for j in (0, 1)]
        R = [pairs[i - 1][1][j] * (1 - f) + pairs[i][1][j] * f for j in (0, 1)]
        out.append(_line_deg(gc._rung_angle((L, R)), cut))
        t += step
    return statistics.median(out)


def _slanted_end_bar(theta_deg=40.0, length=20.0, w=1.5, n=21):
    # a straight bar up +y whose y=0 end is cut on a slant; the other pairs square
    t = math.tan(math.radians(theta_deg))
    pairs = [((-w, -w * t), (w, w * t))]
    pairs += [((-w, length * i / (n - 1)), (w, length * i / (n - 1))) for i in range(1, n)]
    return pairs


class TestHold:
    def test_control_square_bar_is_square(self):
        # known answer: as planned, the stitches leave a 40 deg cut within the
        # first rung gap, so most of the last 4 mm is far off the cut
        assert off_cut(_slanted_end_bar()) > 25

    def test_path_keeps_the_cut_angle(self):
        pairs = _slanted_end_bar()
        held = gc.ease_end(pairs, hold_mm=gc.END_HOLD_MM)
        eased = gc.ease_end(pairs)
        assert off_cut(held) < 1.0
        assert off_cut(eased) > off_cut(held) + 1.0     # "ease" turns from the tip
        assert gc._crossed(held) == 0
        assert held[0] == pairs[0] and held[-1] == pairs[-1]     # cut and far end kept

    def test_hold_is_capped_on_a_short_column(self):
        pairs = _slanted_end_bar(length=6.0, n=7)
        held = gc.ease_end(pairs, hold_mm=gc.END_HOLD_MM)
        assert held is not None and gc._crossed(held) == 0

    def test_engine_style_leaves_free_ends(self):
        pairs = _slanted_end_bar()
        c = gc.PlannedColumn(left=[p[0] for p in pairs], right=[p[1] for p in pairs])
        pl = gc.PlannedLetter("t", [c], [[(-1.5, -2), (1.5, 2), (1.5, 20), (-1.5, 20)]], True, {})
        gc.ease_letter_ends(pl, end_style="engine")
        assert list(zip(pl.columns[0].left, pl.columns[0].right)) == pairs

    def test_unknown_style_is_refused(self):
        with pytest.raises(ValueError):
            gc.ease_letter_ends(gc.PlannedLetter("t", [], [], True, {}), end_style="square")


@needs_planner
class TestLetters:
    def test_v_ends_follow_the_slant(self):
        # DejaVu Sans Bold V: both strokes' free (top) ends are cut level
        # while the strokes lean; measured 8.7 and 11.1 deg off the cut as
        # planned, 0.0 with the path style
        def free_offs(style):
            lt = gc.plan_text(FONT, "V", 20.0)[0]
            gc.ease_letter_ends(lt, end_style=style, tucked=False)
            return [off_cut(list(zip(c.left, c.right))) for c in lt.columns]
        planned, held = free_offs("engine"), free_offs("path")
        assert max(planned) > 5
        assert max(held) < 1.0


@needs_planner
@needs_engine
class TestEngine:
    def _text(self, tmp_path, style, text="VY"):
        ns = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
        d = tmp_path / style
        d.mkdir()
        svg = d / "d.svg"
        svg.write_text(f'<svg {ns} width="60mm" height="40mm" viewBox="0 0 60 40">'
                       '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata></svg>')
        proj = str(d / "p.json")
        CliRunner().invoke(root, ["--json", "document", "open", "--project", proj, "--svg", str(svg)])
        r = CliRunner().invoke(root, ["--json", "tools", "text-to-satin", "--project", proj, "--font", FONT,
                                      "--text", text, "--height-mm", "20", "--end-style", style])
        assert r.exit_code == 0, r.output
        return proj, json.loads(r.output)

    def test_the_engine_sews_the_held_ends(self, tmp_path):
        # differential: same letters, same rails; the plans differ only by end style
        from cli_anything_inkstitch.artifact.design_model import stitch_sequence
        p_engine, _ = self._text(tmp_path, "engine")
        p_path, out = self._text(tmp_path, "path")
        assert "param_errors" not in out
        a = stitch_sequence(p_engine)["blocks"]
        b = stitch_sequence(p_path)["blocks"]
        assert [blk["paths"] for blk in a] != [blk["paths"] for blk in b]


@needs_planner
class TestRoutedTrimsWithoutTheSchema:
    """P1-38: on the bootstrap schema (the tests' isolated cache), routed
    lettering writes trim_after; it used to be refused, dropping every param
    of those elements."""

    def test_lettering_keeps_its_params(self, tmp_path):
        ns = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
        svg = tmp_path / "d.svg"
        svg.write_text(f'<svg {ns} width="60mm" height="40mm" viewBox="0 0 60 40">'
                       '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata></svg>')
        proj = str(tmp_path / "p.json")
        CliRunner().invoke(root, ["--json", "document", "open", "--project", proj, "--svg", str(svg)])
        r = CliRunner().invoke(root, ["--json", "tools", "text-to-satin", "--project", proj, "--font", FONT,
                                      "--text", "EE", "--height-mm", "20", "--no-route"])
        assert r.exit_code == 0, r.output
        assert "param_errors" not in json.loads(r.output)
        # letters are trimmed apart (trim_after), with or without routing; no
        # engine call here, so this runs where the binary isn't installed
        root_ = etree.parse(str(svg)).getroot()
        assert any(e.get("{http://inkstitch.org/namespace}trim_after") for e in root_.iter())

    def test_trim_after_is_settable(self, tmp_path):
        ns = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
        svg = tmp_path / "d.svg"
        svg.write_text(f'<svg {ns} width="60mm" height="40mm" viewBox="0 0 60 40">'
                       '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
                       '<path id="r" d="M5,5 L50,5" fill="none" stroke="#000"/></svg>')
        proj = str(tmp_path / "p.json")
        CliRunner().invoke(root, ["--json", "document", "open", "--project", proj, "--svg", str(svg)])
        r = CliRunner().invoke(root, ["--json", "params", "set", "--project", proj, "--id", "r",
                                      "--trim-after", "true"])
        assert r.exit_code == 0, r.output
        e = etree.parse(str(svg)).getroot().find(".//*[@id='r']")
        assert e.get("{http://inkstitch.org/namespace}trim_after") in ("true", "True")
