"""P5-1: `document import-image` -- color raster -> traced px-unit SVG.

Every input here is drawn from known shapes, so each check has a known
answer: which colors exist, which one is background, and where every
pixel of every color should be.
"""

from __future__ import annotations

import json
import math

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("vtracer")

from click.testing import CliRunner
from PIL import Image, ImageDraw

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.trace import image_import as ii

RED, BLUE, WHITE = (200, 30, 30), (20, 40, 160), (255, 255, 255)
SS = 4      # supersampling: edges come out anti-aliased, like a real export


def _draw(size, shapes, bg=WHITE, mode="RGB"):
    """shapes: [(kind, box_or_pts, rgb)] drawn at SS x then downsampled."""
    w, h = size
    im = Image.new(mode, (w * SS, h * SS), bg)
    d = ImageDraw.Draw(im)
    for kind, geom, col in shapes:
        if kind == "ellipse":
            d.ellipse([v * SS for v in geom], fill=col)
        elif kind == "rect":
            d.rectangle([v * SS for v in geom], fill=col)
        else:
            d.polygon([(x * SS, y * SS) for x, y in geom], fill=col)
    return im.resize(size, Image.LANCZOS)


RING_RECT = [("ellipse", (20, 20, 280, 280), RED),
             ("ellipse", (90, 90, 210, 210), WHITE),
             ("rect", (250, 100, 380, 200), BLUE)]


def _truth_ring_rect(shape=(300, 400)):
    yy, xx = np.mgrid[0:shape[0], 0:shape[1]] + 0.5
    rect = (xx >= 250) & (xx <= 380) & (yy >= 100) & (yy <= 200)
    r = np.hypot(xx - 150, yy - 150)
    ring = (r <= 130) & (r >= 60) & ~rect
    return ring, rect


def _iou(a, b):
    return (a & b).sum() / (a | b).sum()


def _near(rgb, want, tol=30):
    return all(abs(x - y) <= tol for x, y in zip(rgb, want))


# ---- the pipeline ---------------------------------------------------------------

class TestPipeline:
    def test_ring_and_box_trace_to_the_true_shapes(self, tmp_path):
        png = tmp_path / "a.png"
        _draw((400, 300), RING_RECT).save(png)
        tree, kd, r = ii.import_image(png, colors=6, width_mm=80, overlap_mm=0)
        assert _near(r.background, WHITE)
        assert len(r.layers) == 2
        assert _near(r.layers[0].rgb, RED) and _near(r.layers[1].rgb, BLUE)
        painted = np.asarray(ii.rasterize_layers(tree, kd, r.size))
        ring, rect = _truth_ring_rect()
        assert _iou(painted == 1, ring) > 0.97
        assert _iou(painted == 2, rect) > 0.98
        # one shape per color; the ring keeps its hole
        assert [len(lay.paths) for lay in r.layers] == [1, 1]
        assert painted[150, 150] == 0

    def test_jpeg_noise_and_soft_edges_add_no_colors(self, tmp_path):
        jpg = tmp_path / "a.jpg"
        _draw((400, 300), RING_RECT).save(jpg, quality=55)
        tree, kd, r = ii.import_image(jpg, colors=8, width_mm=80, overlap_mm=0)
        assert len(r.layers) == 2, [lay.hex for lay in r.layers]
        painted = np.asarray(ii.rasterize_layers(tree, kd, r.size))
        ring, rect = _truth_ring_rect()
        assert _iou(painted == 1, ring) > 0.96
        assert _iou(painted == 2, rect) > 0.97

    def test_transparent_background_is_dropped(self, tmp_path):
        png = tmp_path / "t.png"
        clear = (0, 0, 0, 0)     # draw() replaces pixels: this punches the hole
        _draw((400, 300), [(k, g, clear if c == WHITE else c + (255,))
                           for k, g, c in RING_RECT],
              bg=clear, mode="RGBA").save(png)
        tree, kd, r = ii.import_image(png, colors=6, width_mm=80)
        assert r.palette[-1] is None and r.background is None
        assert len(r.layers) == 2
        # the transparent hole of the ring is not stitched
        painted = np.asarray(ii.rasterize_layers(tree, kd, r.size))
        assert painted[150, 150] == 0

    def test_background_none_stitches_the_white_too(self, tmp_path):
        png = tmp_path / "a.png"
        _draw((400, 300), RING_RECT).save(png)
        _t, _k, r = ii.import_image(png, colors=6, width_mm=80, background="none")
        assert r.background is None
        assert any(_near(lay.rgb, WHITE) for lay in r.layers)
        assert len(r.layers) == 3

    def test_background_by_color(self, tmp_path):
        png = tmp_path / "a.png"
        _draw((400, 300), RING_RECT).save(png)
        _t, _k, r = ii.import_image(png, colors=6, width_mm=80,
                                    background="#1428a0")
        assert _near(r.background, BLUE)
        assert {lay.hex[:2] for lay in r.layers} and \
            not any(_near(lay.rgb, BLUE) for lay in r.layers)

    def test_stitch_order_is_largest_area_first(self, tmp_path):
        png = tmp_path / "a.png"
        _draw((400, 300), RING_RECT).save(png)
        _t, _k, r = ii.import_image(png, colors=6, width_mm=80)
        sizes = [lay.pixels for lay in r.layers]
        assert sizes == sorted(sizes, reverse=True)

    def test_size_and_units(self, tmp_path):
        png = tmp_path / "a.png"
        _draw((400, 300), RING_RECT).save(png)
        tree, kd, _r = ii.import_image(png, colors=6, height_mm=45)
        root = tree.getroot()
        assert root.get("width") == "60mm" and root.get("height") == "45mm"
        vb = [float(v) for v in root.get("viewBox").split()]
        assert vb[2] == pytest.approx(60 * ii.PX_PER_MM, abs=0.01)
        assert kd == pytest.approx(vb[3] / 300, rel=1e-4)


