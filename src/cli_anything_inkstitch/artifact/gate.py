"""Stitchability gate — static geometry audit before handback (spec §8).

Error severity blocks handback; warning severity surfaces without blocking.
v1 checks:

  errors   — satin rail count != 2; rung not paired to both rails (the risk
             accepted by choosing independent rails); rail node-count mismatch
             with no rungs (interpolation twist); self-crossing rail; satin
             width outside stitchable range
  warnings — narrow/wide-but-stitchable satin, very long unbroken satin,
             fill start/end handle far from its boundary (engine resolves to
             the nearest boundary point, so a far handle almost certainly
             isn't where the digitizer thinks it is)

Pure geometry, no binary invocation — cheap enough to run on every handback
and after every edit batch.
"""

from __future__ import annotations

import math
import re
from pathlib import Path
from typing import Any

# stitchable satin width, mm (zigzag physics: too narrow = perforation,
# too wide = loose loops that snag)
SATIN_MIN_WIDTH_MM = 0.5
SATIN_MAX_WIDTH_MM = 12.0
SATIN_NARROW_WARN_MM = 1.0
SATIN_WIDE_WARN_MM = 8.0
SATIN_LONG_WARN_MM = 150.0
RUNG_PAIR_TOL_MM = 0.8
FILL_HANDLE_FAR_MM = 10.0
_WIDTH_SAMPLES = 24

_PX_TO_MM = 25.4 / 96.0  # SVG default: 1 user unit = 1 CSS px


# -- geometry primitives -------------------------------------------------------

