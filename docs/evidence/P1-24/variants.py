"""Control images for P1-24, drawn like docs/evidence/P1-8/make_test_image.py.

  base      the P1-8 test image ("Ruky" overlapping the triangle)
  no_text   same without the text: nothing should be reported
  text_free the text moved clear of every shape (old per-component path)
  base_2x   base drawn at twice the resolution (px thresholds must hold)

Usage: python docs/evidence/P1-24/variants.py OUTDIR
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


SHAPES = ("square", "tick", "eye_outline", "eye_ring", "arc", "triangle", "text")


def draw(scale=1, text_at=(240, 240), text=True, only=None):
    """only: draw just these SHAPES (the per-shape masks for the controls)."""
    s = scale
    img = Image.new("L", (400 * s, 300 * s), 255)
    d = ImageDraw.Draw(img)

    def want(name):
        return only is None or name in only
    if want("square"):
        d.rectangle((40 * s, 40 * s, 160 * s, 160 * s), outline=0, width=6 * s)
        d.line((40 * s, 40 * s, 160 * s, 160 * s), fill=0, width=6 * s)
    if want("tick"):
        d.line((70 * s, 100 * s, 90 * s, 120 * s), fill=0, width=2 * s)
    if want("eye_outline"):
        d.ellipse((200 * s, 40 * s, 360 * s, 160 * s), outline=0, width=4 * s)
    if want("eye_ring"):
        d.ellipse((250 * s, 70 * s, 310 * s, 130 * s), fill=0)
        d.ellipse((265 * s, 85 * s, 295 * s, 115 * s), fill=255)
    if want("arc"):
        d.arc((40 * s, 180 * s, 200 * s, 280 * s), 180, 360, fill=0, width=3 * s)
    if want("triangle"):
        d.polygon([(230 * s, 200 * s), (380 * s, 220 * s), (300 * s, 290 * s)],
                  outline=0, width=5 * s)
    if text and want("text"):
        d.text((text_at[0] * s, text_at[1] * s), "Ruky", fill=0,
               font=ImageFont.load_default(size=28 * s))
    return img


VARIANTS = {
    "base": dict(),
    "no_text": dict(text=False),
    "text_free": dict(text_at=(80, 200)),
    "base_2x": dict(scale=2),
}

if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    for name, kw in VARIANTS.items():
        draw(**kw).save(out / f"{name}.png")
