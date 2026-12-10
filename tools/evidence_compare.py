"""Before/after evidence for a roadmap task (P2-5).

Decodes both versions of a design and saves, under docs/evidence/<TASK>/:

  compare.png   the whole design, before (left) and after (right), at one
                scale, drawn from the decoded machine file
  compare.json  `validate decode` of each side and the differences

Inputs may be SVGs (exported through the CLI with the engine first) or
machine files (DST, PES, JEF, ...). The drawing follows the thread, not the
file's commands: consecutive needle drops are joined unless a trim, colour
change or stop cuts the thread, so a long stitch a format stores as
jump + stitch (DST > ~12.1 mm) is drawn as the stitch it is, and untrimmed
travel shows (thin, dark grey). A file cannot tell an untrimmed travel over
12.1 mm from a split stitch, so that case is drawn as a stitch.
CLAUDE.md rule 4: look at the whole design.

Usage:
  python tools/evidence_compare.py --task P2-5 --before old.svg --after new.svg
  python tools/evidence_compare.py --task P2-5 --before a.dst --after b.dst [--out-dir DIR]
"""

from __future__ import annotations

import argparse
import json
import math
import shutil
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
MACHINE_EXTS = {"dst", "pes", "jef", "exp", "vp3", "xxx", "pec", "u01", "tbf"}
PALETTE = ["#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd", "#8c564b", "#e377c2", "#17becf"]
DIFF_KEYS = ("stitches", "jumps", "trims", "color_changes", "stops",
             "longest_stitch_mm", "longest_jump_mm", "longest_thread_mm")


def export_svg(svg: Path, work: Path, fmt: str) -> Path:
    from click.testing import CliRunner

    from cli_anything_inkstitch.cli import root
    copy = work / svg.name
    shutil.copy(svg, copy)
    proj = work / (svg.stem + ".json")
    out = work / f"{svg.stem}.{fmt}"
    run = CliRunner()
    r = run.invoke(root, ["--json", "document", "open", "--project", str(proj), "--svg", str(copy)])
    if r.exit_code:
        raise SystemExit(f"document open failed for {svg}: {r.output}")
    r = run.invoke(root, ["--json", "export", "file", "--project", str(proj), "--format", fmt,
                          "--out", str(out), "--no-engine-check"])
    if r.exit_code:
        raise SystemExit(f"export failed for {svg}: {r.output}")
    return out


def threads_of(path: Path) -> list[dict]:
    """[{color, segments: [((x0,y0),(x1,y1), travel?)]}] in mm, one per colour block."""
    import pyembroidery as pe

    from cli_anything_inkstitch.engine_output import JEF_READ_SETTINGS
    ext = path.suffix.lstrip(".").lower()
    pat = pe.read(str(path), JEF_READ_SETTINGS if ext == "jef" else None)
    colors = [t.hex_color() for t in pat.threadlist] or []
    blocks, ci = [{"color": None, "segments": []}], 0
    last, jumped = None, False
    for x, y, c in pat.stitches:
        cmd = c & pe.COMMAND_MASK
        p = (x / 10, y / 10)
        if cmd == pe.STITCH:
            if last is not None:
                blocks[-1]["segments"].append((last, p, jumped))
            last, jumped = p, False
        elif cmd == pe.JUMP:
            jumped = True
        elif cmd in (pe.TRIM, pe.STOP):
            last, jumped = None, False
        elif cmd in (pe.COLOR_CHANGE, pe.NEEDLE_SET):
            if blocks[-1]["segments"]:
                ci += 1
                blocks.append({"color": None, "segments": []})
            last, jumped = None, False
    for i, b in enumerate(blocks):
        b["color"] = colors[i] if i < len(colors) else PALETTE[i % len(PALETTE)]
    return [b for b in blocks if b["segments"]]


def draw(blocks, box, scale):
    from PIL import Image, ImageDraw
    x0, y0, x1, y1 = box
    img = Image.new("RGB", (max(1, int((x1 - x0) * scale)), max(1, int((y1 - y0) * scale))), "white")
    g = ImageDraw.Draw(img)
    for b in blocks:
        for a, c, travel in b["segments"]:
            pa = ((a[0] - x0) * scale, (a[1] - y0) * scale)
            pc = ((c[0] - x0) * scale, (c[1] - y0) * scale)
            # travel the thread lies across (no trim): thin and darker
            long_ = math.dist(a, c) > 12.1
            g.line([pa, pc], fill="#333333" if travel and not long_ else b["color"],
                   width=1 if travel and not long_ else 2)
    return img


def compare(before: Path, after: Path, out_dir: Path, fmt: str = "dst",
            labels=("before", "after"), width_px: int = 1600) -> dict:
    from PIL import Image, ImageDraw

    from cli_anything_inkstitch.engine_output import decode_machine_file
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        work = Path(d)
        files = []
        for i, src in enumerate((before, after)):
            side = work / labels[i]
            side.mkdir()
            ext = src.suffix.lstrip(".").lower()
            files.append(src if ext in MACHINE_EXTS else export_svg(src, side, fmt))
        decoded = [decode_machine_file(str(f)) for f in files]
        drawn = [threads_of(f) for f in files]
    pts = [q for blocks in drawn for b in blocks for s in b["segments"] for q in s[:2]]
    if not pts:
        raise SystemExit("neither side has any stitches")
    pad = 2.0
    box = (min(p[0] for p in pts) - pad, min(p[1] for p in pts) - pad,
           max(p[0] for p in pts) + pad, max(p[1] for p in pts) + pad)
    scale = (width_px / 2) / (box[2] - box[0])
    imgs = [draw(b, box, scale) for b in drawn]
    head = 28
    sheet = Image.new("RGB", (imgs[0].width * 2 + 12, imgs[0].height + head), "#888888")
    g = ImageDraw.Draw(sheet)
    for i, im in enumerate(imgs):
        x = i * (im.width + 12)
        sheet.paste(im, (x, head))
        g.text((x + 6, 6), f"{labels[i]}: {decoded[i]['stitches']} stitches, "
                           f"{decoded[i]['trims']} trims", fill="white")
    sheet.save(out_dir / "compare.png")
    diff = {k: round(decoded[1][k] - decoded[0][k], 2) for k in DIFF_KEYS}
    result = {"inputs": {labels[0]: str(before), labels[1]: str(after)}, "format": fmt,
              labels[0]: decoded[0], labels[1]: decoded[1], "difference": diff}
    (out_dir / "compare.json").write_text(json.dumps(result, indent=1, sort_keys=True) + "\n")
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--task", required=True, help="Roadmap id, e.g. P2-5")
    ap.add_argument("--before", required=True, type=Path)
    ap.add_argument("--after", required=True, type=Path)
    ap.add_argument("--format", default="dst", help="Export format for SVG inputs (default dst)")
    ap.add_argument("--out-dir", type=Path, default=None,
                    help="Default: docs/evidence/<TASK>/")
    a = ap.parse_args(argv)
    out = a.out_dir or REPO / "docs" / "evidence" / a.task
    res = compare(a.before, a.after, out, a.format)
    print(json.dumps({"out_dir": str(out), "difference": res["difference"]}, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