# An SVG number has at most one decimal point — Illustrator compacts
# "-3.3 0.5" to "-3.3.5", so a greedy [\d.]+ would glue them into one token.
_TOKEN = re.compile(r"[MmLlCcZzHhVvSsQqTtAa]|[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def flatten_path(d: str, per_curve: int = 12) -> list[tuple[float, float]]:
    """Flatten one subpath's d into a polyline.

    M/L/C/H/V/Z handled directly; S reflects the previous cubic control and
    Q/T degree-elevate to cubics (exact — Illustrator exports lean on s, and
    endpoint-flattening them misstated satin widths). A still flattens to
    its endpoint (rare in this domain).
    """
    tokens = _TOKEN.findall(d or "")
    pts: list[tuple[float, float]] = []
    i = 0
    cx = cy = sx = sy = 0.0
    cmd = None
    last_c: tuple[float, float] | None = None   # trailing cubic control (for S)
    last_q: tuple[float, float] | None = None   # trailing quadratic control (for T)

    def num() -> float:
        nonlocal i
        v = float(tokens[i]); i += 1
        return v

    def cubic(x1: float, y1: float, x2: float, y2: float, x: float, y: float) -> None:
        nonlocal cx, cy
        for k in range(1, per_curve + 1):
            t = k / per_curve; u = 1 - t
            pts.append((
                u*u*u*cx + 3*u*u*t*x1 + 3*u*t*t*x2 + t*t*t*x,
                u*u*u*cy + 3*u*u*t*y1 + 3*u*t*t*y2 + t*t*t*y,
            ))
        cx, cy = x, y

    while i < len(tokens):
        if re.match(r"[A-Za-z]", tokens[i]):
            cmd = tokens[i]; i += 1
        rel = cmd.islower()
        c = cmd.upper()
        if c == "M":
            x = num() + (cx if rel else 0); y = num() + (cy if rel else 0)
            cx, cy, sx, sy = x, y, x, y
            pts.append((x, y))
            cmd = "l" if rel else "L"
            last_c = last_q = None
        elif c == "L":
            x = num() + (cx if rel else 0); y = num() + (cy if rel else 0)
            cx, cy = x, y
            pts.append((x, y))
            last_c = last_q = None
        elif c == "H":
            cx = num() + (cx if rel else 0)
            pts.append((cx, cy))
            last_c = last_q = None
        elif c == "V":
            cy = num() + (cy if rel else 0)
            pts.append((cx, cy))
            last_c = last_q = None
        elif c == "C":
            x1 = num() + (cx if rel else 0); y1 = num() + (cy if rel else 0)
            x2 = num() + (cx if rel else 0); y2 = num() + (cy if rel else 0)
            x = num() + (cx if rel else 0); y = num() + (cy if rel else 0)
            cubic(x1, y1, x2, y2, x, y)
            last_c = (x2, y2); last_q = None
        elif c == "S":
            x2 = num() + (cx if rel else 0); y2 = num() + (cy if rel else 0)
            x = num() + (cx if rel else 0); y = num() + (cy if rel else 0)
            x1 = 2 * cx - last_c[0] if last_c else cx
            y1 = 2 * cy - last_c[1] if last_c else cy
            cubic(x1, y1, x2, y2, x, y)
            last_c = (x2, y2); last_q = None
        elif c in ("Q", "T"):
            if c == "Q":
                qx = num() + (cx if rel else 0); qy = num() + (cy if rel else 0)
            else:
                qx = 2 * cx - last_q[0] if last_q else cx
                qy = 2 * cy - last_q[1] if last_q else cy
            x = num() + (cx if rel else 0); y = num() + (cy if rel else 0)
            cubic(cx + 2 / 3 * (qx - cx), cy + 2 / 3 * (qy - cy),
                  x + 2 / 3 * (qx - x), y + 2 / 3 * (qy - y), x, y)
            last_q = (qx, qy); last_c = None
        elif c == "A":
            rx = abs(num()); ry = abs(num())
            phi = math.radians(num())
            large = num() != 0; sweep = num() != 0
            x = num() + (cx if rel else 0); y = num() + (cy if rel else 0)
            # endpoint → center parameterization (SVG 1.1 F.6.5) so arcs
            # flatten with real curvature. The old endpoint-only shortcut
            # made every ellipse-derived shape degenerate: a half-annulus
            # flattened to two chords, suggest-rungs skeletonized the
            # sliver, and the engine silently consumed the mis-runged fill.
            if rx < 1e-9 or ry < 1e-9 or (abs(x - cx) < 1e-12 and abs(y - cy) < 1e-12):
                cx, cy = x, y
                pts.append((x, y))
            else:
                cosp, sinp = math.cos(phi), math.sin(phi)
                x1p = (cosp * (cx - x) + sinp * (cy - y)) / 2
                y1p = (-sinp * (cx - x) + cosp * (cy - y)) / 2
                lam = (x1p / rx) ** 2 + (y1p / ry) ** 2
                if lam > 1:                       # F.6.6: scale radii up
                    s = math.sqrt(lam)
                    rx *= s; ry *= s
                num_ = (rx * ry) ** 2 - (rx * y1p) ** 2 - (ry * x1p) ** 2
                den = (rx * y1p) ** 2 + (ry * x1p) ** 2
                coef = math.sqrt(max(num_, 0.0) / den) if den else 0.0
                if large == sweep:
                    coef = -coef
                cxp = coef * rx * y1p / ry
                cyp = -coef * ry * x1p / rx
                ccx = cosp * cxp - sinp * cyp + (cx + x) / 2
                ccy = sinp * cxp + cosp * cyp + (cy + y) / 2

                def ang(ux, uy, vx, vy):
                    d = math.hypot(ux, uy) * math.hypot(vx, vy) or 1.0
                    a = math.acos(max(-1.0, min(1.0, (ux * vx + uy * vy) / d)))
                    return a if ux * vy - uy * vx >= 0 else -a

                th1 = ang(1, 0, (x1p - cxp) / rx, (y1p - cyp) / ry)
                dth = ang((x1p - cxp) / rx, (y1p - cyp) / ry,
                          (-x1p - cxp) / rx, (-y1p - cyp) / ry)
                if not sweep and dth > 0:
                    dth -= 2 * math.pi
                elif sweep and dth < 0:
                    dth += 2 * math.pi
                steps = max(per_curve, int(abs(dth) / (math.pi / 12)))
                for k in range(1, steps + 1):
                    t = th1 + dth * k / steps
                    pts.append((ccx + rx * math.cos(t) * cosp - ry * math.sin(t) * sinp,
                                ccy + rx * math.cos(t) * sinp + ry * math.sin(t) * cosp))
                cx, cy = x, y
            last_c = last_q = None
        elif c == "Z":
            cx, cy = sx, sy
            pts.append((sx, sy))
        else:
            i += 1
    return pts


def poly_length(pts: list[tuple[float, float]]) -> float:
    return sum(math.dist(pts[i - 1], pts[i]) for i in range(1, len(pts)))


def sample_poly(pts: list[tuple[float, float]], n: int) -> list[tuple[float, float]]:
    """n points at equal arc-length spacing along the polyline."""
    total = poly_length(pts)
    if total <= 0 or len(pts) < 2 or n < 2:
        return list(pts)
    out = [pts[0]]
    want = total / (n - 1)
    acc, nxt = 0.0, want
    for i in range(1, len(pts)):
        (px_, py_), (qx, qy) = pts[i - 1], pts[i]
        seg = math.dist((px_, py_), (qx, qy))
        while seg > 0 and acc + seg >= nxt - 1e-9 and len(out) < n - 1:
            t = (nxt - acc) / seg
            out.append((px_ + (qx - px_) * t, py_ + (qy - py_) * t))
            nxt += want
        acc += seg
    out.append(pts[-1])
    return out


def point_to_poly_dist(pt: tuple[float, float], pts: list[tuple[float, float]]) -> float:
    x, y = pt
    best = math.inf
    for i in range(1, len(pts)):
        (ax, ay), (bx, by) = pts[i - 1], pts[i]
        vx, vy = bx - ax, by - ay
        l2 = vx * vx + vy * vy
        t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((x - ax) * vx + (y - ay) * vy) / l2))
        best = min(best, math.dist((x, y), (ax + vx * t, ay + vy * t)))
    return best


