"""Cap size and placement limits (P3-2), read by `validate lint`.

Starting points, not laws (WHITEPAPER principle 7): every number is a
tunable default with its source, and a project overrides it through the
context keys in OVERRIDE_KEYS (`document set-context --set cap_max_height_mm=55`).
Ink/Stitch has no notion of caps, so none of this is an engine fact.

Sources (checked 2026-12-10):
* Height: BERNINA "JEI E 16 Cap Embroidery": measure bill to crown curve,
  subtract 1 in; no more than 2.10-2.25 in on a standard cap, 2.0 in on a
  low-profile cap. Melco's cap guide uses the same rule. WHITEPAPER 3.1 uses
  2.1 in / 53 mm. Structured and trucker fronts take the conservative 2.1 in;
  unstructured (usually low-profile) 2.0 in. Beanie: no source found; 2.0 in
  is an assumption for a folded cuff. Tune it.
* Width: depends on frame and machine (BERNINA, Melco). OTTO Cap lists a cap
  front maximum of 4.5 in wide, used for the ~180 degree standard frame. For a
  ~270 degree wide-angle driver, 5.5 in (a supplier's front imprint area) is
  the front-only default; wrapping toward the sides needs the machine's own
  sewing-field spec. Flat-hooped caps are limited by the hoop (`hoop` check).
* Bill gap: BERNINA: the design's bottom sits 3/8 to 1/2 in above the seam
  between front and bill; below 3/8 in (9.5 mm) warns. The gap is how the
  operator places the design, so it comes from context `cap_bill_gap_mm`.
"""

from __future__ import annotations

IN = 25.4

MAX_HEIGHT_MM = {
    "structured": round(2.1 * IN, 1),     # 53.3
    "trucker": round(2.1 * IN, 1),
    "unstructured": round(2.0 * IN, 1),   # 50.8, low profile
    "beanie": round(2.0 * IN, 1),         # assumption, see module doc
}
MAX_WIDTH_MM = {
    "standard": round(4.5 * IN, 1),       # 114.3
    "wide-angle": round(5.5 * IN, 1),     # 139.7, front only
}
MIN_BILL_GAP_MM = round(3 / 8 * IN, 1)    # 9.5

OVERRIDE_KEYS = ("cap_max_height_mm", "cap_max_width_mm", "cap_min_bill_gap_mm")


def _num(ctx: dict, key: str, default):
    v = ctx.get(key)
    if v in (None, ""):
        return default
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def limits(ctx: dict) -> dict | None:
    """The limits that apply to this project, or None when it is not a cap."""
    style, frame = ctx.get("cap_style"), ctx.get("cap_frame")
    if not style and not frame:
        return None
    return {
        "cap_style": style, "cap_frame": frame,
        "max_height_mm": _num(ctx, "cap_max_height_mm",
                              MAX_HEIGHT_MM.get(style or "structured")),
        "max_width_mm": _num(ctx, "cap_max_width_mm", MAX_WIDTH_MM.get(frame)),
        # a beanie has no bill
        "min_bill_gap_mm": None if style == "beanie" else
        _num(ctx, "cap_min_bill_gap_mm", MIN_BILL_GAP_MM),
        "bill_gap_mm": None if style == "beanie" else _num(ctx, "cap_bill_gap_mm", None),
    }


def findings(width_mm: float, height_mm: float, ctx: dict, make) -> list[dict]:
    """Warnings for a design of this size; `make` is gate._finding."""
    lim = limits(ctx)
    if lim is None:
        return []
    out = []
    what = lim["cap_style"] or "cap"
    if lim["max_height_mm"] and height_mm > lim["max_height_mm"]:
        out.append(make("warning", "design", "cap_height",
                        f"design is {height_mm:.1f} mm tall; a {what} front takes about "
                        f"{lim['max_height_mm']:g} mm (taller distorts over the crown curve)",
                        height_mm=round(height_mm, 1), limit_mm=lim["max_height_mm"]))
    if lim["max_width_mm"] and width_mm > lim["max_width_mm"]:
        out.append(make("warning", "design", "cap_width",
                        f"design is {width_mm:.1f} mm wide; a {lim['cap_frame']} cap frame "
                        f"takes about {lim['max_width_mm']:g} mm across the front",
                        width_mm=round(width_mm, 1), limit_mm=lim["max_width_mm"]))
    gap, gmin = lim["bill_gap_mm"], lim["min_bill_gap_mm"]
    if gap is not None and gmin is not None and gap < gmin:
        out.append(make("warning", "design", "cap_bill_gap",
                        f"design bottom is {gap:g} mm above the bill seam; keep at least "
                        f"{gmin:g} mm (the presser foot rides the seam)",
                        bill_gap_mm=gap, limit_mm=gmin))
    return out
