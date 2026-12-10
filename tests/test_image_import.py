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
pytest.importorskip("scipy")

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
            # simplify off: refitting each run separately moves boundary
            # pixels by up to its tolerance, which is not overlap
            tree, kd, r = ii.import_image(png, colors=6, width_mm=80,
                                          overlap_mm=ov, simplify_mm=0)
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

    def test_sew_first_puts_the_box_under_the_ring(self, tmp_path):
        """The blue box sews first when asked: it becomes color_1 and it is
        the box that grows under the ring, not the ring under the box."""
        png = tmp_path / "a.png"
        _draw((400, 300), RING_RECT).save(png)
        ring, rect = _truth_ring_rect()
        tree, kd, r = ii.import_image(png, colors=6, width_mm=80, overlap_mm=1.0,
                                      simplify_mm=0, sew_first=["#1428a0"])
        assert _near(r.layers[0].rgb, BLUE) and _near(r.layers[1].rgb, RED)
        for g in list(tree.getroot()):
            if g.get("id") == "color_2":
                tree.getroot().remove(g)
        blue = np.asarray(ii.rasterize_layers(tree, kd, r.size)) == 1
        grown = blue & ~rect
        assert grown.sum() > 300                       # it reaches under the ring
        assert (grown & ring).sum() / grown.sum() > 0.9
        # control: default order (ring first) leaves the box its own size
        _t, _k, r0 = ii.import_image(png, colors=6, width_mm=80, overlap_mm=1.0,
                                     simplify_mm=0)
        assert _near(r0.layers[0].rgb, RED)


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


# ---- P5-3: specks and node count --------------------------------------------------

def _specks_png(path):
    """0.2 mm/px at 100 mm wide.  Known answers per feature:
    big red square            keep
    8 red dots 5x5 px (~0.8 mm^2 after the median filter)   speck (area)
    3 white pinholes 5x5 px in the square                    speck (closed)
    red hairline 2 px = 0.4 mm wide, 30 mm long              speck (width)
    red square 25x25 px = 5 x 5 mm                           keep
    blue square 10x10 px = 2 x 2 mm (4 mm^2)                 keep
    blue square 5x5 px = 1 x 1 mm                            speck (area)
    """
    im = Image.new("RGB", (500, 400), WHITE)
    d = ImageDraw.Draw(im)
    d.rectangle((50, 50, 249, 249), fill=RED)
    for k in range(8):
        d.rectangle((300 + k * 15, 60, 304 + k * 15, 64), fill=RED)
    for k in range(3):
        d.rectangle((100 + k * 40, 150, 104 + k * 40, 154), fill=WHITE)
    d.rectangle((300, 120, 450, 121), fill=RED)
    d.rectangle((300, 200, 324, 224), fill=RED)
    d.rectangle((300, 300, 309, 309), fill=BLUE)
    d.rectangle((350, 300, 354, 304), fill=BLUE)
    im.save(path)