def _orient(a, b, c) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def segments_intersect(p1, p2, p3, p4) -> bool:
    d1, d2 = _orient(p3, p4, p1), _orient(p3, p4, p2)
    d3, d4 = _orient(p1, p2, p3), _orient(p1, p2, p4)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)):
        return True
    return False


def poly_self_intersects(pts: list[tuple[float, float]]) -> bool:
    """True if any two non-adjacent segments of the polyline cross.

    On a CLOSED polyline (first point repeated at the end — e.g. ring-satin
    rails from a letter outline) the closing segment is adjacent to the
    first segment: they legitimately share an endpoint and must not count
    as a crossing.  Index distance alone can't see that adjacency.

    Consecutive duplicate points are dropped first: the engine's
    fill_to_satin emits rails whose closure point repeats 2-3 times, which
    shifts the true closing segment away from the last index and defeats
    the adjacency exemption (a celtic border ring false-positived exactly
    this way).
    """
    deduped = [pts[0]] if pts else []
    for p in pts[1:]:
        if abs(p[0] - deduped[-1][0]) > 1e-6 or abs(p[1] - deduped[-1][1]) > 1e-6:
            deduped.append(p)
    pts = deduped
    n = len(pts) - 1
    closed = (n >= 2 and abs(pts[0][0] - pts[n][0]) < 1e-6
              and abs(pts[0][1] - pts[n][1]) < 1e-6)
    for i in range(n):
        for j in range(i + 2, n):
            if closed and i == 0 and j == n - 1:
                continue
            if segments_intersect(pts[i], pts[i + 1], pts[j], pts[j + 1]):
                return True
    return False


def segment_crosses_poly(a, b, pts) -> bool:
    return any(segments_intersect(a, b, pts[i - 1], pts[i]) for i in range(1, len(pts)))


def _point_to_segment_dist(p, a, b) -> float:
    vx, vy = b[0] - a[0], b[1] - a[1]
    l2 = vx * vx + vy * vy
    t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / l2))
    return math.dist(p, (a[0] + vx * t, a[1] + vy * t))


def seg_to_poly_distance(a, b, pts: list[tuple[float, float]]) -> float:
    """Minimum distance between segment a-b and a polyline (0 if they cross).

    Proper crossings, T-touches, and endpoint touches all yield ~0 — this is
    the pairing test for rungs: a rung counts as meeting a rail if it crosses
    it OR ends on/near it.
    """
    best = math.inf
    for i in range(1, len(pts)):
        c, d = pts[i - 1], pts[i]
        if segments_intersect(a, b, c, d):
            return 0.0
        best = min(best,
                   _point_to_segment_dist(a, c, d), _point_to_segment_dist(b, c, d),
                   _point_to_segment_dist(c, a, b), _point_to_segment_dist(d, a, b))
    return best


# -- document scale ---------------------------------------------------------------

