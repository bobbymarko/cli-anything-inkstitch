"""The trim rule on its own: plain geometry, no lxml, no Ink/Stitch.

One copy of the decision, shared by `tools optimize-trims` (embroidery/trims.py) and the
satin-lettering pipeline that plans fonts outside this repo, so the sheets it judges and
the files people sew make the same keep/strip calls.

Rule (Bobby 2026-12-19, after the thin "travel lines" on slab serifs): a walk between two
elements is left untrimmed only where it can't be seen, i.e. later stitching covers it, or it
is a hop of at most ``min_jump_mm`` (default 0.5 mm, inside the thread's own width). A walk
across open fabric or over finished stitching keeps its trim however short it is: a 1.5 mm
walk between two serif feet reads as a thin line.

Points are (x, y) in any one unit; ``px_per_mm`` converts that unit to millimetres.
"""

from __future__ import annotations

import math

MIN_JUMP_MM = 0.5
COVER_FRACTION = 0.8
SAMPLES = 9


def point_in_rings(pt, rings) -> bool:
    x, y = pt
    inside = False
    for ring in rings:
        for (x1, y1), (x2, y2) in zip(ring, ring[1:]):
            if (y1 > y) != (y2 > y):
                if x1 + (y - y1) / (y2 - y1) * (x2 - x1) > x:
                    inside = not inside
    return inside


def satin_ring(rail_a, rail_b):
    """The fabric a satin column covers: rail A out, rail B back."""
    if len(rail_a) < 2 or len(rail_b) < 2:
        return []
    ring = list(rail_a) + list(reversed(rail_b))
    return [ring + [ring[0]]]


def decide(exit_, entry, later_rings, *, px_per_mm: float = 1.0,
           min_jump_mm: float = MIN_JUMP_MM, cover_fraction: float = COVER_FRACTION,
           samples: int = SAMPLES) -> dict:
    """keep/strip for the trim after an element that ends at ``exit_`` when the next starts at ``entry``.

    ``later_rings``: coverage rings of every element sewn after this one (the next included)."""
    jump_mm = math.dist(exit_, entry) / px_per_mm
    rec = {"jump_mm": round(jump_mm, 2)}
    if jump_mm <= min_jump_mm:
        return {**rec, "action": "strip", "reason": f"short jump ({jump_mm:.1f}mm)"}
    covered = sum(point_in_rings((exit_[0] + k / (samples + 1) * (entry[0] - exit_[0]),
                                  exit_[1] + k / (samples + 1) * (entry[1] - exit_[1])), later_rings)
                  for k in range(1, samples + 1))
    if covered >= samples * cover_fraction:
        return {**rec, "action": "strip", "reason": f"jump covered by later stitching ({covered}/{samples} samples)"}
    return {**rec, "action": "keep", "reason": f"crosses open fabric ({samples - covered}/{samples} exposed)"}


def decide_any(exits, entries, later_rings, **kw) -> dict:
    """Same rule when the exact needle positions aren't known, e.g. a satin column ends on whichever rail its last
    zigzag lands on: try every candidate walk and keep the trim if ANY of them would show."""
    recs = [decide(x, e, later_rings, **kw) for x in exits for e in entries]
    keep = [r for r in recs if r["action"] == "keep"]
    return max(keep or recs, key=lambda r: r["jump_mm"])


def satin_ends(rail_a, rail_b):
    """Candidate (entries, exits) of a satin column: it starts across its first rung and ends across its last.
    Rail B may be drawn in either direction, so its ends are paired with rail A's by distance."""
    b0, b1 = rail_b[0], rail_b[-1]
    if math.dist(rail_a[0], b1) + math.dist(rail_a[-1], b0) < math.dist(rail_a[0], b0) + math.dist(rail_a[-1], b1):
        b0, b1 = b1, b0
    return [rail_a[0], b0], [rail_a[-1], b1]


def plan_from_runs(runs, rings, **kw) -> list[dict]:
    """The rule on REAL needle positions: ``runs[i]`` = the stitches of element i from a pass sewn with no trims and
    no collapsing (Ink/Stitch then starts each satin at its own nearest point, often mid-column, so rail ends are a
    poor guess); ``rings[i]`` = the fabric element i covers. Returns one decision per gap (element i -> i + 1)."""
    out = []
    for i in range(len(runs) - 1):
        later = [q for rr in rings[i + 1:] for q in rr]
        out.append(decide(tuple(runs[i][-1]), tuple(runs[i + 1][0]), later, **kw))
    return out