class TestSpecks:
    def test_merge_specks_on_a_known_grid(self):
        lbl = np.zeros((60, 60), dtype=np.uint8)
        lbl[10:40, 10:40] = 1            # keep
        lbl[20:22, 20:22] = 0            # pinhole -> closed
        lbl[50:52, 50:52] = 1            # dot -> dropped
        lbl[5, 45:58] = 1                # 1 px line -> too thin
        out, found = ii.merge_specks(Image.fromarray(lbl, "L"), [WHITE, RED],
                                     min_area_px=10, min_width_px=3)
        out = np.asarray(out)
        assert out[20, 20] == 1 and out[50, 50] == 0 and not out[5, 45:58].any()
        assert out[10:40, 10:40].all()
        assert sorted(f["reason"] for f in found) == ["area", "area", "width"]

    def test_pipeline_drops_exactly_the_specks(self, tmp_path):
        png = tmp_path / "s.png"
        _specks_png(png)
        tree, kd, r = ii.import_image(png, colors=6, width_mm=100)
        hexes = [lay.hex for lay in r.layers]
        assert len(hexes) == 2                      # red and the kept blue
        painted = np.asarray(ii.rasterize_layers(tree, kd, r.size))
        red, blue = 1, 2
        assert (painted[50:250, 50:250] == red).mean() > 0.995   # pinholes closed
        assert (painted[60:65, 300:420] == 0).all()               # dots gone
        assert (painted[119:123, 300:451] == 0).all()             # hairline gone
        assert (painted[202:223, 302:323] == red).all()           # 5 mm square kept
        assert (painted[302:308, 302:308] == blue).all()          # 2 mm square kept
        assert (painted[300:305, 350:355] == 0).all()             # 1 mm square gone
        reasons = sorted(s["reason"] for s in r.specks)
        assert reasons.count("width") == 1 and reasons.count("area") == 12

    def test_off_keeps_everything(self, tmp_path):
        png = tmp_path / "s.png"
        _specks_png(png)
        _t, _k, r = ii.import_image(png, colors=6, width_mm=100,
                                    speck_area_mm2=0, speck_width_mm=0)
        assert r.specks == []
        # the 8 dots and the small blue square each trace as their own shape
        assert sum(len(lay.paths) for lay in r.layers) >= 2 + 8 + 2 + 1

    def test_scale_matters_not_pixels(self, tmp_path):
        # the same 5x5 px dots are 2.5 x 2.5 mm at 500 mm wide: not specks
        png = tmp_path / "s.png"
        _specks_png(png)
        _t, _k, r = ii.import_image(png, colors=6, width_mm=500)
        assert not [s for s in r.specks if s["reason"] == "area"]


class TestSimplify:
    def test_fewer_nodes_within_tolerance(self, tmp_path):
        shapely = pytest.importorskip("shapely")
        from shapely.geometry import Polygon

        from cli_anything_inkstitch.artifact.design_model import split_subpaths
        from cli_anything_inkstitch.artifact.gate import flatten_path
        png = tmp_path / "a.png"
        _draw((400, 300), RING_RECT).save(png)

        def rings(tree):
            out = []
            for p in tree.getroot().iter(f"{{{ii.SVG_NS}}}path"):
                for sub in split_subpaths(p.get("d")):
                    out.append(Polygon(flatten_path(sub, per_curve=24)).exterior)
            return out

        raw, _k, _r = ii.import_image(png, colors=6, width_mm=80, simplify_mm=0)
        simp, _k, r = ii.import_image(png, colors=6, width_mm=80)
        assert r.nodes["after"] < r.nodes["before"] / 2
        a, b = rings(raw), rings(simp)
        assert shapely and len(a) == len(b)
        worst = max(x.hausdorff_distance(y) for x, y in zip(a, b)) / ii.PX_PER_MM
        tol = max(ii.SIMPLIFY_MM, ii.QUANT_PX * 80 / 400)   # 0.2 mm per source px
        assert worst <= tol + 0.02     # tolerance + flattening slack


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
def test_engine_small_fill_warnings_go_with_the_specks(tmp_path):
    """Differential against the engine's own judgement (SmallShapeWarning,
    lib/elements/fill_stitch.py): specks kept -> Small Fill warnings;
    specks merged -> none."""
    png = tmp_path / "s.png"
    _specks_png(png)

    def small_fills(*extra):
        proj = tmp_path / f"p{len(extra)}.json"
        res = _cli("document", "import-image", "--project", str(proj),
                   "--image", str(png), "--width-mm", "100", *extra)
        assert res.exit_code == 0, res.output
        run = _cli("validate", "run", "--project", str(proj))
        assert run.exit_code == 0, run.output
        return [w for w in json.loads(run.output)["warnings"]
                if w.get("name") == "Small Fill"]

    assert len(small_fills("--min-area-mm2", "0", "--min-width-mm", "0")) == 9
    assert small_fills() == []