def mm_per_unit(width: str | None, view_box: str | None) -> float:
    """mm per user unit from width="Xmm" + viewBox; SVG px default otherwise."""
    if width and view_box:
        m = re.match(r"^\s*([\d.]+)\s*mm\s*$", width)
        parts = view_box.replace(",", " ").split()
        if m and len(parts) == 4 and float(parts[2]) > 0:
            return float(m.group(1)) / float(parts[2])
    return _PX_TO_MM


# -- the gate --------------------------------------------------------------------

def _finding(severity: str, obj_id: str, check: str, message: str, **data) -> dict:
    return {"severity": severity, "object": obj_id, "check": check,
            "message": message, **data}


def rail_node_count(rail_d: str) -> int:
    """Nodes on one satin rail as twist_risk counts them (one per M/L/C command). Shared with
    trace/rungs.py pair_unpaired_rails, so the fix fires exactly where this check does."""
    return len(re.findall(r"[MLCmlc]", rail_d))


def split_length_mm(obj: dict[str, Any]) -> float | None:
    """The satin's split length in mm, or None when it sets none.

    lib/elements/satin_column.py SatinColumn.max_stitch_length_px:
    ``get_float_param("max_stitch_length_mm") or None`` (unset or 0 = no split).
    """
    try:
        v = float((obj.get("params") or {}).get("max_stitch_length_mm") or 0)
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None


