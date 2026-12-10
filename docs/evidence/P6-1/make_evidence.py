"""P6-1 evidence: `font batch` fits each name of a list to a cap-front box.

Run from the repo root (needs the Ink/Stitch binary):
    python docs/evidence/P6-1/make_evidence.py
Writes out/ (one DST per name), sheet.png (each file's needle path, drawn
to one mm scale so the sizes compare) and summary.json.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

HERE = Path(__file__).parent
NAMES = ["BO", "Jo Ann", "McKenzie", "ALEXANDER", "Christopher"]
BOX = {"--max-width-mm": "100", "--max-height-mm": "20"}


def main():
    names = HERE / "names.txt"
    names.write_text("\n".join(NAMES) + "\n", encoding="utf-8")
    out = HERE / "out"
    for f in out.glob("*"):
        f.unlink()
    cmd = [sys.executable, "-m", "cli_anything_inkstitch", "--json", "font", "batch",
           "--font", "barstitch_bold", "--names", str(names), "--out-dir", str(out)]
    for k, v in BOX.items():
        cmd += [k, v]
    res = json.loads(subprocess.run(cmd, check=True, capture_output=True, text=True).stdout)
    for r in res["names"]:
        r["files"] = [Path(p).name for p in r["files"]]
    res["font_dir"] = Path(res["font_dir"]).name
    (HERE / "summary.json").write_text(json.dumps(res, indent=2) + "\n", encoding="utf-8")

    import pyembroidery as pe
    px_per_mm = 6
    rows = []
    for r in res["names"]:
        p = pe.read(str(out / r["files"][0]))
        x0, y0, x1, y1 = p.bounds()
        w, h = 110 * px_per_mm, 28 * px_per_mm
        im = Image.new("RGB", (w, h), "white")
        d = ImageDraw.Draw(im)
        bw, bh = 100 * px_per_mm, 20 * px_per_mm          # the box, dashed
        bx, by = (w - bw) // 2, (h - bh) // 2
        d.rectangle((bx, by, bx + bw, by + bh), outline=(200, 60, 60))
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        last = None
        for x, y, c in p.stitches:
            q = (w / 2 + (x - cx) / 10 * px_per_mm, h / 2 + (y - cy) / 10 * px_per_mm)
            if c & pe.COMMAND_MASK == pe.STITCH and last is not None:
                d.line([last, q], fill=(30, 70, 140), width=1)
            last = q if c & pe.COMMAND_MASK in (pe.STITCH, pe.JUMP) else None
        d.text((4, 2), f"{r['name']}: {r['scale_pct']} %, {r['width_mm']:.1f} x "
                       f"{r['height_mm']:.1f} mm", fill=(0, 0, 0))
        rows.append(im)
    sheet = Image.new("RGB", (rows[0].width, sum(i.height for i in rows)), "white")
    y = 0
    for im in rows:
        sheet.paste(im, (0, y))
        y += im.height
    sheet.save(HERE / "sheet.png")
    print(json.dumps({r["name"]: [r["scale_pct"], r["width_mm"], r["height_mm"], r["fits"]]
                      for r in res["names"]}, indent=1))


if __name__ == "__main__":
    main()
