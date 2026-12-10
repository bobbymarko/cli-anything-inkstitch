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

import math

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

# P3-5 small cap text. Sources: Printful's hat guide (letters at least
# 0.25 in = 6.35 mm tall on a cap); WHITEPAPER 3.1 and the digitization skill
# section 5 (center-walk underlay for thin satin, 1-3 mm; contour/zigzag
# crowd a narrow column); skill section 12 (satin needs > 1 mm width).
MIN_TEXT_MM = round(0.25 * IN, 2)         # 6.35
CENTER_WALK_MAX_MM = 2.0                  # columns narrower than this: center walk
MIN_COLUMN_MM = 1.0                       # narrower: widen
# The pull comp that only offsets the fabric's pull-in (skill fabric table:
# twill 0.1-0.2 mm, knit 0.3-0.4 mm; the cap presets use 0.2 / 0.35). Anything
# above it widens the column. Override: context cap_fabric_pull_comp_mm.
FABRIC_PULL_COMP_MM = {"beanie": 0.35}
FABRIC_PULL_COMP_DEFAULT_MM = 0.2

OVERRIDE_KEYS = ("cap_max_height_mm", "cap_max_width_mm", "cap_min_bill_gap_mm",
                 "cap_min_text_mm", "cap_fabric_pull_comp_mm")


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


def _median_width_mm(obj: dict, scale: float) -> float | None:
    """Median nearest-rail distance, like artifact/gate.py check_satin."""
    from cli_anything_inkstitch.artifact.gate import (
        flatten_path,
        point_to_poly_dist,
        sample_poly,
    )
    rails = obj.get("rails") or []
    if len(rails) != 2:
        return None
    a, b = (flatten_path(r) for r in rails)
    if len(a) < 2 or len(b) < 2:
        return None
    w = sorted(point_to_poly_dist(p, b) * scale for p in sample_poly(a, 24))
    return w[len(w) // 2] if w else None


def _first_float(v) -> float:
    try:
        return float(str(v or "0").split()[0])
    except ValueError:
        return 0.0


def _true(v) -> bool:
    return str(v or "").lower() in ("true", "1", "yes")


def text_findings(root, design: dict, scale: float, uu_per_mm: float, ctx: dict,
                  make) -> list[dict]:
    """Small cap lettering (P3-5): one finding per lettering group and check."""
    if limits(ctx) is None:
        return []
    from cli_anything_inkstitch.lint import lettering_heights
    min_text = _num(ctx, "cap_min_text_mm", MIN_TEXT_MM)
    fabric_pc = _num(ctx, "cap_fabric_pull_comp_mm",
                     FABRIC_PULL_COMP_MM.get(ctx.get("cap_style"), FABRIC_PULL_COMP_DEFAULT_MM))
    by_id = {o["id"]: o for o in design.get("objects", []) if o.get("kind") == "satin"}
    out = []
    for g, cap_h in lettering_heights(root, uu_per_mm):
        gid = g.get("id")
        label = g.get("{http://www.inkscape.org/namespaces/inkscape}label") or ""
        if cap_h < min_text:
            out.append(make("warning", gid, "cap_text_small",
                            f"lettering \"{label}\" is {cap_h:.1f} mm tall; on a cap keep "
                            f"letters at least {min_text:g} mm (or use a font made small, "
                            "e.g. font compose with small_font)",
                            height_mm=round(cap_h, 2), limit_mm=min_text))
        no_walk, narrow = [], []
        for e in g.iter():
            obj = by_id.get(e.get("id")) if isinstance(e.tag, str) else None
            if obj is None:
                continue
            w = _median_width_mm(obj, scale)
            if w is None:
                continue
            p = obj.get("params") or {}
            if w < CENTER_WALK_MAX_MM and (not _true(p.get("center_walk_underlay"))
                                           or _true(p.get("zigzag_underlay"))):
                no_walk.append(obj["id"])
            # pull comp pushes each side out (lib/elements/satin_column.py
            # SatinColumn.pull_compensation_px, "mm (each side)"). The fabric's
            # share only gets the column back to its drawn width; what is
            # above it widens the sewn column.
            pc = _first_float(p.get("pull_compensation_mm"))
            sewn = w + 2 * max(0.0, pc - fabric_pc)
            if sewn < MIN_COLUMN_MM:
                need = fabric_pc + (MIN_COLUMN_MM - w) / 2
                narrow.append({"id": obj["id"], "width_mm": round(w, 2),
                               "pull_compensation_mm": pc,
                               "suggest_pull_compensation_mm":
                                   math.ceil(need * 20 - 1e-9) / 20})
        if no_walk:
            out.append(make("warning", gid, "cap_text_underlay",
                            f"{len(no_walk)} column(s) of \"{label}\" are under "
                            f"{CENTER_WALK_MAX_MM:g} mm wide without center-walk underlay "
                            "(or with zigzag underlay); on a cap use center walk only "
                            "(params apply-preset --preset cap-small-text-satin)",
                            ids=no_walk))
        if narrow:
            out.append(make("warning", gid, "cap_text_narrow",
                            f"{len(narrow)} column(s) of \"{label}\" are under "
                            f"{MIN_COLUMN_MM:g} mm sewn; widen them with the suggested pull "
                            f"compensation per column (the fabric's {fabric_pc:g} mm plus "
                            "half the missing width) or enlarge the text",
                            columns=narrow))
    return out
