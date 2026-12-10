"""Crowded penetrations on the inside of tight satin curves (P4-5).

The engine already shortens stitches where a rail's penetrations crowd:
``lib/elements/satin_column.py SatinColumn.inset_short_stitches_sawtooth``
insets a stitch end by ``short_stitch_inset`` (percent of the stitch, default
"15", capped at 50) when it would land within ``short_stitch_distance_mm``
(default 0.25) of the previous end on that rail. Several values ("15 30") are
used in turn for consecutive short stitches.

One level is not enough on the tightest curves. Measured on a 270 deg arc,
3 mm wide, no underlay (docs/evidence/P4-5/):

    inner radius  inset "15"           inset "15 30"
    5 mm          0 gaps < 0.2 mm      0
    2 mm          0                    0
    1.5 mm        0                    0
    1 mm          16 of 46 (min 0.14)  0 (min 0.47)
    0.5 mm        24 of 40 (min 0.11)  0 (min 0.46)

with the same stitch count. So the fix is the engine's own second level,
written only where the plan shows the first one failing.

The measure: a satin's top-layer stitches run rail to rail, so stitch ends
alternate rails; the distance between ends two apart is the spacing of
penetrations along one rail. Known answer: a straight 3.5 mm column at
0.4 mm spacing measures 0.4 mm everywhere (tests/test_short_stitch.py).
"""

from __future__ import annotations

import math

# Penetrations closer than this on one rail are crowded: the engine's own
# trigger (short_stitch_distance_mm default 0.25) less a 0.05 mm margin, since
# ends the engine left alone sit at ~0.25 mm (0.249 measured on a 5 mm arc).
CROWDED_MM = 0.2
# Same-rail ends closer than this are a retrace (lock stitches), not zigzag.
RETRACE_MM = 0.02
TWO_LEVEL_INSET = "15 30"       # the engine default, then twice it for the next in a row
STRONG_INSET = "25 50"          # next try; 50 is the engine's cap


def same_side_gaps(points_mm, min_stitch_mm: float) -> list[float]:
    """Penetration spacing along each rail of one satin's plan (mm).

    ``points_mm``: the element's needle points in order. Stitches shorter than
    ``min_stitch_mm`` (underlay, locks, travel within the column) are not
    top-layer zigzag and are left out.
    """
    ends = [b for a, b in zip(points_mm, points_mm[1:]) if math.dist(a, b) >= min_stitch_mm]
    gaps = [math.dist(x, y) for x, y in zip(ends, ends[2:])]
    # An end that lands back on the end two before is a retrace, not zigzag:
    # the half-stitch lock runs out and back along one line ("0 0.5 1 0.5 0",
    # steps up to 1.5 mm, long enough to pass min_stitch_mm). Zigzag always
    # advances along the rail, so its gaps are never ~0.
    return [g for g in gaps if g >= RETRACE_MM]


def crowded(gaps: list[float], limit_mm: float = CROWDED_MM) -> int:
    return sum(1 for g in gaps if g < limit_mm)


# Underlay is sewn before the top layer and is not part of the zigzag the
# inset acts on (inset_short_stitches_sawtooth runs on the top layer's pairs
# only), so the measuring copy turns it off: its stitches would otherwise mix
# into the same-rail sequence. Readers: lib/elements/satin_column.py
# center_walk_underlay / contour_underlay / zigzag_underlay.
_UNDERLAY_OFF = ("center_walk_underlay", "contour_underlay", "zigzag_underlay")


def measure_element(binary: str, svg_path: str, sid: str, mm_per_unit: float,
                    min_stitch_mm: float, inset: str | None) -> dict:
    """Plan satin ``sid`` alone from ``svg_path`` with ``inset`` as its
    short_stitch_inset (None = as the document has it) and report the crowded
    same-rail gaps of its top layer.

    The plan is the engine's own (stitch_plan_preview with the one id). The
    document is copied; ``svg_path`` is not changed.
    """
    import tempfile
    from pathlib import Path

    from lxml import etree

    from cli_anything_inkstitch.artifact.design_model import _render_plan, extract_stitch_blocks
    from cli_anything_inkstitch.svg.attrs import qname

    tree = etree.parse(svg_path)
    elem = tree.getroot().find(f".//*[@id='{sid}']")
    if elem is None:
        raise ValueError(f"no element {sid!r}")
    for name in _UNDERLAY_OFF:
        elem.set(qname(name), "False")
    if inset is not None:
        elem.set(qname("short_stitch_inset"), inset)
    with tempfile.TemporaryDirectory(prefix="short-stitch-") as td:
        copy = Path(td) / Path(svg_path).name
        tree.write(str(copy), xml_declaration=True, encoding="utf-8")
        blocks = extract_stitch_blocks(_render_plan(binary, str(copy), [sid]))["blocks"]
    pts = [(x * mm_per_unit, y * mm_per_unit)
           for b in blocks for path in b["paths"] for x, y in path]
    gaps = same_side_gaps(pts, min_stitch_mm)
    return {"crowded": crowded(gaps), "min_gap_mm": round(min(gaps), 3) if gaps else None,
            "stitches": len(pts)}
