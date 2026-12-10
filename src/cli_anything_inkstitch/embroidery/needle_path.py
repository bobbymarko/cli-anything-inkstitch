"""The thread a machine file lays down, per colour block (P2-7).

A machine file is a stream of frame moves. Drawing it command by command
misleads in two ways:

* every block in one colour hides which thread is where;
* formats with a short maximum move store a long stitch as jump(s) + stitch.
  pyembroidery's encoder splits any move whose x **or** y exceeds the
  writer's ``MAX_STITCH_DISTANCE`` (``EmbEncoder.interpolate_gap_stitches``
  compares each axis), e.g. 12.1 mm for DST. Drawn as jumps, a 14 mm satin
  stitch looks like bare travel.

So the path here follows the thread: from one needle drop to the next until a
trim, stop or colour change cuts it. A needle drop reached through jumps is

* ``"travel"`` when no axis of the move exceeds the format's limit: the
  encoder would not have split it, so the jumps are real travel and the
  thread lies across the fabric untrimmed;
* ``"split"`` when an axis exceeds it: a split stitch, or untrimmed travel
  that long. The file cannot tell those apart; with no trim the thread lies
  there either way, so it is drawn as thread.

Frame moves after a cut (no thread) are ``"jump"`` segments.
"""

from __future__ import annotations

import importlib
import math

# extension -> pyembroidery writer module whose MAX_STITCH_DISTANCE (0.1 mm)
# the encoder splits at. Read from the writer, not copied (CLAUDE.md rule 2).
_WRITERS = {
    "dst": "DstWriter", "exp": "ExpWriter", "jef": "JefWriter", "pes": "PesWriter",
    "pec": "PecWriter", "tbf": "TbfWriter", "u01": "U01Writer", "vp3": "Vp3Writer",
    "xxx": "XxxWriter", "pmv": "PmvWriter",
}

# Colours for blocks the file stores no thread for (DST has none).
PALETTE = ["#1f77b4", "#d62728", "#2ca02c", "#ff7f0e", "#9467bd", "#8c564b",
           "#e377c2", "#17becf"]


def split_limit_mm(fmt: str) -> float:
    """Longest move, per axis, the format's writer stores in one record."""
    name = _WRITERS.get(fmt.lower().lstrip("."))
    if name is None:
        return math.inf
    mod = importlib.import_module(f"pyembroidery.{name}")
    return getattr(mod, "MAX_STITCH_DISTANCE", math.inf) / 10.0


def read_pattern(path: str):
    import pyembroidery as pe

    from cli_anything_inkstitch.engine_output import JEF_READ_SETTINGS
    ext = str(path).rsplit(".", 1)[-1].lower()
    return pe.read(str(path), JEF_READ_SETTINGS if ext == "jef" else None)


def thread_blocks(pattern, fmt: str) -> list[dict]:
    """[{color, segments: [((x0, y0), (x1, y1), kind)]}] in mm, one per colour block.

    kind is "stitch", "split", "travel" or "jump" (see module doc).
    """
    import pyembroidery as pe

    limit = split_limit_mm(fmt)
    colors = [t.hex_color() for t in pattern.threadlist]
    blocks = [{"segments": []}]
    last = None          # last needle drop while the thread is uncut
    frame = None         # frame position
    jumped = False
    pending = []         # jumps while the thread is uncut: travel unless a cut follows
    for x, y, c in pattern.stitches:
        cmd = c & pe.COMMAND_MASK
        p = (x / 10.0, y / 10.0)
        if cmd == pe.STITCH:
            if last is not None:
                if not jumped:
                    kind = "stitch"
                elif max(abs(p[0] - last[0]), abs(p[1] - last[1])) > limit + 1e-6:
                    kind = "split"
                else:
                    kind = "travel"
                blocks[-1]["segments"].append((last, p, kind))
            elif frame is not None and frame != p:
                blocks[-1]["segments"].append((frame, p, "jump"))
            last, frame, jumped, pending = p, p, False, []
        elif cmd == pe.JUMP:
            if frame is not None and frame != p:
                if last is None:
                    blocks[-1]["segments"].append((frame, p, "jump"))
                else:
                    pending.append((frame, p, "jump"))
            frame, jumped = p, True
        elif cmd in (pe.TRIM, pe.STOP):
            blocks[-1]["segments"].extend(pending)
            last, jumped, pending = None, False, []
        elif cmd in (pe.COLOR_CHANGE, pe.NEEDLE_SET):
            blocks[-1]["segments"].extend(pending)
            pending = []
            if any(k != "jump" for _, _, k in blocks[-1]["segments"]):
                blocks.append({"segments": []})
            last, jumped = None, False
        elif cmd == pe.END:
            break
    out = [b for b in blocks if any(k != "jump" for _, _, k in b["segments"])]
    for i, b in enumerate(out):
        b["color"] = colors[i] if i < len(colors) else PALETTE[i % len(PALETTE)]
    return out
