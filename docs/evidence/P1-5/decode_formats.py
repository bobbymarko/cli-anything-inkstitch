"""P1-5: do trims and color changes survive export to DST / PES / JEF?

Run from the repo root: python docs/evidence/P1-5/decode_formats.py [OUT_DIR]
Exports each reference design through the CLI (`export file`) as CSV (the
engine's stitch plan: ground truth), DST, PES and JEF, decodes every file with
pyembroidery, and compares command counts and trim/color-change positions.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

import pyembroidery as pe

REPO = Path(__file__).resolve().parents[3]
FIX = REPO / "tests" / "fixtures" / "reference"
FORMATS = ["csv", "dst", "pes", "jef"]
NAMES = {pe.STITCH: "stitch", pe.JUMP: "jump", pe.TRIM: "trim", pe.COLOR_CHANGE: "color_change",
         pe.STOP: "stop", pe.END: "end", pe.COLOR_BREAK: "color_break", pe.SEQUIN_EJECT: "sequin"}


def cli(*args):
    r = subprocess.run([sys.executable, "-m", "cli_anything_inkstitch", "--json", *args],
                       capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(r.stdout + r.stderr)


# JEF has no trim command; the writer stores a trim as three zero-length jumps.
# pyembroidery's reader only finds them with these settings (its default drops
# zero jumps and calls every jump > 3 mm a trim). Pass --jef-default to see that.
JEF_AS_WRITTEN = {"trims": True, "trim_at": 3, "trim_distance": None}


def decode(path):
    if path.suffix == ".jef" and "--jef-default" not in sys.argv:
        pat = pe.read(str(path), JEF_AS_WRITTEN)
    else:
        pat = pe.read(str(path))
    cmds = [(x, y, c & pe.COMMAND_MASK) for x, y, c in pat.stitches]
    count = Counter(NAMES.get(c, str(c)) for _x, _y, c in cmds)
    # Each event is keyed by how many STITCH records precede it: independent of the
    # coordinate origin, which formats place differently (PES centres its own frame).
    events = {"trim": [], "color_change": []}
    n_st = 0
    for x, y, c in cmds:
        if c == pe.STITCH:
            n_st += 1
        elif c == pe.TRIM:
            events["trim"].append(n_st)
        elif c == pe.COLOR_CHANGE:
            events["color_change"].append(n_st)
    return {"counts": dict(count), "events": events, "threads": len(pat.threadlist)}


def matched(ref, got, tol=2):
    """How many reference events have one of the same kind within tol stitches of it in the
    sequence (a format may add a tie-in stitch or two around a trim)."""
    left = list(got)
    hit = 0
    for p in ref:
        j = next((k for k, q in enumerate(left) if abs(p - q) <= tol), None)
        if j is not None:
            hit += 1
            left.pop(j)
    return hit


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = Path(args[0]).resolve() if args else None
    report = {}
    with tempfile.TemporaryDirectory() as td:
        td = Path(td)
        for svg in sorted(FIX.glob("*.svg")):
            name = svg.stem
            work = td / name
            work.mkdir()
            shutil.copy(svg, work / svg.name)
            proj = work / f"{name}.json"
            cli("document", "open", "--svg", str(work / svg.name), "--project", str(proj))
            dec = {}
            for fmt in FORMATS:
                f = work / f"{name}.{fmt}"
                cli("export", "file", "--project", str(proj), "--format", fmt, "--out", str(f))
                dec[fmt] = decode(f)
                if out:
                    (out / name).mkdir(parents=True, exist_ok=True)
                    shutil.copy(f, out / name / f.name)
            ref = dec["csv"]["events"]
            row = {}
            for fmt in FORMATS:
                d = dec[fmt]
                row[fmt] = {
                    "stitch": d["counts"].get("stitch", 0), "jump": d["counts"].get("jump", 0),
                    "trim": d["counts"].get("trim", 0), "color_change": d["counts"].get("color_change", 0),
                    "stop": d["counts"].get("stop", 0), "threads": d["threads"],
                    "plan_trims_found": matched(ref["trim"], d["events"]["trim"]),
                    "plan_color_changes_found": matched(ref["color_change"], d["events"]["color_change"]),
                }
            report[name] = row
    print(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()