class TestTracer:
    """Marching-squares tracing (P5-4): known rings, nesting, winding."""

    @staticmethod
    def _field(shape, boxes):
        f = np.zeros(shape)
        for (x0, y0, x1, y1), v in boxes:
            f[y0:y1, x0:x1] = v
        return f

    def test_square_traces_to_its_pixel_edges(self):
        # a 10 x 10 px block: centres at 5.5..14.5, so the 0.5 iso-line of
        # the unblurred field runs half way between in and out pixels
        f = self._field((22, 22), [((5, 5, 15, 15), 1.0)])
        rings = ii.iso_contours(f)
        assert len(rings) == 1
        assert abs(ii._ring_area(rings[0]) - 100) < 2   # corners chamfered
        xs = [x for x, _y in rings[0]]
        assert min(xs) == pytest.approx(5.0) and max(xs) == pytest.approx(15.0)

    def test_ring_with_an_island_in_its_hole(self):
        # outer square, a hole in it, an island inside the hole
        f = self._field((40, 40), [((4, 4, 36, 36), 1.0), ((10, 10, 30, 30), 0.0),
                                   ((16, 16, 24, 24), 1.0)])
        rings = ii.iso_contours(f)
        assert len(rings) == 3
        parts = ii.nest_rings(rings)
        assert len(parts) == 2                       # frame + island
        (frame, frame_holes), (island, island_holes) = parts
        assert len(frame_holes) == 1 and island_holes == []
        assert ii._ring_area(frame) > ii._ring_area(island)

    def test_holes_wound_opposite_to_the_shell(self):
        f = self._field((30, 30), [((3, 3, 27, 27), 1.0), ((10, 10, 20, 20), 0.0)])
        (shell, holes), = ii.nest_rings(ii.iso_contours(f))
        d = ii._rings_d([shell] + holes)
        subs = [s for s in d.split("M") if s.strip()]
        pts = [[tuple(map(float, q.strip(" LZ").split(","))) for q in s.split("L")]
               for s in subs]
        assert len(pts) == 2
        assert ii._signed_area(pts[0]) * ii._signed_area(pts[1]) < 0

    def test_a_43_degree_slope_traces_straight(self, tmp_path):
        """vtracer kept one-pixel kinks along slopes near 45 degrees and cap
        underlay hammered on them (P5-4).  The traced edge's distance to the
        true line may carry a constant offset (anti-aliasing) but must not
        wobble.  Control: the unsmoothed, unsimplified trace keeps the pixel
        staircase, and the same measure sees it."""
        from cli_anything_inkstitch.artifact.design_model import split_subpaths
        from cli_anything_inkstitch.artifact.gate import flatten_path
        W, H = 400, 300
        ang = math.radians(43)
        A = (40, 260)
        B = (40 + 220, 260 - 220 * math.tan(ang))
        img = Image.new("RGB", (W * SS, H * SS), WHITE)
        ImageDraw.Draw(img).polygon([(A[0] * SS, A[1] * SS), (B[0] * SS, B[1] * SS),
                                     (B[0] * SS, A[1] * SS)], fill=BLUE)
        png = tmp_path / "tri.png"
        img.resize((W, H), Image.LANCZOS).save(png)
        nx, ny = math.sin(ang), math.cos(ang)

        def wobble(**kw):
            tree, kd, _r = ii.import_image(png, colors=4, width_mm=W / 5, **kw)
            (path,) = list(tree.getroot().iter(f"{{{ii.SVG_NS}}}path"))
            (sub,) = split_subpaths(path.get("d"))
            ring = [(x / kd, y / kd) for x, y in flatten_path(sub, per_curve=24)]
            pts = []                    # every 0.25 px along the outline
            for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
                n = max(1, int(math.hypot(x1 - x0, y1 - y0) * 4))
                pts += [(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n)
                        for k in range(n)]
            xd = [(x, (x - A[0]) * nx + (y - A[1]) * ny) for x, y in pts
                  if A[0] + 20 < x < B[0] - 20 and B[1] + 15 < y < A[1] - 15]
            xd = [(x, v) for x, v in xd if abs(v) < 3]  # the slope, not the legs
            assert len(xd) > 600
            # a straight edge may sit a little off or tilted (the sharpened
            # corners at its ends carry the blur's bias); wobble is what is
            # left about its own best-fit line
            xs, vs = np.array([x for x, _ in xd]), np.array([v for _, v in xd])
            k, c = np.polyfit(xs, vs, 1)
            res = vs - (k * xs + c)
            assert np.abs(vs).max() < 0.6                   # within 0.6 px of the true line
            return float(res.max() - res.min())

        assert wobble(smooth_px=0, simplify_mm=0) > 0.5     # control: staircase
        assert wobble() < 0.35


