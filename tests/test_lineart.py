"""`tools digitize-lineart` + trace/lineart.py (task #49).

Pure-function tests use synthetic rasters drawn with Pillow so every
expectation is exact.  The end-to-end test drives the real vtracer + engine
binary on a small synthetic drawing and verifies the OUTPUT GEOMETRY against
the input raster (both coverage directions), not just exit codes — the
engine fails silent, so success signals prove nothing (CLAUDE.md rule 3/4).
"""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner
from PIL import Image, ImageDraw

from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.trace import lineart


def synthetic_lineart(tmp_path, name="art.png"):
    """A 200x200 drawing: square outline + diagonal + isolated thin tick.

    The tick is thin (2 px) on purpose — the class of mark fill_to_stroke
    drops and reverse coverage must recover.
    """
    img = Image.new("L", (200, 200), 255)
    d = ImageDraw.Draw(img)
    d.rectangle((40, 40, 160, 160), outline=0, width=6)
    d.line((40, 40, 160, 160), fill=0, width=6)
    d.line((70, 100, 90, 120), fill=0, width=2)  # isolated tick
    p = tmp_path / name
    img.save(p)
    return p


class TestThreshold:
    def test_crops_to_ink_with_margin(self, tmp_path):
        p = synthetic_lineart(tmp_path)
        img = lineart.threshold_image(p, margin=8)
        # wherever the ink lands (stroke widths overhang endpoints), the
        # crop must leave exactly the margin around it on every side
        x0, y0, x1, y1 = lineart.ink_bbox(img)
        w, h = img.size
        assert (x0, y0) == (8, 8)
        assert (x1, y1) == (w - 9, h - 9)

    def test_blank_image_is_an_error(self, tmp_path):
        p = tmp_path / "blank.png"
        Image.new("L", (50, 50), 255).save(p)
        with pytest.raises(ValueError, match="no dark pixels"):
            lineart.threshold_image(p)


class TestInkFraction:
    def _img(self):
        img = Image.new("L", (100, 100), 255)
        ImageDraw.Draw(img).line((10, 50, 90, 50), fill=0, width=4)
        return img

    def test_stroke_on_ink_scores_high(self):
        img = self._img()
        kd = 2.0  # doc px per source px
        pts = [(20.0, 100.0), (180.0, 100.0)]  # maps onto the drawn line
        assert lineart.ink_fraction(pts, img, kd) > 0.95

    def test_stroke_over_blank_paper_scores_low(self):
        img = self._img()
        kd = 2.0
        pts = [(20.0, 20.0), (180.0, 20.0)]  # maps onto y=10: blank
        assert lineart.ink_fraction(pts, img, kd) < 0.1


class TestReverseCoverage:
    def test_uncovered_tick_found_and_centerlined(self):
        img = Image.new("L", (100, 100), 255)
        d = ImageDraw.Draw(img)
        d.line((10, 20, 90, 20), fill=0, width=4)   # covered stroke
        d.line((30, 60, 60, 80), fill=0, width=2)   # missed tick
        mask = lineart.stroke_cover_mask(img.size, [[(10, 20), (90, 20)]])
        missed = lineart.uncovered_ink_components(img, mask)
        assert len(missed) == 1
        line = lineart.component_centerline(missed[0])
        xs = [p[0] for p in line]
        ys = [p[1] for p in line]
        # the centerline traverses the tick end to end
        assert min(xs) <= 32 and max(xs) >= 58
        assert min(ys) <= 62 and max(ys) >= 78

    def test_thick_mark_is_not_recovered_as_a_chord(self):
        # P1-36: a 30 px ring centerlined as a circle; the 9 px band leaves
        # most of it "uncovered" and the recovery pass cut a chord across it
        img = Image.new("L", (140, 140), 255)
        d = ImageDraw.Draw(img)
        d.ellipse((10, 10, 130, 130), fill=0)
        d.ellipse((40, 40, 100, 100), fill=255)
        import math
        circle = [(70 + 45 * math.cos(a / 20 * math.pi), 70 + 45 * math.sin(a / 20 * math.pi))
                  for a in range(41)]
        mask = lineart.stroke_cover_mask(img.size, [circle])
        assert lineart.uncovered_ink_components(img, mask) == []
        # control: without the thickness test it is "missed"
        assert len(lineart.uncovered_ink_components(img, mask, max_half=None)) == 1
        # and the ring is stitched by its centerline: nothing uncovered
        assert lineart.uncovered_ink(img, [circle], px_per_mm=PPM)[0] == []

    def test_fully_covered_ink_reports_nothing(self):
        img = Image.new("L", (100, 100), 255)
        ImageDraw.Draw(img).line((10, 20, 90, 20), fill=0, width=4)
        mask = lineart.stroke_cover_mask(img.size, [[(10, 20), (90, 20)]])
        assert lineart.uncovered_ink_components(img, mask) == []