class TestOverlap:
    def test_first_color_runs_under_the_second(self, tmp_path):
        png = tmp_path / "a.png"
        _draw((400, 300), RING_RECT).save(png)
        flat = {}
        for ov in (0.0, 1.0):     # 1 mm = 5 source px at 80 mm wide
            tree, kd, r = ii.import_image(png, colors=6, width_mm=80,
                                          overlap_mm=ov)
            # paint the red layer alone
            for g in list(tree.getroot()):
                if g.get("id") == "color_2":
                    tree.getroot().remove(g)
            flat[ov] = np.asarray(ii.rasterize_layers(tree, kd, r.size)) == 1
        _ring, rect = _truth_ring_rect()
        grown = flat[1.0] & ~flat[0.0]
        # all growth is inside the blue box (hidden), none on bare fabric
        assert grown.sum() > 300
        assert (grown & rect).sum() / grown.sum() > 0.97
        # and it stays within ~5 px of the ring
        ys, xs = np.nonzero(grown)
        assert np.hypot(xs - 150, ys - 150).max() < 130 + 6


# ---- color reduction details -----------------------------------------------------

class TestColorReduction:
    def test_a_real_in_between_color_survives(self, tmp_path):
        # red | orange | yellow bands: orange is on the red-yellow blend
        # line but has an interior, so it is a color, not an edge blend
        png = tmp_path / "o.png"
        _draw((300, 120), [("rect", (0, 0, 100, 120), (210, 30, 30)),
                           ("rect", (100, 0, 200, 120), (240, 140, 20)),
                           ("rect", (200, 0, 300, 120), (245, 215, 40))]
              ).save(png)
        _t, _k, r = ii.import_image(png, colors=6, width_mm=60,
                                    background="none")
        assert len(r.layers) == 3

    def test_a_thin_dark_outline_survives(self, tmp_path):
        # a 4 px black rule between yellow and white is art, not a blend
        png = tmp_path / "l.png"
        _draw((300, 200), [("rect", (40, 40, 259, 159), (0, 0, 0)),
                           ("rect", (44, 44, 255, 155), (245, 215, 40))]
              ).save(png)
        _t, _k, r = ii.import_image(png, colors=6, width_mm=60)
        assert len(r.layers) == 2
        assert any(_near(lay.rgb, (0, 0, 0)) for lay in r.layers)

    def test_soft_edge_blend_cluster_is_folded(self):
        # navy | blend band (3 px) | yellow, with enough k to give the
        # band its own cluster: edge_mixtures must name it
        lbl = np.zeros((60, 60), dtype=np.int64)
        lbl[:, 30:] = 1
        lbl[:, 28:31] = 2
        centers = ii.srgb_to_lab(np.array([(30, 58, 104), (240, 192, 48),
                                           (120, 120, 80)], dtype=np.uint8))
        assert ii.edge_mixtures(lbl, centers) == [(2, 0, 1)] or \
            ii.edge_mixtures(lbl, centers) == [(2, 1, 0)]

    def test_fold_slivers_keeps_a_tip(self):
        # a 1 px spike of color 1 poking into color 0 touches only one other
        # color: it is a shape's tip and stays
        lbl = np.zeros((40, 40), dtype=np.int64)
        lbl[10:30, 10:30] = 1
        lbl[20, 30:38] = 1
        out = ii.fold_slivers(lbl.copy(), 2)
        assert (out[20, 30:38] == 1).all()

    def test_fold_slivers_folds_a_seam_ring(self):
        # a 1 px ring of color 2 between 1 (inside) and 0 (outside)
        lbl = np.zeros((40, 40), dtype=np.int64)
        lbl[9:31, 9:31] = 2
        lbl[10:30, 10:30] = 1
        out = ii.fold_slivers(lbl.copy(), 3)
        assert not (out == 2).any()