class TestCorners:
    """sharpen_corners: the blur rounds corners; they come back (P5-4 Ms)."""

    @staticmethod
    def _ring(draw):
        from PIL import ImageFilter
        im = Image.new("L", (80, 80), 0)
        draw(ImageDraw.Draw(im))
        f = np.asarray(im.filter(ImageFilter.GaussianBlur(1.0)), dtype=float) / 255
        (ring,) = ii.iso_contours(f)
        return ring

    def test_rectangle_corners_come_back(self):
        ring = self._ring(lambda d: d.rectangle((15, 10, 54, 39), fill=255))
        sharp = ii.sharpen_corners(ring)
        def near(r, cx, cy):
            return min(math.hypot(x - cx, y - cy) for x, y in r)
        for cx, cy in [(15, 10), (55, 10), (55, 40), (15, 40)]:
            assert near(ring, cx, cy) > 0.6          # control: the blur rounded it
            assert near(sharp, cx, cy) < 0.2

    @pytest.mark.parametrize("radius", [20, 8, 5, 3])
    def test_circles_are_left_alone(self, radius):
        ring = self._ring(lambda d: d.ellipse((40 - radius, 40 - radius,
                                               40 + radius, 40 + radius), fill=255))
        assert ii.sharpen_corners(ring) == ring

    def test_traced_ms_overlap_less(self, tmp_path):
        """DejaVu Sans Bold "MM" rendered by Inkscape at the P5-4 gate's
        resolution (fixture), traced at 44 mm wide.  Without sharpening the
        rounded corners moved the planner's cuts: the Ms' columns overlapped
        2.0-2.6 mm^2 at the joins (the bulk Ruky saw) and stuck out 0.4-0.5 %;
        the vector Ms overlap 0.98.  With it, both Ms plan as satin with less
        overlap and less outside."""
        pytest.importorskip("cli_anything_inkstitch.planner.art_columns")
        from pathlib import Path

        from cli_anything_inkstitch.svg.document import save_svg
        png = Path(__file__).parent / "fixtures" / "image_import" / "dejavu_bold_mm.png"
        out = {}
        for tag in ("sharp", "soft"):
            orig = ii.sharpen_corners
            if tag == "soft":
                ii.sharpen_corners = lambda r, scale=1.0: r     # control: no sharpening
            try:
                tree, _kd, _r = ii.import_image(png, colors=4, width_mm=44)
            finally:
                ii.sharpen_corners = orig
            svg, proj = tmp_path / f"{tag}.svg", tmp_path / f"{tag}.json"
            save_svg(tree, str(svg))
            assert _cli("document", "open", "--project", str(proj), "--svg", str(svg)).exit_code == 0
            res = _cli("tools", "shapes-to-satin", "--project", str(proj), "--fabric", "cap")
            assert res.exit_code == 0, res.output
            out[tag] = json.loads(res.output)["shapes"]
        assert len(out["sharp"]) == 2
        assert all(s["stitch"] == "satin" and s["plan_ok"] for s in out["sharp"])
        worst = {k: (max(s["overlap_mm2"] for s in v), max(s["outside_pct"] for s in v))
                 for k, v in out.items()}
        assert worst["sharp"][0] < worst["soft"][0] - 0.3
        assert worst["sharp"][1] < worst["soft"][1]