PPM = 4.5  # source px per mm in the uncovered_ink unit tests


def _ink(img):
    w, h = img.size
    px = img.load()
    return {(x, y) for y in range(h) for x in range(w) if px[x, y] < 128}


class TestUncoveredInk:
    """P1-24: ink is judged per pixel, so a mark merged into a covered shape
    (small text touching a triangle) is reported, not averaged away."""

    def _bar_with_letter(self, scale=1):
        s = scale
        img = Image.new("L", (160 * s, 90 * s), 255)
        d = ImageDraw.Draw(img)
        d.line((10 * s, 30 * s, 150 * s, 30 * s), fill=0, width=8 * s)  # stitched
        d.line((80 * s, 30 * s, 80 * s, 70 * s), fill=0, width=3 * s)   # letter stem
        return img, [[(10 * s, 30 * s), (150 * s, 30 * s)]]

    def test_mark_merged_into_a_covered_shape_is_reported(self):
        img, strokes = self._bar_with_letter()
        # control: the per-component pass sees one mostly-covered component
        mask = lineart.stroke_cover_mask(img.size, strokes)
        assert lineart.uncovered_ink_components(img, mask) == []
        out, _off = lineart.uncovered_ink(img, strokes, px_per_mm=PPM)
        assert len(out) == 1
        xs = [x for x, _ in out[0]]
        ys = [y for _, y in out[0]]
        # the stem below the bar, and nothing of the bar itself
        assert 77 <= min(xs) and max(xs) <= 83
        assert min(ys) >= 30 and max(ys) >= 68

    def test_fully_stitched_ink_reports_nothing(self):
        img = Image.new("L", (160, 90), 255)
        ImageDraw.Draw(img).line((10, 30, 150, 30), fill=0, width=8)
        assert lineart.uncovered_ink(img, [[(10, 30), (150, 30)]], px_per_mm=PPM)[0] == []

    def test_stitching_the_letter_too_clears_it(self):
        img, strokes = self._bar_with_letter()
        strokes = strokes + [[(80, 30), (80, 70)]]
        assert lineart.uncovered_ink(img, strokes, px_per_mm=PPM)[0] == []

    def test_strokes_off_the_medial_axis_are_registered(self):
        # digitize-lineart's step 5 leaves centerlines shifted up-left by
        # half a line width; coverage must find the shift, not assume it
        img = Image.new("L", (120, 120), 255)
        ImageDraw.Draw(img).rectangle((20, 20, 100, 100), outline=0, width=6)
        axis = [(22.5, 22.5), (97.5, 22.5), (97.5, 97.5), (22.5, 97.5), (22.5, 22.5)]
        shifted = [(x - 3, y - 3) for x, y in axis]
        out, off = lineart.uncovered_ink(img, [shifted], px_per_mm=PPM)
        assert off == (3, 3)
        assert out == []

    def test_already_registered_strokes_take_no_offset(self):
        img, strokes = self._bar_with_letter()
        moved = [[(x - 3, y - 3) for x, y in strokes[0]]]
        out, off = lineart.uncovered_ink(img, moved, px_per_mm=PPM,
                                         registered_polys_src=[[(80, 30), (80, 70)]])
        assert off == (3, 3)
        assert out == []

    def test_reported_area_is_resolution_independent(self):
        areas = []
        for scale in (1, 2):
            img, strokes = self._bar_with_letter(scale)
            out, _ = lineart.uncovered_ink(img, strokes, px_per_mm=PPM * scale)
            assert len(out) == 1
            areas.append(len(out[0]) / (PPM * scale) ** 2)
        assert areas[1] == pytest.approx(areas[0], rel=0.2)

    def test_patches_under_the_minimum_area_are_dropped(self):
        img, strokes = self._bar_with_letter()
        out, _ = lineart.uncovered_ink(img, strokes, px_per_mm=PPM)
        area = len(out[0]) / PPM ** 2
        assert lineart.uncovered_ink(img, strokes, px_per_mm=PPM,
                                     min_mm2=area + 0.1)[0] == []

    def _bar_stopped_short(self, short):
        img = Image.new("L", (160, 60), 255)
        ImageDraw.Draw(img).rectangle((10, 26, 150, 33), fill=0)  # 8 px thick
        return img, [[(10, 29.5), (150 - short, 29.5)]]

    def test_a_nub_past_the_stroke_end_is_not_a_dropped_mark(self):
        # a centerline stopping short of a butt end (or rounding a corner)
        # leaves less than a line width of ink hanging off stitched ink
        img, strokes = self._bar_stopped_short(14)
        assert lineart.uncovered_ink(img, strokes, px_per_mm=PPM)[0] == []
        # control: the leftover is there and big enough for the area test
        assert len(lineart.uncovered_ink(img, strokes, px_per_mm=PPM,
                                         min_depth_ratio=0)[0]) == 1

    def test_a_missing_run_longer_than_a_line_width_is_reported(self):
        img, strokes = self._bar_stopped_short(30)
        out, _ = lineart.uncovered_ink(img, strokes, px_per_mm=PPM)
        assert len(out) == 1
        assert max(x for x, _ in out[0]) == 150

    def test_stroke_offset_measures_a_known_shift(self):
        # P1-35: step 5 measures where the centerlines sit instead of
        # snapping bboxes together
        img = Image.new("L", (120, 120), 255)
        ImageDraw.Draw(img).rectangle((20, 20, 100, 100), outline=0, width=6)
        axis = [(22.5, 22.5), (97.5, 22.5), (97.5, 97.5), (22.5, 97.5), (22.5, 22.5)]
        assert lineart.stroke_offset(img, [axis]) == (0, 0)
        assert lineart.stroke_offset(img, [[(x - 3, y - 3) for x, y in axis]]) == (3, 3)
        assert lineart.stroke_offset(img, [[(x + 2, y - 1) for x, y in axis]]) == (-2, 1)

    def test_local_half_thickness_is_the_marks_not_the_edge_distance(self):
        img = Image.new("L", (60, 40), 255)
        ImageDraw.Draw(img).rectangle((10, 10, 50, 18), fill=0)  # 9 px thick
        ink = _ink(img)
        background = [(x, y) for y in range(40) for x in range(60) if (x, y) not in ink]
        to_bg = lineart._bfs_distance(60, 40, background)
        half = lineart.local_half_thickness(ink, to_bg)
        assert to_bg[(30, 10)] == 1          # edge pixel: 1 px from paper
        assert half[(30, 10)] == half[(30, 14)] == to_bg[(30, 14)] == 5