# ---- the measuring stick ---------------------------------------------------------

class TestRasterize:
    def test_known_square_paints_exactly_its_pixels(self):
        from lxml import etree
        svg = ('<svg xmlns="http://www.w3.org/2000/svg"><g id="color_1">'
               '<path d="M 10,10 L 20,10 L 20,30 L 10,30 Z"/></g>'
               '<g id="color_2"><path d="M 0,0 L 40,0 L 40,40 L 0,40 Z '
               'M 5,5 L 35,5 L 35,35 L 5,35 Z"/></g></svg>')
        painted = np.asarray(ii.rasterize_layers(
            etree.ElementTree(etree.fromstring(svg)), 1.0, (40, 40)))
        # pixel (i, j) spans [i, i+1]: the square covers 10..19 x 10..29
        assert (painted[10:30, 10:20] == 1).all()
        assert painted[10:30, 10:20].size == (painted == 1).sum()
        # the frame's hole stays a hole (even-odd), the frame is 5 px wide
        assert (painted == 2).sum() == 40 * 40 - 30 * 30

    def test_fidelity_drops_when_the_trace_is_shifted(self, tmp_path):
        from cli_anything_inkstitch.svg.geometry import transform_d
        png = tmp_path / "a.png"
        _draw((400, 300), RING_RECT).save(png)
        tree, kd, r = ii.import_image(png, colors=6, width_mm=80, overlap_mm=0)
        good = ii.fidelity(r, ii.rasterize_layers(tree, kd, r.size))
        for el in tree.getroot().iter(f"{{{ii.SVG_NS}}}path"):
            el.set("d", transform_d(el.get("d"), (1, 0, 0, 1, 4 * kd, 0)))
        bad = ii.fidelity(r, ii.rasterize_layers(tree, kd, r.size))
        assert good["agreement"] > 0.985
        assert bad["agreement"] < good["agreement"] - 0.01


def test_upscale_factor_bounds():
    assert ii.trace_upscale((300, 200)) == 4
    assert ii.trace_upscale((600, 400)) == 2
    assert ii.trace_upscale((4000, 3000)) == 2


# ---- command ---------------------------------------------------------------------

def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