def check_satin(obj: dict[str, Any], scale: float) -> list[dict]:
    out: list[dict] = []
    rails = obj.get("rails") or []
    if len(rails) != 2:
        out.append(_finding("error", obj["id"], "rail_count",
                            f"satin column needs two rails, found {len(rails)}"))
        return out
    flat = [flatten_path(r) for r in rails]
    if any(len(f) < 2 for f in flat):
        out.append(_finding("error", obj["id"], "rail_geometry",
                            "a rail has no usable geometry"))
        return out

    # self-crossing rails (concave-turn failure mode)
    for i, f in enumerate(flat):
        if poly_self_intersects(f):
            out.append(_finding("error", obj["id"], "rail_self_cross",
                                f"rail {'AB'[i]} crosses itself", rail="AB"[i]))

    # closed-loop rails running in opposite directions: the engine pairs rail
    # sections by order-from-start, so opposed directions make the zigzag
    # sweep between unrelated sections (a web across the shape). Caught here
    # because the stitch count still looks plausible when it happens.
    closed = [math.dist(f[0], f[-1]) * scale < 0.05 for f in flat]
    if all(closed):
        def _signed_area(pts):
            return sum(pts[i - 1][0] * pts[i][1] - pts[i][0] * pts[i - 1][1]
                       for i in range(1, len(pts))) / 2
        a0, a1 = _signed_area(flat[0]), _signed_area(flat[1])
        if a0 * a1 < 0:
            out.append(_finding(
                "error", obj["id"], "rail_direction",
                "closed rails run in opposite directions — the zigzag will "
                "sweep across the shape; reverse one rail so both run the "
                "same way"))

    # rung pairing — the primary check (spec §8): every rung must meet BOTH rails
    tol = RUNG_PAIR_TOL_MM / scale
    rungs = obj.get("rungs") or []
    for ri, rung in enumerate(rungs):
        rf = flatten_path(rung)
        if len(rf) < 2:
            continue
        for side, f in enumerate(flat):
            if seg_to_poly_distance(rf[0], rf[-1], f) > tol:
                out.append(_finding(
                    "error", obj["id"], "rung_pairing",
                    f"rung {ri + 1} does not reach rail {'AB'[side]} — rails and "
                    "rungs are desynced (drag the rung endpoint back onto the rail "
                    "or delete and re-add it)",
                    rung=ri, rail="AB"[side]))

    # no rungs at all: node-count mismatch means the zigzag can twist
    if not rungs:
        n_a, n_b = rail_node_count(rails[0]), rail_node_count(rails[1])
        if n_a != n_b:
            out.append(_finding(
                "error", obj["id"], "twist_risk",
                f"no rungs and rail node counts differ ({n_a} vs {n_b}) — "
                "zigzag interpolation can twist; add rungs to pair the rails"))

    # width envelope — nearest-rail distance per sample, NOT same-arc-fraction
    # pairing: closed or reversed rails (e.g. a ring converted to satin) put
    # equal fractions at unrelated positions, which reads as ring-diameter
    # "width". Nearest-point matches how the zigzag actually spans the column.
    a = sample_poly(flat[0], _WIDTH_SAMPLES)
    widths = [point_to_poly_dist(p, flat[1]) * scale for p in a]
    if widths:
        # open columns legitimately taper to ~0 where the rails meet at the
        # ends — evaluate the minimum on the interior only; closed rings have
        # no ends and keep the full-sample minimum
        rails_closed = all(math.dist(f[0], f[-1]) * scale < 0.05 for f in flat)
        interior = widths if rails_closed or len(widths) < 10 \
            else widths[len(widths) // 10: -len(widths) // 10]
        # a professional column ENDS in a taper — rails converge to the
        # artwork's true point (engine fill_to_satin output does this) and
        # the tip is legitimately below stitchable width. Walk in from each
        # end past any sub-minimum taper (up to a third of the column);
        # only narrowness that survives in the interior is an error.
        taper_ends = False
        if not rails_closed and len(interior) >= 10:
            # a taper may occupy up to half the column (spiral tips do)
            cap = len(interior) // 2
            lo, hi = 0, len(interior)
            while lo < cap and interior[lo] < SATIN_MIN_WIDTH_MM:
                lo += 1
                taper_ends = True
            while hi > len(interior) - cap and \
                    interior[hi - 1] < SATIN_MIN_WIDTH_MM:
                hi -= 1
                taper_ends = True
            interior = interior[lo:hi] or interior
        wmin, wmax = min(interior or widths), max(widths)
        if wmin < SATIN_MIN_WIDTH_MM:
            out.append(_finding("error", obj["id"], "width_min",
                                f"satin narrows to {wmin:.2f}mm (min stitchable "
                                f"{SATIN_MIN_WIDTH_MM}mm)", width_mm=round(wmin, 2)))
        elif taper_ends:
            out.append(_finding("warning", obj["id"], "width_taper_ends",
                                "column tapers below stitchable width at its "
                                "tip (normal for pointed terminals)"))
        elif wmin < SATIN_NARROW_WARN_MM:
            out.append(_finding("warning", obj["id"], "width_narrow",
                                f"satin narrows to {wmin:.2f}mm — consider ≥"
                                f"{SATIN_NARROW_WARN_MM}mm", width_mm=round(wmin, 2)))
        # P2-8: a satin that sets a split length does not sew one stitch
        # across its width. lib/elements/satin_column.py
        # SatinColumn.max_stitch_length_px reads max_stitch_length_mm and the
        # split methods (_get_split_points_default / _staggered) break any
        # zigzag longer than it; unset or 0 = no split. Judge the stitch the
        # needle actually makes. Random split jitter can stretch a piece a
        # little past the length; the engine checks (run_gate engine=True)
        # judge the real stitches.
        split = split_length_mm(obj)
        longest = wmax if split is None else min(wmax, split)
        how = "" if split is None or split >= wmax else \
            f" (engine splits its {wmax:.2f}mm stitches at {split:g}mm)"
        if longest > SATIN_MAX_WIDTH_MM:
            out.append(_finding("error", obj["id"], "width_max",
                                f"satin stitches reach {longest:.2f}mm{how} (max "
                                f"stitchable {SATIN_MAX_WIDTH_MM}mm) — split or use a fill",
                                width_mm=round(wmax, 2), stitch_mm=round(longest, 2)))
        elif longest > SATIN_WIDE_WARN_MM:
            out.append(_finding("warning", obj["id"], "width_wide",
                                f"satin stitches reach {longest:.2f}mm{how} — long "
                                "stitches may snag; consider splitting",
                                width_mm=round(wmax, 2), stitch_mm=round(longest, 2)))
        elif how and wmax > SATIN_WIDE_WARN_MM:
            out.append(_finding("warning", obj["id"], "width_split",
                                f"satin is {wmax:.2f}mm wide; the engine splits its "
                                f"stitches at {split:g}mm (max_stitch_length_mm)",
                                width_mm=round(wmax, 2), stitch_mm=round(longest, 2)))

    # very long unbroken satin
    length = max(poly_length(f) for f in flat) * scale
    if length > SATIN_LONG_WARN_MM:
        out.append(_finding("warning", obj["id"], "satin_long",
                            f"unbroken satin is {length:.0f}mm long — consider "
                            "splitting for trim/registration", length_mm=round(length)))
    return out


def check_fill(obj: dict[str, Any], scale: float) -> list[dict]:
    out: list[dict] = []
    boundary = flatten_path(obj.get("d") or "")
    if len(boundary) < 2:
        return out
    for role in ("start", "end"):
        h = obj.get(role)
        if not h:
            continue
        dist = point_to_poly_dist((h["x"], h["y"]), boundary) * scale
        if dist > FILL_HANDLE_FAR_MM:
            out.append(_finding(
                "warning", obj["id"], f"{role}_handle_far",
                f"fill_{role} handle is {dist:.1f}mm from the boundary — the "
                "engine snaps it to the nearest boundary point, which is "
                "probably not where you intended (drag it onto the shape)",
                distance_mm=round(dist, 1)))
    return out


def check_ignored_fill_methods(project_file: str, design: dict) -> list[dict]:
    """Fill methods the INSTALLED binary silently ignores.

    The schema (and the editor's method dropdown) is mined from engine
    SOURCE, which can be newer than the installed binary: an unknown
    fill_method falls through the engine's elif chain into plain auto fill
    with no error (fill_stitch.py to_stitch_groups) — found live with
    cross_stitch on an Ink/Stitch v3.2.2 binary. No version→feature table
    exists to mine, so we MEASURE: render the element with its method and
    with auto_fill; identical plans mean the method never reached the
    stitches (engine too old for the option, or the method's requirements
    aren't met — e.g. guided fill without a guide line).
    """
    import hashlib
    import json as _json
    import tempfile

    from lxml import etree

    from cli_anything_inkstitch.binary import detect_binary_version, discover

    from cli_anything_inkstitch.schema.probe import (
        default_fill_method,
        fill_method_aliases,
    )
    aliases = fill_method_aliases()
    baseline_method = default_fill_method()
    targets = [o for o in design["objects"]
               if o["kind"] == "fill"
               and o["params"].get("fill_method")
               and o["params"]["fill_method"] not in aliases]
    if not targets:
        return []
    binary = discover()
    if not binary:
        # The measurement needs the engine. Not checked is not a pass (P1-18),
        # so say it once for the design: per element it would be noise in the
        # editor, which gates after every edit (P1-31). A warning, not an
        # error: a missing engine is not the design's fault.
        return [_finding(
            "warning", "design", "fill_method_not_checked",
            f"could not check that the fill method of {len(targets)} fill(s) takes "
            "effect: no Ink/Stitch binary found. An installed engine older than "
            "the method would stitch them as plain auto fill without saying so.",
            ids=[o["id"] for o in targets],
            fill_methods=sorted({o["params"]["fill_method"] for o in targets}),
            reason="no Ink/Stitch binary found")]
    from cli_anything_inkstitch.artifact.design_model import (
        _PREVIEW_ARGS,
        extract_stitch_blocks,
    )
    from cli_anything_inkstitch.binary import run_extension_full
    from cli_anything_inkstitch.engine_output import engine_message
    from cli_anything_inkstitch.project import ProjectFile
    proj = ProjectFile.load(project_file)
    tree = etree.parse(proj.svg_path)
    version = detect_binary_version(binary) or "unknown version"
    fm_attr = "{http://inkstitch.org/namespace}fill_method"

    def plan_hash(svg_id: str) -> tuple[str | None, str]:
        """(hash of the element's stitch plan, '') or (None, why it failed)."""
        with tempfile.NamedTemporaryFile("wb", suffix=".svg", delete=False) as f:
            tree.write(f)
            path = f.name
        try:
            out, stderr = run_extension_full(binary, "stitch_plan_preview", path,
                                             args=_PREVIEW_ARGS, ids=[svg_id],
                                             capture_stdout=True)
        except Exception as exc:  # noqa: BLE001 — reported as "not checked", below
            return None, f"{type(exc).__name__}: {str(exc)[:300]}"
        finally:
            Path(path).unlink(missing_ok=True)
        if not out:
            return None, engine_message(stderr) or "the engine rendered no stitch plan"
        blocks = extract_stitch_blocks(out)
        return hashlib.sha256(_json.dumps(blocks).encode()).hexdigest(), ""

    findings: list[dict] = []
    for obj in targets:
        elem = tree.getroot().find(f".//*[@id='{obj['id']}']")
        if elem is None:
            continue
        method = elem.get(fm_attr)
        # the binary caches stitch plans per element content — a stale entry
        # for the design's current XML would poison one side of the
        # comparison (observed live). Append the same microscopic no-op
        # lineto to BOTH variants: novel XML forces fresh renders, and the
        # shared nudge keeps the pair apples-to-apples.
        d0 = elem.get("d") or ""
        elem.set("d", d0 + " l0.0013,0")
        with_method, why_a = plan_hash(obj["id"])
        elem.set(fm_attr, baseline_method)
        as_auto, why_b = plan_hash(obj["id"])
        elem.set(fm_attr, method)
        elem.set("d", d0)
        if with_method is None or as_auto is None:
            # a failed render is not evidence either way, but it is not a pass:
            # say the check did not run (AUDIT L3, P1-18). Warning, not error --
            # the engine failing here is not this element's fault.
            findings.append(_finding(
                "warning", obj["id"], "fill_method_not_checked",
                f"could not check that fill_method='{method}' takes effect: the "
                f"engine could not render this element ({why_a or why_b}).",
                fill_method=method, binary_version=version, reason=why_a or why_b))
            continue
        if with_method == as_auto:
            findings.append(_finding(
                "error", obj["id"], "ignored_fill_method",
                f"fill_method='{method}' has no effect — the installed "
                f"Ink/Stitch ({version}) stitches this element identically "
                "to plain auto fill. Either the engine predates this method "
                "(the option list comes from newer engine source; upgrade "
                "Ink/Stitch) or the method's requirements aren't met (e.g. "
                "guided fill needs a guide line).",
                fill_method=method, binary_version=version))
    return findings


def run_gate(project_file: str, *, engine: bool = False,
             engine_binary: str | None = None, engine_cache: bool = True,
             reference_dst: str | None = None) -> dict[str, Any]:
    """Audit the design. `ok` is False only on error-severity findings.

    With `engine=True` the real Ink/Stitch binary is run (cached per SVG hash,
    see `engine_gate`) and its stitches are judged too: top-layer passes per
    satin column, untrimmed travel, longest stitch. Off by default because a
    cold run takes tens of seconds and the editor gates after every edit; a
    delivery path should pass `engine=True` (see `require_gate`). An engine
    that cannot run is an error, never a silent skip.
    """
    from cli_anything_inkstitch.artifact.design_model import read_design

    design = read_design(project_file)
    scale = mm_per_unit(design.get("width"), design.get("viewBox"))
    findings: list[dict] = []
    findings.extend(check_ignored_fill_methods(project_file, design))
    for obj in design["objects"]:
        if obj["kind"] == "satin":
            findings.extend(check_satin(obj, scale))
        elif obj["kind"] == "fill":
            findings.extend(check_fill(obj, scale))
        for cmd in obj.get("commands", []):
            if cmd.get("legacy"):
                findings.append(_finding(
                    "error", obj["id"], "inert_command",
                    f"command marker '{cmd['command']}' is not connected to the "
                    "element — Ink/Stitch silently ignores it (drag the handle "
                    "in the editor or run `commands migrate` to fix)",
                    command=cmd["command"], use_id=cmd.get("use_id")))
    engine_info = None
    if engine:
        from cli_anything_inkstitch.artifact.engine_gate import run_engine_checks
        res = run_engine_checks(project_file, binary=engine_binary,
                                use_cache=engine_cache, reference_dst=reference_dst)
        findings.extend(res["findings"])
        engine_info = res["engine"]
    errors = [f for f in findings if f["severity"] == "error"]
    warnings = [f for f in findings if f["severity"] == "warning"]
    out = {"ok": not errors, "errors": errors, "warnings": warnings,
           "checked_objects": len(design["objects"]), "engine_checked": engine}
    if engine:
        out["engine"] = engine_info
    return out


def require_gate(project_file: str, **kwargs) -> dict[str, Any]:
    """Gate WITH the engine checks; raise UserError listing the errors if any.

    For delivery/export paths that must not hand over a design the machine
    will sew wrong.
    """
    from cli_anything_inkstitch.errors import UserError
    result = run_gate(project_file, engine=True, **kwargs)
    if not result["ok"]:
        lines = [f"{f['object']}: [{f['check']}] {f['message']}" for f in result["errors"]]
        raise UserError(f"gate failed with {len(lines)} error(s):\n" + "\n".join(lines[:20]))
    return result