class TestBuildPxDocument:
    def test_px_unit_viewbox_and_scale(self, tmp_path):
        traced = tmp_path / "t.svg"
        traced.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg">'
            '<path d="M0,0 L100,0 L100,200 L0,200 Z"/></svg>')
        tree, kd = lineart.build_px_document(traced, (100, 200),
                                             width_mm=None, height_mm=50.0)
        root_el = tree.getroot()
        from cli_anything_inkstitch.svg.units import document_scale
        sx, sy = document_scale(root_el)
        assert abs(sx - 1.0) < 0.001 and abs(sy - 1.0) < 0.001
        assert root_el.get("width") == "25mm"  # aspect-derived
        # kd maps 200 source px onto 50mm of document px
        assert abs(kd * 200 - 50 * 96 / 25.4) < 0.01

    def test_requires_exactly_one_dimension(self, tmp_path):
        traced = tmp_path / "t.svg"
        traced.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg"><path d="M0,0 L1,1"/></svg>')
        with pytest.raises(ValueError):
            lineart.build_px_document(traced, (10, 10), None, None)


class TestVtracerVersions:
    """P1-8: vtracer 1.0 removed convert_image_to_svg_py (colormode="binary")
    for Config(clustering="bw") + convert_file, and writes relative commands
    with no translate(). Both shapes must give the same document."""

    def _fake(self, monkeypatch, **attrs):
        import sys
        import types
        mod = types.ModuleType("vtracer")
        for k, v in attrs.items():
            setattr(mod, k, v)
        monkeypatch.setitem(sys.modules, "vtracer", mod)

    def test_uses_the_1_0_api_when_present(self, monkeypatch, tmp_path):
        calls = []

        class Config:
            def __init__(self, **kw):
                self.kw = kw
        self._fake(monkeypatch, Config=Config,
                   convert_file=lambda i, o, c: calls.append((i, o, c.kw)))
        lineart.trace_to_svg(tmp_path / "in.png", tmp_path / "out.svg")
        ((i, o, kw),) = calls
        assert (i, o) == (str(tmp_path / "in.png"), str(tmp_path / "out.svg"))
        assert kw == {"clustering": "bw", "mode": "spline"}

    def test_falls_back_to_the_0_6_api(self, monkeypatch, tmp_path):
        calls = []
        self._fake(monkeypatch, convert_image_to_svg_py=lambda i, o, **kw: calls.append(kw))
        lineart.trace_to_svg(tmp_path / "in.png", tmp_path / "out.svg")
        assert calls == [{"colormode": "binary", "mode": "spline"}]

    def test_1_0_and_0_6_output_shapes_build_the_same_document(self, tmp_path):
        from cli_anything_inkstitch.artifact.gate import flatten_path
        # the same square-with-curve, as each version writes it
        v06 = ('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="80">'
               '<path d="M0 0 C10 0 20 0 30 0 L30 20 L0 20 Z" '
               'transform="translate(15,7)"/></svg>')
        v10 = ('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="80">'
               '<path d="M15,7c10,0,20,0,30,0l0,20l-30,0z"/></svg>')
        pts = []
        for name, text in (("a.svg", v06), ("b.svg", v10)):
            f = tmp_path / name
            f.write_text(text)
            tree, _kd = lineart.build_px_document(f, (100, 80), width_mm=20, height_mm=None)
            d = tree.getroot().find("{http://www.w3.org/2000/svg}path").get("d")
            pts.append(flatten_path(d, 8))
        assert len(pts[0]) == len(pts[1])
        assert max(abs(a - b) for p, q in zip(*pts) for a, b in zip(p, q)) < 1e-6


