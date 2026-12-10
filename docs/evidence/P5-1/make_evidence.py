"""P5-1 evidence: `document import-image` on three known-answer rasters.

Run from the repo root:  python docs/evidence/P5-1/make_evidence.py
Needs Inkscape on PATH (the independent renderer used as the control).

Inputs are drawn from shapes whose true outlines are known:
  badge.png  -- an SVG badge (frame, star, "ACME") rendered by Inkscape,
                transparent background, anti-aliased
  badge.jpg  -- the same, flattened on white, JPEG quality 60
  ring.jpg   -- red ring + blue box, supersampled, JPEG quality 70
For each: the import payload, a preview sheet (source | color-reduced |
traced), and an Inkscape render of the traced SVG, classified back to the
layer colors, compared with our own rasterizer (rasterize_layers) -- the
check that the fidelity number measures what it claims to.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from click.testing import CliRunner
from PIL import Image, ImageDraw

from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.trace import image_import as ii

HERE = Path(__file__).parent

BADGE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="600" height="400" viewBox="0 0 600 400">
<rect x="20" y="40" width="560" height="320" rx="60" fill="#1f3a68"/>
<rect x="45" y="65" width="510" height="270" rx="40" fill="#f2c230"/>
<polygon points="300,90 318,140 372,140 328,172 345,224 300,193 255,224 272,172 228,140 282,140" fill="#c62828"/>
<text x="300" y="310" font-family="DejaVu Sans" font-weight="bold" font-size="80" text-anchor="middle" fill="#1f3a68">ACME</text>
</svg>"""


def make_inputs(tmp: Path) -> dict:
    (tmp / "badge.svg").write_text(BADGE_SVG, encoding="utf-8")
    subprocess.run(["inkscape", str(tmp / "badge.svg"), "-o", str(tmp / "badge.png"),
                    "-w", "600"], check=True, capture_output=True)
    Image.open(tmp / "badge.png").convert("RGB").save(tmp / "badge.jpg", quality=60)
    ss = 4
    im = Image.new("RGB", (400 * ss, 300 * ss), "white")
    d = ImageDraw.Draw(im)
    d.ellipse([v * ss for v in (20, 20, 280, 280)], fill=(200, 30, 30))
    d.ellipse([v * ss for v in (90, 90, 210, 210)], fill="white")
    d.rectangle([v * ss for v in (250, 100, 380, 200)], fill=(20, 40, 160))
    im.resize((400, 300), Image.LANCZOS).save(tmp / "ring.jpg", quality=70)
    return {"badge.png": 90, "badge.jpg": 90, "ring.jpg": 80}


def inkscape_classes(svg: Path, size, layer_rgbs):
    """Render with Inkscape, give each pixel its nearest layer color (0 = fabric)."""
    out = svg.with_suffix(".render.png")
    subprocess.run(["inkscape", str(svg), "-o", str(out), "-w", str(size[0]),
                    "-b", "white"], check=True, capture_output=True)
    ink = np.asarray(Image.open(out).convert("RGB")).astype(int)
    cols = [(255, 255, 255)] + list(layer_rgbs)
    d = np.stack([((ink - np.array(c)) ** 2).sum(-1) for c in cols])
    return d.argmin(0), out


def main():
    summary = {}
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        for name, width in make_inputs(tmp).items():
            stem = name.replace(".", "_")
            proj = tmp / f"{stem}.json"
            res = CliRunner().invoke(root, [
                "--json", "document", "import-image", "--project", str(proj),
                "--image", str(tmp / name), "--width-mm", str(width),
                "--preview", str(HERE / f"{stem}_preview.png")])
            assert res.exit_code == 0, res.output
            payload = json.loads(res.output)
            svg = Path(payload["svg"])
            (HERE / f"{stem}.svg").write_bytes(svg.read_bytes())
            # control: Inkscape's render vs our rasterizer, same document
            from lxml import etree
            tree = etree.parse(str(svg))
            src = Image.open(tmp / name)
            kd = float(tree.getroot().get("viewBox").split()[3]) / src.size[1]
            mine = np.asarray(ii.rasterize_layers(tree, kd, src.size))
            rgbs = [tuple(int(x["color"][i:i + 2], 16) for i in (1, 3, 5))
                    for x in payload["layers"]]
            theirs, _render = inkscape_classes(svg, src.size, rgbs)
            payload["control_inkscape_vs_rasterizer"] = round(
                float((mine == theirs).mean()), 4)
            for k in ("project", "svg", "preview"):
                payload.pop(k, None)
            summary[name] = payload
            print(name, json.dumps(payload["fidelity"]),
                  "control", payload["control_inkscape_vs_rasterizer"])

        # smoothing: the same badge traced unsmoothed vs default, rendered 4x
        crops = []
        for sp in (0.0, ii.SMOOTH_PX):
            tree, _kd, _r = ii.import_image(tmp / "badge.png", colors=6,
                                            width_mm=90, overlap_mm=0.3,
                                            smooth_px=sp)
            p = tmp / f"s{sp}.svg"
            tree.write(str(p))
            png = tmp / f"s{sp}.png"
            subprocess.run(["inkscape", str(p), "-o", str(png), "-w", "2400",
                            "-b", "white"], check=True, capture_output=True)
            crops.append(Image.open(png).crop((600, 920, 1320, 1280)))
            summary.setdefault("smoothing_curve_count", {})[str(sp)] = sum(
                e.get("d").count("C") for e in tree.getroot().iter(f"{{{ii.SVG_NS}}}path"))
        sheet = Image.new("RGB", (2 * 720 + 10, 360), (128, 128, 128))
        for k, c in enumerate(crops):
            sheet.paste(c, (k * 730, 0))
        sheet.save(HERE / "smoothing_off_vs_on.png")
    (HERE / "summary.json").write_text(json.dumps(summary, indent=2) + "\n",
                                       encoding="utf-8")


if __name__ == "__main__":
    main()
