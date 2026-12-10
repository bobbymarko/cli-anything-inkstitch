"""Satin zigzag spacing chosen from column width (P4-1).

The engine reads ONE spacing per satin element:
``lib/elements/satin_column.py SatinColumn.zigzag_spacing`` =
``max(get_float_param("zigzag_spacing_mm", 0.4), 0.01)``. It cannot vary the
spacing along a column, so this module picks one value per element from the
column's median width (the same nearest-rail measure as
``artifact/gate.py check_satin``), the way commercial "auto spacing" does per
object:

* Hatch help, "Satin outlines": "Where it is very narrow, stitches need to be
  less dense because too many needle penetrations can damage the fabric."
* Wilcom EmbroideryStudio help, "Apply satin stitch with auto spacing": in
  narrow columns "stitch density may be too great and needle penetrations
  damage the fabric" (open to about 110-115 %); if a shape is too wide,
  "stitches may be loose or fail to cover" (close to about 85-90 %). Its
  worked example: a 4 mm column at 0.4 mm.

Neither vendor publishes its width table (it is an image in Wilcom's help),
so the bands below are starting points, not measurements: the vendors'
direction and percentages, put on the width bands the digitizing skill
already uses (section 2). The thread offsets are Wilcom's (its "Thickness"
table: normal +0.01, thicker +0.03, finer -0.03, very fine -0.06), taken
relative to normal. Change a number only with a sew-out behind it.
"""

from __future__ import annotations

ENGINE_DEFAULT_MM = 0.4      # satin_column.py zigzag_spacing default

# (width below which the band applies, spacing as a share of the base).
# Hatch/Wilcom direction: narrow opens, wide closes.
NARROW_BELOW_MM = 1.5        # skill section 2 calls 1-3 mm narrow; 1.5 mm is the usual minimum
                             # satin width in digitizing guides (e.g. embroideryhoopstore's Hatch guide)
NARROW_SHARE = 1.125         # Wilcom: open narrow columns to about 110-115 %
WIDE_FROM_MM = 7.0           # skill section 2: rope risk from ~8 mm; the same guides cap satin at 7 mm
WIDE_SHARE = 0.9             # Wilcom: close wide columns to about 85-90 %; its auto-spacing example uses 90 %

# thread weight -> offset in mm, from Wilcom's thickness table minus its
# normal-thread (A) value of +0.01
THREAD_OFFSET_MM = {40: 0.0, 30: 0.02, 60: -0.04, 100: -0.07}

# P4-2: Wilcom's Auto Split help: "Use a length of 7.00 mm to preserve the
# satin effect" (EmbroideryStudio, "Split satin stitches"). Used by
# `params auto-split` and embroidery/wide_shapes.py.
AUTO_SPLIT_MAX_MM = 7.0

MIN_MM = 0.3                 # skill section 4: below 0.3 thread builds up at the edges
MAX_MM = 0.6                 # skill section 4: above 0.6 it no longer reads as satin


def band(width_mm: float) -> str:
    if width_mm < NARROW_BELOW_MM:
        return "narrow"
    if width_mm >= WIDE_FROM_MM:
        return "wide"
    return "standard"


def spacing_for(width_mm: float, *, base_mm: float = ENGINE_DEFAULT_MM,
                thread_weight: int = 40, percent: float = 100.0) -> float:
    """Zigzag spacing (mm, peak to peak) for a column of this width.

    ``percent`` scales the result like Wilcom's Auto Spacing percentage
    (above 100 opens, below closes).
    """
    if thread_weight not in THREAD_OFFSET_MM:
        raise ValueError(f"thread weight {thread_weight} not in {sorted(THREAD_OFFSET_MM)}")
    share = {"narrow": NARROW_SHARE, "wide": WIDE_SHARE}.get(band(width_mm), 1.0)
    s = (base_mm * share + THREAD_OFFSET_MM[thread_weight]) * percent / 100.0
    return round(min(MAX_MM, max(MIN_MM, s)), 2)