# ---- end to end -------------------------------------------------------------

from cli_anything_inkstitch.binary import discover  # noqa: E402

try:
    import vtracer  # noqa: F401
    HAVE_VTRACER = True
except ImportError:
    HAVE_VTRACER = False


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
@pytest.mark.skipif(not HAVE_VTRACER, reason="vtracer not installed")
class TestDigitizeLineartEndToEnd:
    def test_raster_becomes_verified_routed_design(self, tmp_path):
        image = synthetic_lineart(tmp_path)
        proj = tmp_path / "art.inkstitch-cli.json"
        r = CliRunner().invoke(root, [
            "--json", "tools", "digitize-lineart",
            "--project", str(proj), "--image", str(image),
            "--width-mm", "50"])
        assert r.exit_code == 0, r.output
        payload = json.loads(r.output)
        assert payload["gate_ok"] is True
        # every drawn mark is stitched, so nothing is reported (control for
        # TestUncoveredInkOnTheCommand)
        assert payload["uncovered_ink"] == []
        assert payload["coverage_ok"] is True
        assert payload["routed"] is True
        assert payload["styled_tops"] > 0
        assert payload["strokes"] >= 3  # square + diagonal pieces + tick

        # behavioral proof, both directions, against the source raster:
        from cli_anything_inkstitch.artifact.design_model import read_design
        from cli_anything_inkstitch.artifact.gate import flatten_path
        img = lineart.threshold_image(image)
        design = read_design(str(proj))
        kd = (50 * 96 / 25.4) / img.size[0]

        tops = [o for o in design["objects"]
                if o.get("params", {}).get("path_type") == "autorun-top"]
        assert tops, "no routed tops in the design"
        # 0) position (P1-35): the square's 6 px outline spans x 40-45 of
        #    the drawing, the crop starts 8 px before the ink, so its
        #    centerline sits at 10.5 source px. Bbox snapping put it at 8.
        left = min(x / kd for o in tops for x, _ in flatten_path(o["d"]))
        top = min(y / kd for o in tops for _, y in flatten_path(o["d"]))
        assert left == pytest.approx(10.5, abs=1.0)
        assert top == pytest.approx(10.5, abs=1.0)
        # 1) stroke→ink: every stitched top runs over actual drawing
        for o in tops:
            pts = flatten_path(o["d"])
            assert lineart.ink_fraction(pts, img, kd) > 0.7, \
                f"{o['id']} stitches over blank paper"
        # 2) ink→stroke: no drawn mark was lost (incl. the thin tick that
        #    fill_to_stroke drops without the recovery pass)
        mask = lineart.stroke_cover_mask(
            img.size,
            [[(x / kd, y / kd) for x, y in flatten_path(o["d"])]
             for o in tops])
        assert lineart.uncovered_ink_components(img, mask) == []

        # 3) physical size: the DST must sew at the requested width
        out_dst = tmp_path / "art.dst"
        r = CliRunner().invoke(root, [
            "--json", "export", "file", "--project", str(proj),
            "--format", "dst", "--out", str(out_dst)])
        assert r.exit_code == 0, r.output
        import pyembroidery
        p = pyembroidery.read(str(out_dst))
        x0, _y0, x1, _y1 = p.bounds()
        # --width-mm covers the cropped raster; centerlines sit half a
        # stroke-width inside the ink, so the sewn width is a bit under the
        # request.  The failure this catches is scale corruption: a px/mm
        # mix-up sews at 13.2 or 189 mm, not inside this band.
        assert 0.7 * 50 < (x1 - x0) / 10 < 1.05 * 50


