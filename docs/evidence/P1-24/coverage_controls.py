"""P1-24 known answers for trace/lineart.py uncovered_ink.

The test image (docs/evidence/P1-8/make_test_image.py) is drawn from code,
so which pixels are the "Ruky" text is known exactly: draw the text alone on
the same canvas. digitize-lineart's source raster is the threshold of the
image cropped to its ink plus an 8 px margin (lineart.threshold_image); the
text mask is cropped the same way (asserted to reproduce the raster byte for
byte) and compared pixel for pixel.

Runs the real command, captures the strokes the coverage pass judges (a spy
on lineart.uncovered_ink), and reports, per shape, how much ink is left
uncovered with min_size=1 — the raw measurement — then what the shipped
defaults report.

Usage: python docs/evidence/P1-24/coverage_controls.py > coverage_controls.txt
(every image in variants.py)
"""
import importlib.util
import json
import sys
import tempfile
from pathlib import Path

from click.testing import CliRunner
from PIL import Image, ImageDraw, ImageFont

from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.trace import lineart

HERE = Path(__file__).parent
IMAGE = HERE.parent / "P1-8" / "test_image.png"


def text_mask(size, scale=1, text_at=(240, 240), text=True):
    img = Image.new("L", size, 255)
    if text:
        ImageDraw.Draw(img).text((text_at[0] * scale, text_at[1] * scale), "Ruky", fill=0,
                                 font=ImageFont.load_default(size=28 * scale))
    return img


def run(image):
    seen = {}
    real = lineart.uncovered_ink

    def spy(img, polys, **kw):
        seen["img"], seen["polys"], seen["kw"] = img.copy(), list(polys), kw
        return real(img, polys, **kw)
    lineart.uncovered_ink = spy
    try:
        with tempfile.TemporaryDirectory() as d:
            r = CliRunner().invoke(root, ["--json", "tools", "digitize-lineart", "--project",
                                          str(Path(d) / "p.json"), "--image", str(image),
                                          "--width-mm", "80"])
            assert r.exit_code == 0, r.output
            payload = json.loads(r.stdout)
    finally:
        lineart.uncovered_ink = real
    return payload, seen["img"], seen["polys"], seen["kw"]


def main(image, variant_kw):
    payload, img, polys, kw = run(image)
    full = Image.open(image).convert("L").point(lambda v: 0 if v < 128 else 255)
    # threshold_image crops to the ink bbox plus an 8 px margin
    x0, y0, _x1, _y1 = lineart.ink_bbox(full)
    box = (max(0, x0 - 8), max(0, y0 - 8))
    assert full.crop(box + (box[0] + img.size[0], box[1] + img.size[1])).tobytes() == img.tobytes(), \
        "control crop does not reproduce the command's raster"
    print(f"source raster {img.size}, crop origin {box} (reproduces the command's raster exactly)")
    ppm = kw["px_per_mm"]
    print(f"px per mm: {ppm:.3f}")
    raw, off = lineart.uncovered_ink(img, polys, px_per_mm=ppm, min_mm2=0, gap_mm=1e-9, min_depth_ratio=0,
                                     registered_polys_src=kw.get("registered_polys_src", ()))
    print(f"registration offset (px): {off}")
    left = {p for comp in raw for p in comp}
    text = text_mask(full.size, **variant_kw).crop(box + (box[0] + img.size[0], box[1] + img.size[1]))
    tpx, ipx = text.load(), img.load()
    w, h = img.size
    ink = {(x, y) for y in range(h) for x in range(w) if ipx[x, y] < 128}
    tink = {p for p in ink if tpx[p] < 128}
    other = ink - tink
    if tink:
        print(f"text ink {len(tink)} px: uncovered {len(tink & left)} ({len(tink & left) / len(tink):.0%})")
    print(f"other ink {len(other)} px: uncovered {len(other & left)} ({len(other & left) / len(other):.1%})")
    sizes_text = sorted((len(c) for c in raw if set(c) & tink), reverse=True)
    sizes_other = sorted((len(c) for c in raw if not set(c) & tink), reverse=True)
    print(f"8-connected groups touching text, px: {sizes_text}")
    print(f"8-connected groups elsewhere, px (top 10): {sizes_other[:10]}")
    grouped, _ = lineart.uncovered_ink(img, polys, px_per_mm=ppm, min_mm2=0, min_depth_ratio=0,
                                       registered_polys_src=kw.get("registered_polys_src", ()))
    mm2 = lambda c: round(len(c) / ppm ** 2, 2)  # noqa: E731
    print("grouped (gap %.1f mm), mm2 touching text: %s; elsewhere (top 8): %s" % (
        lineart.UNCOVERED_GROUP_GAP_MM,
        sorted((mm2(c) for c in grouped if set(c) & tink), reverse=True),
        sorted((mm2(c) for c in grouped if not set(c) & tink), reverse=True)[:8]))
    # each patch >= UNCOVERED_MIN_MM2: area, reach past stitched ink (px),
    # max half-thickness (px), kept by the depth test?
    w_, h_ = img.size
    to_bg = lineart._bfs_distance(w_, h_, [(x, y) for y in range(h_) for x in range(w_)
                                            if (x, y) not in ink])
    half = lineart.local_half_thickness(ink, to_bg)
    depth = lineart._bfs_distance(w_, h_, list(ink - left), passable=ink)
    rows = []
    for c in grouped:
        if len(c) / ppm ** 2 < lineart.UNCOVERED_MIN_MM2:
            continue
        reach, hmax = max(depth.get(p, 10 ** 9) for p in c), max(half[p] for p in c)
        rows.append((mm2(c), "text" if set(c) & tink else "other", reach, hmax,
                     reach >= lineart.UNCOVERED_MIN_DEPTH_RATIO * hmax))
    print("patches >= min area (mm2, where, reach px, half px, reported):", rows)
    # which drawn shape the leftover belongs to (each shape drawn alone)
    crop = box + (box[0] + img.size[0], box[1] + img.size[1])
    for name in variants.SHAPES:
        if name == "text" and not tink:
            continue
        smask = variants.draw(**{**variant_kw, "only": {name}}).crop(crop).load()
        spx = {p for p in ink if smask[p] < 128}
        if spx:
            print(f"  {name:12s} ink {len(spx):6d} px, uncovered {len(spx & left) / len(spx):6.1%}")
    print(f"spurs removed: {payload['spurs_removed']}; recovered marks: {len(payload['recovered_marks'])}")
    print(f"command payload uncovered_ink: {payload['uncovered_ink']}")
    print(f"coverage_ok: {payload['coverage_ok']}, gate_ok: {payload['gate_ok']}")


_spec = importlib.util.spec_from_file_location("variants", HERE / "variants.py")
variants = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(variants)

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        for name, vkw in variants.VARIANTS.items():
            path = Path(d) / f"{name}.png"
            variants.draw(**vkw).save(path)
            print(f"\n== {name}")
            main(path, vkw)
