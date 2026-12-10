"""Physical-constraint checks on a design (P2-3, `validate lint`).

What the machine and fabric can take, judged on the vectors and on the
engine's own stitch plan:

* satin_width  — satin columns narrower or wider than stitchable
                 (artifact/gate.py check_satin, the same thresholds the
                 editor gate uses: < 0.5 mm error, < 1 mm warning, > 8 mm
                 warning, > 12 mm error).
* stitch_long  — thread between two consecutive needle drops longer than
                 8 mm (warning: loose, snags) or 12 mm (error). Measured
                 inside each continuous plan section, so travel the engine
                 jumps is excluded but travel it stitches through (shorter
                 than collapse_len, CLAUDE.md 4a) is included.
* stitch_short — a run of SHORT_RUN or more consecutive stitches each under
                 SHORT_MM: the needle hammering one spot (thread breaks,
                 nests). The engine's half-stitch lock is a run of 4 short
                 steps when its reference stitch is 0.5-0.6 mm; that out-and-
                 back shape is not counted (_half_stitch_lock).
* tiny_object  — stroke or satin elements shorter than TINY_MM: too small
                 to sew as drawn. (Tiny fills are the engine's own "Small
                 Fill" warning, `validate run`.)
* text_small   — lettering groups made by `tools text-to-satin` (g id
                 textN) whose capital/digit height is under TEXT_MIN_MM.
* hoop         — the plan's extent beyond the project's hoop.
* cap_text_small / cap_text_underlay / cap_text_narrow — cap lettering
                 (P3-5, cap.py text_findings): taller minimum, center-walk
                 underlay on narrow columns, widening suggestions.
* cap_height / cap_width / cap_bill_gap — when the context names a cap
                 (`document set-context --cap-style/--cap-frame`), the plan's
                 extent against cap.py's tunable limits (warnings, P3-2).
"""

from __future__ import annotations

import math
import re

from cli_anything_inkstitch import cap
from cli_anything_inkstitch.artifact.gate import (
    SATIN_MAX_WIDTH_MM, SATIN_WIDE_WARN_MM, _finding, check_satin, flatten_path, mm_per_unit)

LONG_WARN_MM = SATIN_WIDE_WARN_MM       # 8
LONG_ERROR_MM = SATIN_MAX_WIDTH_MM      # 12
SHORT_MM = 0.3
SHORT_RUN = 4
TINY_MM = 1.0
# P1-10: ~4 mm cap height is about the floor for a satin face on a cap
# (tools/reference_designs.py _small_lettering); the digitization skill puts
# satin text below 5 mm as risky. Below 4 mm it is a warning.
TEXT_MIN_MM = 4.0
INK_LABEL = "{http://www.inkscape.org/namespaces/inkscape}label"
_SATIN_WIDTH_CHECKS = {"width_min", "width_narrow", "width_max", "width_wide"}


def _half_stitch_lock(pts, end: int, uu_per_mm: float) -> bool:
    """True when the 4 stitches ending at pts[end] are the engine's half-stitch
    lock: lib/stitch_plan/lock_stitch.py ``half_stitch = RelativeLock(...,
    "0 0.5 1 0.5 0")`` goes out and back along one stitch, each step half of
    a reference stitch clamped to 0.5-1.5 mm (``get_direction_and_length``),
    so a 0.5-0.6 mm reference makes four 0.25-0.3 mm steps. It is the
    default lock at both ends of every element; one is not a needle hammering.
    """
    if end < 4:
        return False
    s = end - 4
    tol = 0.05 * uu_per_mm
    return math.dist(pts[s], pts[end]) < tol and math.dist(pts[s + 1], pts[s + 3]) < tol