def _p1_24_variants():
    import importlib.util
    from pathlib import Path
    path = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "P1-24" / "variants.py"
    spec = importlib.util.spec_from_file_location("p1_24_variants", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
@pytest.mark.skipif(not HAVE_VTRACER, reason="vtracer not installed")
class TestUncoveredInkOnTheCommand:
    """P1-24: on the P1-8 test image at 80 mm, R, k and y of a ~6 mm "Ruky"
    touching the triangle got no centerline and the payload said only
    gate_ok: true. Drive the same image with and without the text: the
    report must name the text, and only the text."""

    def _run(self, tmp_path, name, **kw):
        variants = _p1_24_variants()
        image = tmp_path / f"{name}.png"
        variants.draw(**kw).save(image)
        r = CliRunner().invoke(root, [
            "--json", "tools", "digitize-lineart", "--project",
            str(tmp_path / f"{name}.inkstitch-cli.json"), "--image", str(image),
            "--width-mm", "80", "--no-route"])
        assert r.exit_code == 0, r.output
        return json.loads(r.stdout), variants, image

    @pytest.mark.parametrize("scale", [1, 2])
    def test_dropped_text_is_reported_and_nothing_else(self, tmp_path, scale):
        # scale 2 (P1-35): the old bbox alignment shifted the centerlines
        # ~7 px, deleted the eye outline and arc as spurs, and the sewn
        # file lost half the ellipse
        payload, variants, image = self._run(tmp_path, f"base{scale}", scale=scale)
        assert payload["spurs_removed"] == []
        # only the isolated tick is recovered: no chord across the eye ring
        # at 2x (P1-36)
        assert len(payload["recovered_marks"]) == 1
        assert payload["gate_ok"] is True       # the gate alone says nothing
        assert payload["coverage_ok"] is False
        assert payload["uncovered_ink"], "dropped letters not reported"
        # where the text is, in the payload's mm: crop origin is the ink
        # bbox less threshold_image's 8 px margin; mm per source px is
        # width_mm / cropped width
        bw = lambda im: im.convert("L").point(lambda v: 0 if v < 128 else 255)  # noqa: E731
        x0, y0, _x1, _y1 = lineart.ink_bbox(bw(Image.open(image)))
        ox, oy = max(0, x0 - 8), max(0, y0 - 8)
        mm_per_px = 80 / lineart.threshold_image(image).size[0]
        tx0, ty0, tx1, ty1 = lineart.ink_bbox(bw(variants.draw(scale=scale, only={"text"})))
        tx1, ty1 = tx1 + 1, ty1 + 1
        tol = 0.5
        for u in payload["uncovered_ink"]:
            bx0, by0, bx1, by1 = u["bbox_mm"]
            assert (tx0 - ox) * mm_per_px - tol <= bx0 and bx1 <= (tx1 - ox) * mm_per_px + tol, u
            assert (ty0 - oy) * mm_per_px - tol <= by0 and by1 <= (ty1 - oy) * mm_per_px + tol, u
        assert sum(u["area_mm2"] for u in payload["uncovered_ink"]) > 3

    def test_without_the_text_nothing_is_reported(self, tmp_path):
        payload, _v, _i = self._run(tmp_path, "no_text", text=False)
        assert payload["uncovered_ink"] == []
        assert payload["coverage_ok"] is True