class TestCommand:
    def test_writes_svg_attaches_project_and_reports(self, tmp_path):
        png = tmp_path / "logo.png"
        _draw((400, 300), RING_RECT).save(png)
        proj = tmp_path / "logo.json"
        prev = tmp_path / "prev.png"
        res = _cli("document", "import-image", "--project", str(proj),
                   "--image", str(png), "--width-mm", "80",
                   "--preview", str(prev))
        assert res.exit_code == 0, res.output
        out = json.loads(res.output)
        assert out["svg"] == str(tmp_path / "logo.svg")
        assert [x["group"] for x in out["layers"]] == ["color_1", "color_2"]
        assert out["fidelity"]["agreement"] > 0.98
        # the blue box is 130 x 100 px at 0.2 mm/px = 26 x 20 mm
        assert out["layers"][1]["area_mm2"] == pytest.approx(520, rel=0.03)
        assert json.loads(proj.read_text(encoding="utf-8"))["svg_path"] == out["svg"]
        assert prev.exists() and Image.open(prev).size == (3 * 400 + 20, 300)
        info = _cli("document", "list-thread-colors", "--project", str(proj))
        assert info.exit_code == 0, info.output
        assert json.loads(info.output)["unique_count"] == 2

    def test_refuses_to_overwrite_without_force(self, tmp_path):
        png = tmp_path / "logo.png"
        _draw((400, 300), RING_RECT).save(png)
        args = ["document", "import-image", "--project", str(tmp_path / "p.json"),
                "--image", str(png), "--width-mm", "80"]
        assert _cli(*args).exit_code == 0
        again = _cli(*args)
        assert again.exit_code != 0 and "--force" in again.output
        assert _cli(*args, "--force").exit_code == 0

    def test_needs_exactly_one_size(self, tmp_path):
        png = tmp_path / "logo.png"
        _draw((400, 300), RING_RECT).save(png)
        base = ["document", "import-image", "--project", str(tmp_path / "p.json"),
                "--image", str(png)]
        assert _cli(*base).exit_code != 0
        assert _cli(*base, "--width-mm", "80", "--height-mm", "60").exit_code != 0


# ---- engine ------------------------------------------------------------------------

@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestEngine:
    def _blocks(self, tmp_path, *extra):
        from cli_anything_inkstitch.artifact import design_model as dm
        png = tmp_path / "logo.png"
        if not png.exists():
            _draw((400, 300), RING_RECT).save(png)
        proj = tmp_path / f"p{len(extra)}.json"
        res = _cli("document", "import-image", "--project", str(proj),
                   "--image", str(png), "--width-mm", "80", *extra)
        assert res.exit_code == 0, res.output
        out = json.loads(res.output)
        plan = dm.extract_stitch_blocks(dm._render_plan(discover(), out["svg"], None))
        return out, plan["blocks"]

    @staticmethod
    def _rgb(h):
        h = h.lstrip("#")
        return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))

    def test_engine_stitches_each_layer_in_order(self, tmp_path):
        out, blocks = self._blocks(tmp_path)
        assert len(blocks) == 2
        for lay, blk in zip(out["layers"], blocks):
            assert _near(self._rgb(blk["color"]), self._rgb(lay["color"]), tol=4)
        # every stitch of the blue block lies on the blue box (26 x 20 mm
        # at 80 mm wide: x 50..76 mm, y 20..40 mm)
        mm = 25.4 / 96
        pts = [p for path in blocks[1]["paths"] for p in path]
        xs = [x * mm for x, _y in pts]
        ys = [y * mm for _x, y in pts]
        assert 49 < min(xs) and max(xs) < 77 and 19 < min(ys) and max(ys) < 41

    def test_background_none_adds_a_white_block(self, tmp_path):
        _o, auto = self._blocks(tmp_path)
        _o, none = self._blocks(tmp_path, "--background", "none")
        assert len(none) == len(auto) + 1
        # The plan preview recolors near-white thread so it shows on white
        # (lib/svg/rendering.py: color_block.color.visible_on_white), so
        # the extra block is found by elimination, not by being white.
        rest = [self._rgb(b["color"]) for b in none]
        for b in auto:
            hit = [c for c in rest if _near(c, self._rgb(b["color"]), tol=4)]
            assert hit, (b["color"], rest)
            rest.remove(hit[0])
        assert len(rest) == 1


def test_star_tips_and_edges_trace_true(tmp_path):
    """Known-answer star: tracing must neither bloat it nor round it off."""
    shapely = pytest.importorskip("shapely")
    from shapely import contains_xy
    from shapely.geometry import Polygon
    cx, cy, ro, ri = 150, 150, 110, 45
    star = [(cx + (ro if k % 2 == 0 else ri) * math.sin(k * math.pi / 5),
             cy - (ro if k % 2 == 0 else ri) * math.cos(k * math.pi / 5))
            for k in range(10)]
    png = tmp_path / "s.png"
    _draw((300, 300), [("poly", star, RED)]).save(png)
    tree, kd, r = ii.import_image(png, colors=4, width_mm=50)
    painted = np.asarray(ii.rasterize_layers(tree, kd, r.size)) == 1
    yy, xx = np.mgrid[0:300, 0:300] + 0.5
    truth = contains_xy(Polygon(star), xx, yy)
    assert shapely and _iou(painted, truth) > 0.97
