"""P6-5 evidence: the P5-4 SUMMIT cap logo in three colorways.

Copies docs/evidence/P5-4/out/summit.svg into a scratch project, saves a
brand with three colorways, runs `colorway export --formats dst,pes
--threadlist`, then draws each DST's stitches in the colours the engine's
threadlist gives each block (DST itself carries no colours), on a cap-colour
background, side by side in colorways.png. summary.json holds the payload.

Run from the repo root: python docs/evidence/P6-5/run_colorways.py
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE.parent / "P5-4" / "out" / "summit.svg"
BRAND = "Summit Outfitters"
COLORWAYS = [   # (name, slot threads in sewing order: blue, orange, white; cap colour)
    ("Original", ["Summit Navy=#0f4678@1843", "Summit Orange=#f38b1c@1955",
                  "Snow=#ecece6@1804"], "#2b2b2b"),
    ("On navy cap", ["Madeira Polyneon:1801", "Summit Orange=#f38b1c@1955",
                     "Sky=#8fb8de@1832"], "#1b2a4a"),
    ("Tone on tone", ["Stone=#b9b2a3@1882", "Stone=#b9b2a3@1882",
                      "Bone=#e7e0cf@1971"], "#5c5446"),
]


def cli(*args):
    r = subprocess.run([shutil.which("cli-anything-inkstitch"), "--json", *args],
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"{' '.join(args)}\n{r.stdout}\n{r.stderr}")
    return json.loads(r.stdout) if r.stdout.strip() else {}


def block_colors(threadlist: Path) -> list[str]:
    lines = threadlist.read_text(encoding="utf-8", errors="replace").splitlines()
    i = lines.index("Thread Order") + 3
    out = []
    while i < len(lines) and lines[i].strip():
        out.append(re.search(r"\((#[0-9a-f]{6})\)\s*$", lines[i]).group(1))
        i += 1
    return out


def draw(dst: Path, colors: list[str], bg: str, size=600):
    import pyembroidery as pe
    from PIL import Image, ImageDraw
    pat = pe.read(str(dst))
    xs = [x for x, _y, _c in pat.stitches]
    ys = [y for _x, y, _c in pat.stitches]
    x0, y0, w, h = min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
    s = (size - 40) / max(w, h)
    img = Image.new("RGB", (size, size), bg)
    d = ImageDraw.Draw(img)
    block, prev = 0, None
    for x, y, c in pat.stitches:
        cmd = c & pe.COMMAND_MASK
        p = (20 + (x - x0) * s, 20 + (y - y0) * s)
        if cmd == pe.COLOR_CHANGE:
            block, prev = block + 1, None
        elif cmd == pe.STITCH:
            if prev is not None:
                d.line([prev, p], fill=colors[min(block, len(colors) - 1)], width=2)
            prev = p
        else:
            prev = None
    return img


def main():
    from PIL import Image, ImageDraw
    work = Path(tempfile.mkdtemp(prefix="p6-5-"))
    os.environ["XDG_CONFIG_HOME"] = str(work / "xdg")
    os.environ["INKSCAPE_PROFILE_DIR"] = str(work / "inkscape")
    svg = work / "summit.svg"
    shutil.copy(SRC, svg)
    proj = work / "summit.json"
    cli("document", "open", "--project", str(proj), "--svg", str(svg))
    slots = cli("colorway", "slots", "--project", str(proj))["slots"]
    cli("brand", "create", "--name", BRAND, "--thread", "Summit Navy=#0f4678@1843",
        "--thread", "Summit Orange=#f38b1c@1955")
    for name, threads, _bg in COLORWAYS:
        cli("colorway", "add", "--brand", BRAND, "--name", name,
            *[a for t in threads for a in ("--thread", t)])
    out = work / "out"
    res = cli("colorway", "export", "--project", str(proj), "--brand", BRAND,
              "--formats", "dst,pes", "--out-dir", str(out), "--threadlist")
    tiles = []
    for (name, _t, bg), row in zip(COLORWAYS, res["colorways"]):
        stem = Path(next(f["path"] for f in row["files"] if f["path"].endswith(".dst"))).stem
        cols = block_colors(out / f"{stem}_threadlist.txt")
        row["block_colors"] = cols
        tile = draw(out / f"{stem}.dst", cols, bg)
        ImageDraw.Draw(tile).text((10, 5), name, fill="#ffffff")
        tiles.append(tile)
        shutil.copy(out / f"{stem}_threadlist.txt", HERE / f"{stem}_threadlist.txt")
    sheet = Image.new("RGB", (600 * len(tiles), 600), "#ffffff")
    for i, t in enumerate(tiles):
        sheet.paste(t, (600 * i, 0))
    sheet.save(HERE / "colorways.png")
    for r in res["colorways"]:
        for f in r["files"]:
            f["path"] = Path(f["path"]).name
    (HERE / "summary.json").write_text(json.dumps(
        {"slots": slots, "colorways": res["colorways"]}, indent=2) + "\n", encoding="utf-8")
    shutil.rmtree(work)
    print(json.dumps({r["colorway"]: [f.get("stitches") for f in r["files"]]
                      for r in res["colorways"]}))


if __name__ == "__main__":
    main()