def _hammering(pts, run: int, end: int, uu_per_mm: float) -> int:
    """Short steps in the run ending at pts[end] that are not a lock.

    A half-stitch lock is four short steps by design; a run that ends (or
    starts) with one counts only the short steps besides it.  Without this,
    one 0.23 mm final stitch before the engine's end lock read as "5
    consecutive stitches under 0.3 mm" (P5-4 cap logo)."""
    eff = run
    if run >= 4 and _half_stitch_lock(pts, end, uu_per_mm):
        eff -= 4
    start = end - run
    if eff >= 4 and _half_stitch_lock(pts, start + 4, uu_per_mm):
        eff -= 4
    return eff


def _plan_findings(paths, uu_per_mm: float) -> list[dict]:
    out = []
    longs, worst, worst_at = 0, 0.0, None
    shorts = []
    for pts in paths:
        run, run_at = 0, None
        for i, (a, b) in enumerate(zip(pts, pts[1:])):
            d = math.dist(a, b) / uu_per_mm
            if d > LONG_WARN_MM:
                longs += 1
                if d > worst:
                    worst, worst_at = d, [round(a[0] / uu_per_mm, 2), round(a[1] / uu_per_mm, 2)]
            if d < SHORT_MM:
                if run == 0:
                    run_at = [round(a[0] / uu_per_mm, 2), round(a[1] / uu_per_mm, 2)]
                run += 1
            else:
                if run >= SHORT_RUN and _hammering(pts, run, i, uu_per_mm) >= SHORT_RUN:
                    shorts.append((run, run_at))
                run = 0
        if run >= SHORT_RUN and _hammering(pts, run, len(pts) - 1, uu_per_mm) >= SHORT_RUN:
            shorts.append((run, run_at))
    if longs:
        sev = "error" if worst > LONG_ERROR_MM else "warning"
        out.append(_finding(sev, "design", "stitch_long",
                            f"{longs} stitch(es) longer than {LONG_WARN_MM:g} mm, the longest "
                            f"{worst:.1f} mm near {worst_at} — loose stitches snag"
                            + ("; over 12 mm most machines cannot sew it as one stitch"
                               if sev == "error" else ""),
                            count=longs, longest_mm=round(worst, 2), at_mm=worst_at))
    for n, at in shorts:
        out.append(_finding("warning", "design", "stitch_short",
                            f"{n} consecutive stitches under {SHORT_MM:g} mm near {at} — the "
                            "needle hammers one spot (thread breaks, nests)",
                            count=n, at_mm=at))
    return out


def _tiny_findings(design: dict, scale: float) -> list[dict]:
    out = []
    for obj in design["objects"]:
        if obj["kind"] == "satin":
            lines = [flatten_path(r) for r in obj.get("rails") or []]
        elif obj["kind"] in ("stroke", "running", "run"):
            lines = [flatten_path(obj.get("d") or "")]
        else:
            continue
        lines = [ln for ln in lines if len(ln) >= 2]
        if not lines:
            continue
        length = max(sum(math.dist(a, b) for a, b in zip(ln, ln[1:])) for ln in lines) * scale
        if length < TINY_MM:
            out.append(_finding("warning", obj["id"], "tiny_object",
                                f"only {length:.2f} mm long — too small to sew as drawn "
                                "(delete it or enlarge it)", length_mm=round(length, 2)))
    return out


def lettering_heights(root, uu_per_mm: float) -> list[tuple]:
    """[(group, cap height mm)] for every `tools text-to-satin` lettering group
    (g id textN) that has capitals or digits."""
    from lxml import etree

    from cli_anything_inkstitch.svg.geometry import ctm_for, transform_d
    out = []
    for g in root.iter():
        if not isinstance(g.tag, str) or etree.QName(g.tag).localname != "g":
            continue
        if not re.fullmatch(r"text\d+", g.get("id") or ""):
            continue
        heights = []
        for letter in g.iter():
            if letter is g or not isinstance(letter.tag, str):
                continue
            if etree.QName(letter.tag).localname != "g":
                continue
            ch = letter.get(INK_LABEL) or ""
            if len(ch) != 1 or not (ch.isupper() or ch.isdigit()):
                continue
            ys = []
            for p in letter.iter():
                if isinstance(p.tag, str) and etree.QName(p.tag).localname == "path" and p.get("d"):
                    ys += [y for _x, y in flatten_path(transform_d(p.get("d"), ctm_for(p)))]
            if ys:
                heights.append((max(ys) - min(ys)) / uu_per_mm)
        if heights:
            out.append((g, max(heights)))
    return out


