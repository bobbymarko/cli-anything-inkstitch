"""Satin, split satin or fill for a column of a given width (P4-3).

Used by `element describe` (`width_advice` on satin columns) and written out
in the digitizing skill, section 2. The thresholds are the ones the rest of
the tool already uses, not new numbers:

* under 0.5 mm: too narrow to satin (the gate's width_min error,
  artifact/gate.py SATIN_MIN_WIDTH_MM) -> a running or bean stitch line;
  0.5-1 mm still sews as satin but narrow (the gate's width_narrow warning;
  widen it with pull compensation);
* up to 7 mm: plain satin; `params auto-spacing` picks its spacing
  (embroidery/spacing.py WIDE_FROM_MM);
* over 7 mm: split the stitches (`params auto-split`, Wilcom's 7 mm "to
  preserve the satin effect", spacing.AUTO_SPLIT_MAX_MM), or fill;
* over 12 mm unsplit: machines cut the stitch (the gate's width_max error,
  SATIN_MAX_WIDTH_MM).

Fill wins over split satin when the width varies a lot along the column
(skill section 2: "Width varies a lot, or > 8 mm -> fill stitch"): a split
satin's stitch length changes with the width, the fill's rows do not. "A lot"
is the widest interior point at least twice the narrowest, which is our
reading of the skill, not a measured value.
"""

from __future__ import annotations

from cli_anything_inkstitch.artifact.gate import (SATIN_MAX_WIDTH_MM, SATIN_MIN_WIDTH_MM,
                                                  SATIN_NARROW_WARN_MM)
from cli_anything_inkstitch.embroidery.spacing import AUTO_SPLIT_MAX_MM

VARIES_RATIO = 2.0


def advise(median_mm: float, narrowest_mm: float, widest_mm: float,
           split_mm: float | None = None) -> dict:
    """{choice, reason, next} for a satin column measured at these widths."""
    varies = narrowest_mm > 0 and widest_mm / narrowest_mm >= VARIES_RATIO
    if widest_mm < SATIN_MIN_WIDTH_MM:
        return {"choice": "running_stitch",
                "reason": f"at most {widest_mm:.1f} mm wide: too narrow for a satin face",
                "next": "params set --stitch-type running_stitch (or bean_stitch) on a centre line"}
    if widest_mm <= AUTO_SPLIT_MAX_MM:
        narrow = median_mm < SATIN_NARROW_WARN_MM
        return {"choice": "satin",
                "reason": f"{median_mm:.1f} mm wide: a plain satin"
                          + (" (narrow: widen it with pull_compensation_mm)" if narrow else ""),
                "next": "params auto-spacing"}
    if split_mm and split_mm <= AUTO_SPLIT_MAX_MM and not varies:
        return {"choice": "split_satin",
                "reason": f"up to {widest_mm:.1f} mm wide and already split at {split_mm:g} mm",
                "next": "params auto-spacing"}
    if varies:
        return {"choice": "fill",
                "reason": (f"width runs {narrowest_mm:.1f}-{widest_mm:.1f} mm: a split satin's "
                           "stitches would change length along it; a fill's rows do not"),
                "next": "redraw it as a closed filled shape (the two rails joined; there is "
                        "no engine satin-to-fill tool), then params set --stitch-type auto_fill"}
    hard = widest_mm > SATIN_MAX_WIDTH_MM
    return {"choice": "split_satin",
            "reason": (f"{widest_mm:.1f} mm wide: "
                       + ("over 12 mm a machine cuts the stitch; " if hard else "")
                       + f"split at {AUTO_SPLIT_MAX_MM:g} mm to keep the satin look, "
                         "or use a fill"),
            "next": "params auto-split, then params auto-spacing"}


def satin_advice(elem, mm_per_uu: float) -> dict | None:
    """advise() for one satin element (its two rails), or None without them.

    Widths are nearest-rail distances over the interior, as artifact/gate.py
    check_satin and `params auto-spacing` measure them; a split satin is judged
    by its split length (gate.split_length_mm).
    """
    from cli_anything_inkstitch.artifact.design_model import split_subpaths
    from cli_anything_inkstitch.artifact.gate import (flatten_path, point_to_poly_dist,
                                                      sample_poly)
    subs = split_subpaths(elem.get("d") or "")
    flat = [flatten_path(x) for x in subs[:2]]
    if len(flat) != 2 or any(len(f) < 2 for f in flat):
        return None
    widths = sorted(point_to_poly_dist(p, flat[1]) * mm_per_uu for p in sample_poly(flat[0], 24))
    inner = sorted(widths[1:-1]) if len(widths) > 4 else widths
    try:
        split = float(elem.get("{http://inkstitch.org/namespace}max_stitch_length_mm") or 0) or None
    except ValueError:
        split = None
    out = advise(widths[len(widths) // 2], inner[0], inner[-1], split)
    out["width_mm"] = {"median": round(widths[len(widths) // 2], 2),
                       "narrowest": round(inner[0], 2), "widest": round(inner[-1], 2)}
    return out