def _text_findings(root, uu_per_mm: float) -> list[dict]:
    out = []
    for g, cap_h in lettering_heights(root, uu_per_mm):
        if cap_h < TEXT_MIN_MM:
            out.append(_finding("warning", g.get("id"), "text_small",
                                f"lettering \"{g.get(INK_LABEL) or ''}\" is {cap_h:.1f} mm tall "
                                f"(under {TEXT_MIN_MM:g} mm satin letters lose their shape)",
                                height_mm=round(cap_h, 2)))
    return out


def _hoop_findings(points, uu_per_mm: float, hoop: dict | None) -> list[dict]:
    if not points or not hoop:
        return []
    xs = [p[0] / uu_per_mm for p in points]
    ys = [p[1] / uu_per_mm for p in points]
    w, h = max(xs) - min(xs), max(ys) - min(ys)
    hw, hh = float(hoop.get("width_mm") or 0), float(hoop.get("height_mm") or 0)
    if not hw or not hh:
        return []
    fits = (w <= hw and h <= hh) or (w <= hh and h <= hw)
    if fits:
        return []
    return [_finding("error", "design", "hoop",
                     f"design is {w:.1f} × {h:.1f} mm; hoop \"{hoop.get('name')}\" is "
                     f"{hw:g} × {hh:g} mm", design_mm=[round(w, 1), round(h, 1)],
                     hoop_mm=[hw, hh])]


def lint(project_file: str) -> dict:
    """All checks. `ok` is False only on error-severity findings."""
    from lxml import etree

    from cli_anything_inkstitch.artifact.design_model import (
        _uu_per_mm, extract_stitch_blocks, read_design, stitch_plan_svg)
    from cli_anything_inkstitch.project import ProjectFile

    proj = ProjectFile.load(project_file)
    root = etree.parse(proj.svg_path).getroot()
    uu = _uu_per_mm(root)
    design = read_design(project_file)
    scale = mm_per_unit(design.get("width"), design.get("viewBox"))

    findings = []
    for obj in design["objects"]:
        if obj["kind"] == "satin":
            # check_satin judges a split satin by its split length (P2-8);
            # stitch_long below judges the real plan lengths
            findings += [f for f in check_satin(obj, scale)
                         if f["check"] in _SATIN_WIDTH_CHECKS]
    findings += _tiny_findings(design, scale)
    findings += _text_findings(root, uu)
    blocks = extract_stitch_blocks(stitch_plan_svg(project_file))["blocks"]
    paths = [p["points"] if isinstance(p, dict) else p for b in blocks for p in b["paths"]]
    findings += _plan_findings(paths, uu)
    pts = [q for p in paths for q in p]
    findings += _hoop_findings(pts, uu, proj.session.get("hoop"))
    context = proj.session.get("context") or {}
    if pts:
        xs = [q[0] / uu for q in pts]
        ys = [q[1] / uu for q in pts]
        findings += cap.findings(max(xs) - min(xs), max(ys) - min(ys), context, _finding)
    findings += cap.text_findings(root, design, scale, uu, context, _finding)

    errors = [f for f in findings if f["severity"] == "error"]
    warnings = [f for f in findings if f["severity"] == "warning"]
    return {"ok": not errors, "errors": errors, "warnings": warnings,
            "checked_objects": len(design["objects"]),
            "hoop": proj.session.get("hoop"), "cap": cap.limits(context)}
