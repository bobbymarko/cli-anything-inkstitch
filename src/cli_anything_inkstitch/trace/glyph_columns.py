"""TTF/OTF text → satin columns planned stroke by stroke (no rung review).

Why this exists: `tools suggest-rungs` + `tools fill-to-satin` breaks at
junctions. A rung near where two strokes meet crosses both, so the engine
pairs the wrong edges: the 2026 head-to-head (2026-11-08) got a bare wedge
in the 6, and EST. 2018 lost parts of the E, T, 1 and 8. EmbroideryStudio
won lettering on exactly that.

The fix is to plan a letter the way a digitizer does before any rail
exists. The column planner (cli_anything_inkstitch.planner:
`autostrokes.letter_strokes` + `columns.letter_columns`) does this:
  1. the letter's medial axis (a Voronoi diagram of its outline), cut into
     branches at junctions;
  2. branches rejoined into strokes: the straightest pair through a
     junction is one stroke, the others butt against its edge; sharp
     corners split; free ends run on to the outline;
  3. each stroke's two edges found by casting rays from its centreline to
     the outline, with rays that run into a neighbouring stroke
     interpolated across. The result is (left, right) point pairs: rails
     and rungs together, paired by construction;
  4. a check of every letter against its outline: bare area, area outside
     the outline, overlap between columns, crossed (twisted) pairs.
That planner drove the rig's EmbroideryStudio clicks. Here its pairs
become Ink/Stitch satin columns directly.

Engine contract (readers cited):
* Satin layout. lib/elements/satin_column.py `SatinColumn.rungs`: a path
  with exactly two subpaths is an "old-style" satin, and
  `_synthesize_rungs` pairs the rails' nodes in order when both rails have
  the same number of nodes. So the planner's pairs are written as two
  rails with one node per pair and no rung subpaths. The pairing is
  exactly the planner's, and there is no rung for the engine to mis-match
  at a junction.
* Element dispatch. lib/elements/utils/nodes.py `node_to_elements`: a
  stroke paint plus inkstitch:satin_column="True" makes a SatinColumn.
  The caller sets that through the mined schema (params path).

The planner needs numpy, scipy, shapely, fonttools and svgelements, which
the core install doesn't: they come with the `satin` extra. Without them,
`require_planner` raises a UserError with the install line.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field
from pathlib import Path

from cli_anything_inkstitch.errors import UserError

PX_PER_MM = 96.0 / 25.4

# Satin wider than this is split into shorter stitches by the engine's
# max_stitch_length_mm. A long satin stitch snags, and a 7-8 mm limit is
# the usual digitizing rule. Columns are planned at full width either way.
SPLIT_SATIN_MM = 7.0


@dataclass
class PlannedColumn:
    left: list[tuple[float, float]]          # mm, y up
    right: list[tuple[float, float]]
    closed: bool = False                     # a ring (an O): starts and ends at its seam

    def widths(self) -> list[float]:
        return [math.dist(a, b) for a, b in zip(self.left, self.right)]


def end_at_min_width(c: PlannedColumn, min_mm: float, max_cut_mm: float) -> tuple[bool, bool]:
    """Cut an open column's pointed ends back to where it is min_mm wide, at most max_cut_mm along
    its centre line, with an interpolated end rung (in place). Returns (start_cut, end_cut).

    Satin sewn down to a point stacks every underlay pass, the top layer and the lock on one spot
    (HIDA champ back knot points: 56/mm2 with zigzag underlay); ending the column where it is still
    ~0.8 mm wide spreads them, and the bare tip it leaves is sub-mm2 (the hand-fixed v7: 36/mm2)."""
    if c.closed or len(c.left) < 3:
        return False, False

    def cut_front(L, R) -> bool:
        w = [math.dist(a, b) for a, b in zip(L, R)]
        if w[0] >= min_mm or len(L) < 3:
            return False
        mid = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(L, R)]
        along = 0.0
        for j in range(1, len(L)):
            seg = math.dist(mid[j - 1], mid[j])
            if w[j] >= min_mm or along + seg >= max_cut_mm:
                t = 1.0
                if w[j] >= min_mm and w[j] != w[j - 1]:
                    t = (min_mm - w[j - 1]) / (w[j] - w[j - 1])
                if seg > 0:
                    t = min(t, (max_cut_mm - along) / seg)
                t = max(0.0, min(1.0, t))
                if t >= 1.0 and j == len(L) - 1:
                    return False                       # would leave a single rung
                lerp = lambda p, q: (p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t)
                nl, nr = lerp(L[j - 1], L[j]), lerp(R[j - 1], R[j])
                del L[:j], R[:j]
                if t < 1.0:
                    L.insert(0, nl)
                    R.insert(0, nr)
                return True
            along += seg
        return False

    start = cut_front(c.left, c.right)
    c.left.reverse(), c.right.reverse()
    end = len(c.left) >= 3 and cut_front(c.left, c.right)
    c.left.reverse(), c.right.reverse()
    return start, end


@dataclass
class PlannedLetter:
    char: str
    columns: list[PlannedColumn]
    contours: list[list[tuple[float, float]]]  # the letter's outline, mm, y up
    ok: bool
    check: dict = field(default_factory=dict)
    error: str = ""


def require_planner():
    try:
        import numpy  # noqa: F401
        import scipy.spatial  # noqa: F401
        import shapely  # noqa: F401
        import fontTools  # noqa: F401
        import svgelements  # noqa: F401
    except ImportError as exc:  # pragma: no cover - exercised by the skip path
        raise UserError(
            "satin planning needs the satin extra's geometry libraries: "
            "pip install 'cli-anything-inkstitch[satin]' "
            f"({type(exc).__name__}: {exc})") from exc
    from cli_anything_inkstitch.planner import art_columns, columns
    return art_columns, columns


def static_font(font_path: str | Path, wght: float | None,
                cache_dir: Path | None = None) -> Path:
    """A variable font pinned to one weight (a static TTF in a cache dir).
    Static fonts come back unchanged; so does any font when `wght` is None."""
    font_path = Path(font_path)
    if wght is None:
        return font_path
    from fontTools.ttLib import TTFont
    f = TTFont(str(font_path))
    if "fvar" not in f:
        return font_path
    from fontTools.varLib.instancer import instantiateVariableFont
    cache_dir = cache_dir or Path.home() / ".cache" / "cli-anything-inkstitch" / "fonts"
    cache_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(font_path.read_bytes()).hexdigest()[:10]
    out = cache_dir / f"{font_path.stem}-{digest}-wght{wght:g}.ttf"
    if not out.exists():
        inst = instantiateVariableFont(f, {"wght": wght})
        tmp = out.with_suffix(".tmp")
        inst.save(str(tmp))
        tmp.replace(out)
    return out


def with_cap_height(font_path: str | Path, cache_dir: Path | None = None) -> Path:
    """The font, or a cached copy with OS/2 sCapHeight filled in from the
    H's height when the font leaves it at 0 (DejaVu does). The planner
    scales to the capital height and refuses fonts that don't state it."""
    font_path = Path(font_path)
    from fontTools.pens.boundsPen import BoundsPen
    from fontTools.ttLib import TTFont
    f = TTFont(str(font_path))
    os2 = f["OS/2"] if "OS/2" in f else None
    if os2 is None or getattr(os2, "sCapHeight", 0):
        return font_path
    cmap = f.getBestCmap()
    gs = f.getGlyphSet()
    if ord("H") not in cmap:
        return font_path
    bp = BoundsPen(gs)
    gs[cmap[ord("H")]].draw(bp)
    if not bp.bounds:
        return font_path
    cache_dir = cache_dir or Path.home() / ".cache" / "cli-anything-inkstitch" / "fonts"
    cache_dir.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha1(font_path.read_bytes()).hexdigest()[:10]
    out = cache_dir / f"{font_path.stem}-{digest}-cap.ttf"
    if not out.exists():
        if os2.version < 2:
            os2.version = 2
            for k in ("ulCodePageRange1", "ulCodePageRange2", "sxHeight",
                      "usDefaultChar", "usBreakChar", "usMaxContext"):
                if not hasattr(os2, k):
                    setattr(os2, k, 0)
        os2.sCapHeight = int(round(bp.bounds[3]))
        tmp = out.with_suffix(".tmp")
        f.save(str(tmp))
        tmp.replace(out)
    return out


def _from_letter(lt, ok: bool, check: dict, char: str | None = None) -> PlannedLetter:
    cols = [PlannedColumn([tuple(map(float, a)) for a, _ in c.pairs],
                          [tuple(map(float, b)) for _, b in c.pairs], bool(c.closed))
            for c in lt.columns if len(c.pairs) >= 2]
    return PlannedLetter(char if char is not None else lt.char, cols,
                         [[tuple(map(float, p)) for p in c] for c in lt.outline],
                         ok, check)


def plan_text(font_path: str | Path, text: str, height_mm: float, *,
              letter_spacing_pct: float | None = None,
              width_mm: float | None = None,
              merge_joins: bool = False,
              search_junctions: bool = True,
              join_seams: bool = True) -> list[PlannedLetter]:
    """Plan `text` (one line) as satin columns, centred on (0, 0), mm, y up.

    height_mm is the font's capital height (the sCapHeight in its OS/2
    table), which is what EmbroideryStudio's lettering Height means.
    merge_joins (script fonts): letters whose outlines touch or overlap,
    such as Lobster's joins, are unioned into one shape and planned as one
    piece, so the join is one stroke and not two columns stacked.
    width_mm (overrides letter_spacing_pct): spacing that makes the ink
    this wide.
    search_junctions: a letter that fails as planned is re-planned with its
    junctions cut other ways (_search_junctions, P1-26); False plans each
    letter by the planner's own rule only.
    join_seams: in a letter the junction search re-cut, where the planner split
    one stroke into two columns that meet end to end with no drawn corner (a
    hard seam: a "B" bowl cut at its right side), they are joined into one
    column with rails on the outline, kept only if the letter still passes
    (_join_text_seams, P1-26b).
    """
    ac, col = require_planner()
    font_path = with_cap_height(font_path)
    if not text.strip():
        raise UserError("nothing to stitch: the text is empty")
    if width_mm is not None:
        # spacing that makes the ink box this wide: plan once with none,
        # then spread the difference over the gaps (planner columns.
        # word_columns does the same for EmbroideryStudio's fit-to-width)
        gaps = len(text) - 1
        if gaps < 1:
            raise UserError("--width-mm needs at least two characters; "
                            "a single letter's width comes from its height")
        base = plan_text(font_path, text, height_mm, letter_spacing_pct=0.0,
                         search_junctions=search_junctions, join_seams=join_seams)
        xs = [p[0] for lt in base for c in lt.contours for p in c]
        letter_spacing_pct = (width_mm - (max(xs) - min(xs))) / gaps / height_mm * 100
    # Layout as the planner's columns.word_columns (advance widths plus spacing, the
    # ink box centred on 0, 0), but each letter planned on its own: a planner
    # exception in one glyph (measured: a GEOS "endpoints are equal" error on
    # one Lato Regular lowercase letter at 10 mm) fails that letter to the
    # fallback instead of the whole line. Steps per letter mirror
    # art_columns.text_columns: letter_strokes → tuck_order → letter_columns
    # (flat, tucked) → trim_tips → flat_check.
    from cli_anything_inkstitch.planner.autostrokes import letter_strokes
    import numpy as np

    spacing = min(col.DEFAULT_SPACING_MM, max(ac.MIN_SPACING_MM, 0.075 * height_mm))
    gap = (letter_spacing_pct or 0.0) / 100 * height_mm
    raw, x = [], 0.0
    for ch in text:
        try:
            contours, adv, _ = col.glyph_outline(Path(font_path), ch, height_mm)
        except ValueError as exc:
            raise UserError(str(exc)) from exc
        if ch.isspace() or not contours:
            x += adv + gap
            continue
        moved = [c + [x, 0.0] for c in contours]
        allp = np.vstack(moved)
        box = (allp[:, 0].min(), allp[:, 1].min(), allp[:, 0].max(), allp[:, 1].max())
        raw.append((ch, moved, box, contours, x))
        x += adv + gap
    if not raw:
        raise UserError("nothing to stitch")
    x0 = min(b[0] for _, _, b, _, _ in raw)
    x1 = max(b[2] for _, _, b, _, _ in raw)
    y0 = min(b[1] for _, _, b, _, _ in raw)
    y1 = max(b[3] for _, _, b, _, _ in raw)
    dx, dy = -(x0 + x1) / 2, -(y0 + y1) / 2
    shells = []
    for ch, moved, box, _native, _x in raw:
        moved = [c + [dx, dy] for c in moved]
        box = (box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy)
        shells.append(col.Letter(ch, [], moved, box))
    if merge_joins:
        return _plan_merged(shells, ac)
    out = []
    for sh, (_ch, _moved, _box, native, x) in zip(shells, raw):
        # Plan each glyph in its own font frame and move the result into
        # place (P1-27). The planner is not translation-invariant: shifting a
        # glyph changes float rounding enough to flip discrete choices (a
        # DejaVu Sans Bold "B" at 6 mm planned three different ways alone,
        # first in "Br", and after an "x"). Planning the same input every
        # time makes a letter's plan independent of where it sits.
        allp = np.vstack(native)
        nbox = (allp[:, 0].min(), allp[:, 1].min(), allp[:, 0].max(), allp[:, 1].max())
        shift = (x + dx, dy)
        try:
            options: list = []
            lt, check = _plan_glyph(native, nbox, sh.char, height_mm, spacing, ac, col, options_out=options)
        except Exception as exc:  # noqa: BLE001 - one unplannable glyph falls back alone
            out.append(PlannedLetter(sh.char, [], [[tuple(map(float, p)) for p in c] for c in sh.outline],
                                     False, {}, f"no column plan ({type(exc).__name__}: {str(exc)[:80]})"))
            continue
        planned = flag_stacked(_from_letter(lt, bool(check["ok"]), check))
        if search_junctions and not planned.ok and options:
            planned = _search_junctions(native, nbox, sh.char, height_mm, spacing, ac, col, options) or planned
        if join_seams and planned.ok and "junction_choices" in planned.check:
            planned = _join_text_seams(native, nbox, sh.char, height_mm, spacing, ac, col, planned) or planned
        out.append(_shifted(planned, shift))
    return out


def _plan_glyph(native, nbox, char, height_mm, spacing, ac, col, choices=None, options_out=None):
    """One glyph's columns and flat check, in its own font frame (plan_text's steps per letter,
    mirroring art_columns.text_columns: letter_strokes -> tuck_order -> letter_columns (flat,
    tucked) -> trim_tips -> flat_check). choices: junction cuts other than the planner's own rule
    (autostrokes.letter_strokes)."""
    from cli_anything_inkstitch.planner.autostrokes import letter_strokes

    strokes = letter_strokes(native, height_mm, overlap_feet=True, choices=choices, options_out=options_out)
    strokes = col.tuck_order(strokes, native, nbox)
    cols = col.letter_columns(strokes, native, nbox, spacing,
                              col.RING_OVERLAP_MM, col.BUTT_OVERLAP_MM, tuck=True)
    lt = col.Letter(char, [ac.trim_tips(c) for c in cols], native, nbox,
                    strokes, butt_overlap=col.BUTT_OVERLAP_MM)
    return lt, ac.flat_check(lt)


# Hard seams in lettering (P1-26b). The planner can cut one stroke into two columns that meet end to
# end where the outline has no corner: DejaVu Sans Bold "B" at 6 mm had each bowl in two pieces split
# at its right side, and the lower bowl's upper piece fanned into the waist, so its stitches tangled
# with the upper bowl's there. plan_shapes already joins such pieces for artwork (_join_seamed_strokes,
# column_checks.seams); this does the same with plan_text's own steps: the strokes behind each hard
# seam are chained into one, the letter is re-planned, and each joined column's rails are laid on the
# outline (follow_outline). The joined plan is kept only if it passes every check a plan must pass
# (flat_check, flag_stacked, the search gate), has fewer hard seams and no more fans.
# Only re-cut letters (the junction search's) are joined, so no letter that passes as planned changes.
# Measured on all 19 survey and 10 mm letters it would join: whole-letter top-layer crossings (within
# and between columns, underlay and ties off) went down for 18 (DejaVu Sans Bold "B" 6 mm 79 -> 41,
# Inter Bold "B" 6 mm 144 -> 53) and up for Caladea "c" 6 mm (4 -> 19: its ball terminal folds into
# the joined column). No plan-level measure separated that one (docs/evidence/P1-26/README.md, P1-26b),
# so letters that pass as planned are left alone until one does.
def _join_text_seams(native, nbox, char, height_mm, spacing, ac, col, planned) -> PlannedLetter | None:
    from cli_anything_inkstitch.trace import column_checks as cc

    choices = planned.check.get("junction_choices")
    choices = {tuple(map(int, k.split(":"))): tuple(v) for k, v in choices.items()} if choices else None
    lt, _chk = _plan_glyph(native, nbox, char, height_mm, spacing, ac, col, choices=choices)
    if len(lt.columns) < 2 or len(lt.strokes) != len(lt.columns):
        return None
    cols = [[(tuple(map(float, a)), tuple(map(float, b))) for a, b in c.pairs] for c in lt.columns]
    contours = [[tuple(map(float, p)) for p in c] for c in native]
    seams = cc.seams(cols, contours, [bool(c.closed) for c in lt.columns])
    joins = [x["columns"] for x in seams if x["kind"] == "hard_seam"]
    if not joins:
        return None
    parent = list(range(len(cols)))

    def find(k):
        while parent[k] != k:
            k = parent[k]
        return k
    for a, b in joins:
        parent[find(a)] = find(b)
    groups, seen = [], {}
    for k in range(len(cols)):
        r = find(k)
        if r not in seen:
            seen[r] = len(groups)
            groups.append([])
        groups[seen[r]].append(k)
    strokes = _chain(lt.strokes, groups)
    try:
        new_cols = col.letter_columns(strokes, native, nbox, spacing,
                                      col.RING_OVERLAP_MM, col.BUTT_OVERLAP_MM, tuck=True)
        new_cols = [ac.trim_tips(c) for c in new_cols]
    except Exception:  # noqa: BLE001 - a chain the planner can't carry through is no candidate
        return None
    if len(new_cols) != len(groups):
        return None
    for g, grp in enumerate(groups):
        if len(grp) > 1 and not new_cols[g].closed:
            pairs = [(tuple(map(float, a)), tuple(map(float, b))) for a, b in new_cols[g].pairs]
            on = follow_outline(pairs, contours)
            new_cols[g] = col.Column(pairs=[(tuple(a), tuple(b)) for a, b in on],
                                     curve=[False] * len(on), closed=False)
    lt2 = col.Letter(char, new_cols, native, nbox, strokes, butt_overlap=col.BUTT_OVERLAP_MM)
    check = ac.flat_check(lt2)
    if not check["ok"]:
        return None
    new = flag_stacked(_from_letter(lt2, True, check))
    if not new.ok:
        return None
    q = plan_quality(new)
    if not _search_gate(q):
        return None
    before, after = seam_report(planned), seam_report(new)
    if not (after["hard_seams"] < before["hard_seams"] and after["fans"] <= before["fans"]):
        return None
    new.check["joined_strokes"] = [list(grp) for grp in groups if len(grp) > 1]
    new.check["join_quality"] = q
    if choices:
        new.check["junction_choices"] = planned.check["junction_choices"]
    return new


# Junction search (P1-26). The planner cuts a letter at each medial-axis junction by one rule: the
# straightest pair of branches runs on through, the rest butt against it. Where that rule picks the
# wrong pair (a "B"'s upper bowl run on down into the lower one, a "Q" tail along its ring), the
# columns stack and the letter fails. For a letter that fails, every other way to cut each junction
# is tried: another pair through, or none (a corner). The plan kept is the passing one whose columns
# overlap least, judged by the same checks (flat_check and flag_stacked, thresholds unchanged). A
# letter that passes as planned is never searched, so its plan is unchanged.
SEARCH_MAX_PLANS = 160     # at most this many re-plans per letter (one plan is ~10-60 ms at 6 mm)
# The checks alone are not enough to trust a searched plan: by them, 61 of the 84 failing survey
# letters "passed" after the search, but looked at, many were plainly wrong (a Q tail laid along its
# ring and out the other side, which the stacked detector reads as a crossing; thin serif letters
# planned with whole arms left bare). So a searched plan must also be as good as a typical letter
# that passes as planned: each measure at or under the 90th percentile of the 1,135 passing survey
# plans (docs/evidence/P1-26/README.md, gate.py). Measured on those plans: bare share of the whole
# glyph p90 13.45 %; widest overlap of two columns, in squares of their widths, p90 0.49; worst rung
# lean from square to its column's centreline, p90 36.35 deg; widest rung against its column's
# median width, p90 1.81 (added after an Inter Bold "R" passed the first three with one rung
# stretched from the stem across the waist to the bowl: 3.61); and a column must not lie on itself:
# no two non-neighbouring rungs cross (p90 0), and the area its own quads overlap, in squares of its
# width, p90 0.091 (both added after a re-cut Liberation Sans Bold "a" at 20 mm, whose bowl closed
# back across its stem, passed the rest and sewed 90 top-layer crossings where it had 0).
SEARCH_BARE_PCT = 13.45
SEARCH_OVERLAP_SQUARES = 0.49
SEARCH_TILT_DEG = 36.35
SEARCH_WIDTH_RATIO = 1.81
SEARCH_SELF_CROSSED = 0
SEARCH_SELF_OVERLAP_SQUARES = 0.091


def plan_quality(planned: PlannedLetter) -> dict:
    """The search gate's measures (see SEARCH_BARE_PCT): bare % of the whole glyph, the widest
    overlap between two columns in squares of their median widths, the worst rung lean (deg), the
    widest rung against its column's median width, and how much a column lies on itself (non-
    neighbouring rungs that cross; area its quads overlap, in squares of its width)."""
    import statistics

    from shapely.geometry import LineString, Polygon
    from shapely.ops import unary_union

    polys = sorted([Polygon(c).buffer(0) for c in planned.contours if len(c) >= 3], key=lambda p: -p.area)
    g = None
    for p in polys:
        g = p if g is None else (g.difference(p) if g.contains(p.representative_point()) else g.union(p))
    shapes = [column_shape(c) for c in planned.columns]
    union = unary_union(shapes) if shapes else Polygon()
    bare = g.difference(union).area / g.area * 100 if g is not None and g.area > 0 else 100.0
    ws = [statistics.median(c.widths()) for c in planned.columns]
    squares = 0.0
    for i in range(len(shapes)):
        for j in range(i + 1, len(shapes)):
            squares = max(squares, shapes[i].intersection(shapes[j]).area / max(ws[i] * ws[j], 1e-6))
    tilt = max([_max_tilt_deg(list(zip(c.left, c.right))) for c in planned.columns] or [0.0])
    stretch = max([max(c.widths()) / max(w, 1e-6) for c, w in zip(planned.columns, ws)] or [1.0])
    self_crossed, self_sq = 0, 0.0
    for c, w, shape in zip(planned.columns, ws, shapes):
        rungs = [LineString(p) for p in zip(c.left, c.right)]
        self_crossed = max(self_crossed, sum(1 for i in range(len(rungs)) for j in range(i + 2, len(rungs))
                                             if rungs[i].length and rungs[j].length and rungs[i].crosses(rungs[j])))
        pairs = list(zip(c.left, c.right))
        total = 0.0
        for (a0, b0), (a1, b1) in zip(pairs, pairs[1:]):
            q = Polygon([a0, a1, b1, b0])
            total += (q if q.is_valid else q.buffer(0)).area
        self_sq = max(self_sq, (total - shape.area) / max(w * w, 1e-6))
    return {"bare_pct": round(bare, 2), "overlap_squares": round(squares, 2), "tilt_deg": round(tilt, 1),
            "width_ratio": round(stretch, 2), "self_crossed": self_crossed,
            "self_overlap_squares": round(self_sq, 3)}


def _search_gate(q: dict) -> bool:
    return (q["bare_pct"] <= SEARCH_BARE_PCT and q["overlap_squares"] <= SEARCH_OVERLAP_SQUARES
            and q["tilt_deg"] <= SEARCH_TILT_DEG and q["width_ratio"] <= SEARCH_WIDTH_RATIO
            and q["self_crossed"] <= SEARCH_SELF_CROSSED
            and q["self_overlap_squares"] <= SEARCH_SELF_OVERLAP_SQUARES)


def _junction_options(n_ends: int) -> list[tuple]:
    pairs = [("pair", a, b) for a in range(n_ends) for b in range(a + 1, n_ends)]
    return pairs + ([("none",)] if n_ends >= 2 else [])


def _search_junctions(native, nbox, char, height_mm, spacing, ac, col, options) -> PlannedLetter | None:
    import itertools

    keys = [(pi, jo) for pi, jo, _n in options]
    opts = {(pi, jo): _junction_options(n) for pi, jo, n in options}
    # one junction changed at a time, then two
    trials: list[dict] = [{k: o} for k in keys for o in opts[k]]
    trials += [{k1: o1, k2: o2} for k1, k2 in itertools.combinations(keys, 2)
               for o1 in opts[k1] for o2 in opts[k2]]
    best = None
    for choices in trials[:SEARCH_MAX_PLANS]:
        try:
            lt, check = _plan_glyph(native, nbox, char, height_mm, spacing, ac, col, choices=choices)
        except Exception:  # noqa: BLE001 - a cut the planner can't carry through is no candidate
            continue
        if not check["ok"]:
            continue
        planned = flag_stacked(_from_letter(lt, True, check))
        if not planned.ok:
            continue
        q = plan_quality(planned)
        if not _search_gate(q):
            continue
        planned.check["search_quality"] = q
        score = check["overlap_mm2"]
        if best is None or score < best[0] - 1e-9:
            planned.check["junction_choices"] = {f"{k[0]}:{k[1]}": list(v) for k, v in choices.items()}
            best = (score, planned)
    return None if best is None else best[1]


def _shifted(lt: PlannedLetter, shift) -> PlannedLetter:
    """lt moved by shift (mm): columns, outline and the check's positions."""
    sx, sy = float(shift[0]), float(shift[1])

    def mv(pts):
        return [(px + sx, py + sy) for px, py in pts]
    check = dict(lt.check)
    if check.get("bare_patches"):
        check["bare_patches"] = [
            {**g, "at": [round(g["at"][0] + sx, 1), round(g["at"][1] + sy, 1)]}
            if "at" in g else g for g in check["bare_patches"]]
    return PlannedLetter(lt.char,
                         [PlannedColumn(mv(c.left), mv(c.right), c.closed) for c in lt.columns],
                         [mv(c) for c in lt.contours], lt.ok, check, lt.error)


# A letter fails its plan when one satin column lies mostly on top of another
# (P1-10). The planner's flat_check counts only consecutive crossed rungs and a
# per-join overlap allowance (48 mm2 for DejaVu Sans Bold "B" at 6 mm, which
# overlapped 2.4), so a column laid over its neighbour passed: the engine sews
# both layers, crossing at an angle (the twisted "B" waist, a "Q" tail run along
# its ring). Starting points, tunable -- measured on 1,116 glyph plans (A-Z a-z
# 0-9 at 6 and 4 mm, 10 fonts; docs/evidence/P1-10/README.md):
# * share: the glyphs at 0.40 and above that were inspected by eye were stacked
#   columns; an "f" hook into its bar (an ordinary junction) scores 0.27.
#   0.35 sits between. NimbusSans-Bold "B" (0.31, a real defect) is missed.
# * overlap: serif fonts tuck a small serif column under its stem (0.1-0.4
#   mm2, the usual hand-digitized junction); the defects overlapped 0.5-7 mm2.
#   0.5 mm2 is about one junction square of a 0.7 mm column.
STACKED_SHARE_MAX = 0.35
STACKED_MIN_OVERLAP_MM2 = 0.5
STACKED_MIN_PIECE_MM2 = 0.05   # a leftover smaller than this is not "the column continues past"


def column_shape(c: PlannedColumn):
    """The area a column covers: the union of its rung-to-rung quads (mm)."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    pairs = list(zip(c.left, c.right))
    quads = []
    for (a0, b0), (a1, b1) in zip(pairs, pairs[1:]):
        q = Polygon([a0, a1, b1, b0])
        if not q.is_valid:
            q = q.buffer(0)
        if not q.is_empty:
            quads.append(q)
    return unary_union(quads) if quads else Polygon()


def stacked_columns(planned: PlannedLetter) -> dict | None:
    """The worst column of a letter that lies on top of another one, or None.

    For each pair, the smaller column's share that the larger covers. A column
    that passes through another and comes out on both sides is a crossing (a
    "t" bar over its stem), which is sewn on purpose, so it is skipped: the
    smaller column minus the larger leaves two or more pieces. Returns
    {column, under, share, overlap_mm2} for the highest share among pairs
    overlapping at least STACKED_MIN_OVERLAP_MM2."""
    shapes = [column_shape(c) for c in planned.columns]
    worst = None
    for i, si in enumerate(shapes):
        for j, sj in enumerate(shapes):
            if i == j or si.area <= 0 or (si.area, i) > (sj.area, j):
                continue                    # i is the smaller of the pair
            a = si.intersection(sj).area
            if a < STACKED_MIN_OVERLAP_MM2:
                continue
            rest = si.difference(sj)
            if sum(1 for g in getattr(rest, "geoms", [rest]) if g.area > STACKED_MIN_PIECE_MM2) >= 2:
                continue
            share = a / si.area
            if worst is None or share > worst["share"]:
                worst = {"column": i, "under": j, "share": round(share, 3), "overlap_mm2": round(a, 2)}
    return worst


def flag_stacked(planned: PlannedLetter, max_share: float = STACKED_SHARE_MAX) -> PlannedLetter:
    """Fail a letter's plan when a column is stacked on another (see STACKED_SHARE_MAX)."""
    if len(planned.columns) < 2:
        return planned
    worst = stacked_columns(planned)
    if worst is None:
        return planned
    planned.check["stacked_share"] = worst["share"]
    if worst["share"] > max_share and planned.ok:
        planned.ok = False
        planned.error = (f"column {worst['column']} lies {worst['share']:.0%} on top of column "
                         f"{worst['under']} ({worst['overlap_mm2']} mm2): sewn, the two cross")
    return planned


def _plan_merged(letters, ac) -> list[PlannedLetter]:
    """Union the letters' glyphs; plan each connected piece as one shape."""
    import numpy as np
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    glyph = unary_union([lt.glyph() for lt in letters])
    pieces = sorted(getattr(glyph, "geoms", [glyph]), key=lambda p: p.bounds[0])
    out = []
    for i, poly in enumerate(pieces):
        if not isinstance(poly, Polygon) or poly.is_empty:
            continue
        contours = [np.array(poly.exterior.coords[:-1], float)]
        contours += [np.array(r.coords[:-1], float) for r in poly.interiors]
        chars = "".join(lt.char for lt in letters
                        if lt.glyph().intersects(poly))
        sc = ac.plan_shape(i, contours)
        if sc.letter is None:
            out.append(PlannedLetter(chars, [], [[tuple(p) for p in c] for c in contours],
                                     False, {}, sc.error))
            continue
        out.append(flag_stacked(_from_letter(sc.letter, sc.ok, sc.check, chars)))
    return out


def plan_shapes(shapes: list[tuple[str, list]], one_column: bool = True,
                overrides: dict | None = None, spread_turns_on: bool = True,
                tidy_joins_on: bool = True, joint_overlap_mm: float | None = None,
                end_style: str = "path") -> list[PlannedLetter]:
    """Plan filled artwork shapes (a logo's knots, crown, heart, letters drawn as
    outlines) as satin columns, one shape at a time: the planner's
    `art_columns.plan_shape`, the same planner that drove an all-satin client
    chest logo in EmbroideryStudio. Each item is (label, contours),
    contours in mm, y up, outer ring first then holes. A shape the planner
    can't do, or whose check fails, comes back ok=False for the caller's
    fallback.

    one_column: where the planner cut one stroke into columns that meet end to
    end with no drawn corner there (an S split at its bowls: a hard seam, see
    column_checks), the pieces are joined into one stroke and re-planned, with
    rails that follow the outline. The joined plan is kept only if it passes
    the same check, with fewer hard seams and no more fans.

    overrides: label → {"split": "none" | [[x, y], ...] (cut the stroke there,
    mm y up), "seam": [x, y] (where a ring starts), "rungs": [[[x1, y1], [x2, y2]], ...]
    (hand-placed rungs, mm y up: see place_rungs)}.

    spread_turns_on: tilt the rungs into tight turns so the inner ends spread
    along the inner curve instead of pinching at one point (spread_turns).
    A shape with hand-placed rungs is left as placed.

    tidy_joins_on: where columns meet, trim deep overlaps, close bare wedges at junctions, and lay
    every butting end flat along the edge it meets, joint_overlap_mm under it (default
    joins.KEEP_MM, 0.4), sewn before the column it tucks under (trace/joins.py). A shape's
    override "joint_overlap_mm" sets its own.

    end_style: how free slanted ends are stitched (END_STYLES, ease_letter_ends); "path" by default.
    """
    import numpy as np

    ac, _ = require_planner()
    out = []
    for i, (label, contours) in enumerate(shapes):
        arrs = [np.asarray(c, float) for c in contours if len(c) >= 3]
        ov = (overrides or {}).get(label) or {}
        try:
            sc = ac.plan_shape(i, arrs)
        except Exception as exc:  # noqa: BLE001 - one unplannable shape falls back alone
            out.append(PlannedLetter(label, [], [[tuple(map(float, q)) for q in c] for c in arrs],
                                     False, {}, f"no column plan ({type(exc).__name__}: {str(exc)[:80]})"))
            continue
        if sc.letter is None:
            out.append(PlannedLetter(label, [], [[tuple(map(float, q)) for q in c] for c in arrs],
                                     False, {}, sc.error or "no column plan"))
            continue
        planned = _from_letter(sc.letter, bool(sc.ok), sc.check or {}, label)
        split = ov.get("split")
        if split == "none" or (one_column and split is None):
            joined = _join_seamed_strokes(i, arrs, sc, planned, force=split == "none")
            if joined is not None:
                planned = joined
        if isinstance(split, list) and split:
            cut = _split_at(i, arrs, sc, label, split)
            if cut is not None:
                planned = cut
        if ov.get("seam") is not None:
            planned = _move_ring_seam(planned, ov["seam"])
        do_ease = False
        if ov.get("rungs"):
            planned = place_rungs(planned, ov["rungs"])
        elif spread_turns_on:
            planned = spread_letter_turns(planned)
            do_ease = True
        if tidy_joins_on:
            # Run even on a rungs-override shape: tidy_joins works on where the shape's own
            # columns MEET (overlaps/wedges), which is orthogonal to interior rung placement,
            # and place_rungs has already run above. Skipping it left override shapes un-tidied.
            from cli_anything_inkstitch.trace.joins import KEEP_MM, tidy_joins
            keep = ov.get("joint_overlap_mm", joint_overlap_mm)
            planned = tidy_joins(planned, keep_mm=KEEP_MM if keep is None else float(keep))
        if do_ease:
            # After tidy_joins, so the ease works on the final end cuts (a junction end may have been
            # trimmed/snapped) and nothing undoes it. A hand-placed-rungs shape is left as placed.
            planned = ease_letter_ends(planned, keep_mm=None if not tidy_joins_on else
                                       (KEEP_MM if keep is None else float(keep)),
                                       end_style=end_style)
        thin = thin_column_warnings(planned)
        if thin:
            planned.check["thin_columns"] = thin
        out.append(planned)
    return out


MIN_SATIN_MM = 0.8       # thinner, a satin sews as a thread line (small lettering keeps >= ~0.8 mm)
THIN_WARN_MM = 0.75      # warn below this: 0.75-0.8 mm columns sew fine, so no noise for them
HAIRLINE_RUN_MM = 12.0   # a thin column this long is a drawn line, which wants a running stitch


def _centre_length(c: PlannedColumn) -> float:
    mid = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(c.left, c.right)]
    return sum(math.dist(p, q) for p, q in zip(mid, mid[1:]))


def thin_column_warnings(planned: PlannedLetter) -> list[dict]:
    """Columns too thin to sew well AT THIS SIZE, for the report (Thready / Bob 11/15: that's an art
    problem, prepped or thickened by the digitizer as Bob did the HIDA stacked logo; the planner
    warns, it doesn't widen or re-stitch). Each: column index, median width and length in mm, and
    a hint: "hairline" (long: a drawn line, wants a running/bean stitch) or "small stroke"
    (small lettering: thicken to >= MIN_SATIN_MM, four_threads/embroidery_knowledge/small_lettering.md)."""
    out = []
    for k, c in enumerate(planned.columns):
        ws = sorted(c.widths())
        w = ws[len(ws) // 2] if ws else 0.0
        if w >= THIN_WARN_MM:
            continue
        length = _centre_length(c)
        out.append({"column": k, "width_mm": round(w, 2), "length_mm": round(length, 1),
                    "hint": "hairline" if length >= HAIRLINE_RUN_MM and not c.closed else "small stroke"})
    return out


def outline_width_mm(contours) -> float:
    """A shape's mean stroke width from its outline: 2 x area / perimeter (exact for a long strip)."""
    g = glyph_polygon(contours)
    return 2 * g.area / g.length if g is not None and g.length else 0.0


def hairline_centre(contours, step_mm: float = 0.5) -> list[tuple[float, float]] | None:
    """The centre line of a thin single-ring sliver (a hairline arc): the outline split at its two
    farthest-apart points into two sides, each resampled by arc length, averaged. None for a shape
    with holes or more than one ring (not a simple line)."""
    import numpy as np

    rings = [c for c in contours if len(c) >= 3]
    if len(rings) != 1:
        return None
    ring = np.asarray(rings[0], float)
    n = len(ring)
    sub = ring[:: max(1, n // 400)]
    d = np.hypot(sub[:, None, 0] - sub[None, :, 0], sub[:, None, 1] - sub[None, :, 1])
    a, b = np.unravel_index(int(np.argmax(d)), d.shape)
    ia = int(np.argmin(np.hypot(*(ring - sub[a]).T)))
    ib = int(np.argmin(np.hypot(*(ring - sub[b]).T)))
    i, j = sorted((ia, ib))
    side1 = ring[i:j + 1]
    side2 = np.concatenate([ring[j:], ring[:i + 1]])[::-1]

    def resample(line, m):
        s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(line, axis=0).T))])
        t = np.linspace(0, s[-1], m)
        return np.column_stack([np.interp(t, s, line[:, 0]), np.interp(t, s, line[:, 1])])

    if len(side1) < 2 or len(side2) < 2:
        return None
    length = float(d[a, b])
    m = max(8, int(length / step_mm))
    mid = (resample(side1, m) + resample(side2, m)) / 2
    return [tuple(map(float, q)) for q in mid]


def seam_report(planned: PlannedLetter) -> dict:
    from cli_anything_inkstitch.trace import column_checks as cc

    cols = [list(zip(c.left, c.right)) for c in planned.columns]
    seams = cc.seams(cols, planned.contours, [c.closed for c in planned.columns])
    return {"hard_seams": sum(1 for x in seams if x["kind"] == "hard_seam"),
            "fans": sum(len(cc.fans(c)) for c in cols), "turns": sum(len(cc.turns(c)) for c in cols),
            "seams": seams}


def _letter_from_pairs(ac, i, arrs, box, strokes, pair_lists, closed):
    from cli_anything_inkstitch.planner import columns as col

    cols = [col.Column(pairs=[(tuple(l), tuple(r)) for l, r in pl], curve=[False] * len(pl), closed=c)
            for pl, c in zip(pair_lists, closed)]
    return col.Letter(str(i), cols, arrs, box, strokes)


def _chain(strokes, groups_of):
    """Strokes joined end to end, in order, oriented to run on. groups_of: list of index lists."""
    import numpy as np
    from cli_anything_inkstitch.planner import columns as col

    out = []
    for grp in groups_of:
        if len(grp) == 1:
            out.append(strokes[grp[0]])
            continue
        # order: start from an index whose stroke has only one joined neighbour in the group
        pts = {k: np.asarray(strokes[k].path, float) for k in grp}
        rest = list(grp)
        def ends(k):
            return pts[k][0], pts[k][-1]
        # the chain end: the stroke whose nearest other end is farthest away
        def nearest(k, e):
            return min(np.hypot(*(e - x)) for q in rest if q != k for x in ends(q))
        first = max(rest, key=lambda k: max(nearest(k, ends(k)[0]), nearest(k, ends(k)[1])))
        a0, a1 = ends(first)
        path = list(pts[first]) if nearest(first, a1) <= nearest(first, a0) else list(pts[first][::-1])
        cut0 = strokes[first].start_cut if nearest(first, a1) <= nearest(first, a0) else strokes[first].end_cut
        rest.remove(first)
        cut1 = strokes[first].end_cut
        while rest:
            tail = path[-1]
            k = min(rest, key=lambda q: min(np.hypot(*(tail - x)) for x in ends(q)))
            q0, q1 = ends(k)
            fwd = np.hypot(*(tail - q0)) <= np.hypot(*(tail - q1))
            seg = list(pts[k]) if fwd else list(pts[k][::-1])
            cut1 = strokes[k].end_cut if fwd else strokes[k].start_cut
            # the joint: drop the ends of both strokes that lie within the gap of where they meet,
            # so the joined centreline turns through the joint instead of doubling back
            gap = np.hypot(*(tail - seg[0]))
            mid = (tail + seg[0]) / 2
            while len(path) > 2 and np.hypot(*(path[-1] - mid)) < gap:
                path.pop()
            while len(seg) > 2 and np.hypot(*(seg[0] - mid)) < gap:
                seg.pop(0)
            path += seg
            rest.remove(k)
        out.append(col.Stroke(path=[tuple(map(float, p)) for p in path], smooth=True,
                              start_cut=cut0, end_cut=cut1))
    return out


def _join_seamed_strokes(i, arrs, sc, planned: PlannedLetter, force: bool = False):
    """Re-plan with the strokes behind each hard seam joined (see plan_shapes)."""
    from cli_anything_inkstitch.trace import column_checks as cc

    ac, _ = require_planner()
    lt = sc.letter
    if len(lt.columns) < 2 or len(lt.strokes) != len(lt.columns):
        return None
    cols = [[(tuple(map(float, a)), tuple(map(float, b))) for a, b in c.pairs] for c in lt.columns]
    closed = [bool(c.closed) for c in lt.columns]
    seams = cc.seams(cols, [c.tolist() for c in arrs], closed)
    joins = [x["columns"] for x in seams if x["kind"] == "hard_seam" or (force and x["kind"] == "corner_join")]
    if not joins:
        return None
    parent = list(range(len(cols)))
    def find(k):
        while parent[k] != k:
            k = parent[k]
        return k
    for a, b in joins:
        parent[find(a)] = find(b)
    groups, seen = [], {}
    for k in range(len(cols)):                      # keep sewing order: a group sews where its first stroke did
        r = find(k)
        if r not in seen:
            seen[r] = len(groups)
            groups.append([])
        groups[seen[r]].append(k)
    strokes = _chain(lt.strokes, groups)
    try:
        sc2 = ac.plan_shape(i, arrs, strokes=strokes)
    except Exception:  # noqa: BLE001
        return None
    if sc2.letter is None:
        return None
    joined_idx = [g for g, grp in enumerate(groups) if len(grp) > 1]
    pairs = [[(tuple(map(float, a)), tuple(map(float, b))) for a, b in c.pairs] for c in sc2.letter.columns]
    for g in joined_idx:
        if g < len(pairs):
            ring = outline_column(pairs[g], [c.tolist() for c in arrs]) if len(arrs) == 1 else None
            if ring:
                # outline_column pairs the two outline arcs in proportion between sparse anchors; where
                # the arcs' lengths differ (after an S's bowl) the rungs lean ~30 deg on the straight
                # spine. Re-pair square to the middle; spread_turns then leans only the tight turns.
                med = medial_rungs(ring)
                if med:
                    spread, _ = spread_turns(med)
                    if _crossed(spread) <= _crossed(med):
                        med = spread
                    if _crossed(med) <= _crossed(ring):
                        ring = med
            pairs[g] = ring or follow_outline(pairs[g], [c.tolist() for c in arrs])
    lt2 = _letter_from_pairs(ac, i, arrs, sc2.letter.box, strokes, pairs, [bool(c.closed) for c in sc2.letter.columns])
    check = ac.flat_check(lt2)
    new = _from_letter(lt2, bool(check["ok"]), check, planned.char)
    before, after = seam_report(planned), seam_report(new)
    if not force and not (check["ok"] and check["crossed_pairs"] == 0
                          and after["hard_seams"] < before["hard_seams"] and after["fans"] <= before["fans"]):
        return None
    new.check["joined_strokes"] = [list(grp) for grp in groups if len(grp) > 1]
    return new


def follow_outline(pairs, contours, on_mm: float = 0.15, sag_mm: float = 0.1, step_mm: float = 1.0):
    """A column's rails made to follow the outline between its pairs.

    The engine sews straight between a column's rail nodes, so on a curve a rail drawn
    pair to pair cuts the corner (a chord), leaving the outline's bulge bare. Where both of
    a rail's consecutive points lie on the same outline ring (within on_mm), and the outline
    between them sags more than sag_mm from the chord, pairs are added every ~step_mm along it.
    Both rails get the same number of new pairs, spaced in proportion along each, which is how the
    engine spreads stitches between two pairs anyway."""
    from shapely.geometry import LinearRing, LineString, Point

    rings = [LinearRing(c) for c in contours if len(c) >= 3]

    def arc(a, b):
        pa, pb = Point(a), Point(b)
        for r in rings:
            if r.distance(pa) <= on_mm and r.distance(pb) <= on_mm:
                L = r.length
                sa, sb = r.project(pa), r.project(pb)
                f, bk = (sb - sa) % L, (sa - sb) % L
                if min(f, bk) > 4 * max(Point(a).distance(pb), 1e-6) + 1.0:
                    return None                       # not the short way round: a different stretch
                return (r, sa, f) if f <= bk else (r, sa, -bk)
        return None

    def sample(spec, a, b, t):
        if spec is None:
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        r, s0, ln = spec
        q = r.interpolate((s0 + ln * t) % r.length)
        return (q.x, q.y)

    def sags(spec, a, b):
        if spec is None:
            return 0.0, 0.0
        r, s0, ln = spec
        chord = LineString([a, b])
        n = max(2, int(abs(ln) / 0.2))
        dev = max(chord.distance(Point(*sample(spec, a, b, k / n))) for k in range(n + 1))
        return dev, abs(ln)

    out = [pairs[0]]
    for (l0, r0), (l1, r1) in zip(pairs, pairs[1:]):
        sl, sr = arc(l0, l1), arc(r0, r1)
        dl, ll = sags(sl, l0, l1)
        dr, lr = sags(sr, r0, r1)
        m = 0
        if max(dl, dr) > sag_mm:
            m = max(1, int(max(ll, lr) / step_mm))
        for k in range(1, m):
            t = k / m
            out.append((sample(sl if dl > sag_mm / 4 else None, l0, l1, t),
                        sample(sr if dr > sag_mm / 4 else None, r0, r1, t)))
        out.append((l1, r1))
    return out


def outline_column(pairs, contours, on_mm: float = 0.15, step_mm: float = 1.0):
    """A column whose rails ARE the outline: for a shape with one contour sewn as one column
    (an S), the outline splits at the column's two end cuts into its two rails. The planned pairs
    whose both points lie on the outline stay as anchors (where the stitch angle is set); between
    anchors, pairs follow both outline arcs in proportion every ~step_mm. None if the end pairs
    aren't on the outline or the arcs don't run one each way."""
    from shapely.geometry import LinearRing, Point

    ring = LinearRing(contours[0])
    L = ring.length
    on = lambda p: ring.distance(Point(p)) <= on_mm
    if len(pairs) < 2 or not (on(pairs[0][0]) and on(pairs[0][1]) and on(pairs[-1][0]) and on(pairs[-1][1])):
        return None
    pos = lambda p: ring.project(Point(p))
    l0, r0, l1, r1 = pos(pairs[0][0]), pos(pairs[0][1]), pos(pairs[-1][0]), pos(pairs[-1][1])
    # the left rail runs from l0 to l1 one way round, the right from r0 to r1 the other way, and
    # neither passes the other's ends
    def span(a, b, d):
        return (b - a) % L if d > 0 else (a - b) % L
    def inside(x, a, ln, d):
        return 0 < span(a, x, d) < ln
    best = None
    for d in (1, -1):
        ll, lr = span(l0, l1, d), span(r0, r1, -d)
        if not (inside(r0, l0, ll, d) or inside(r1, l0, ll, d) or inside(l0, r0, lr, -d) or inside(l1, r0, lr, -d)):
            best = (d, ll, lr)
    if best is None:
        return None
    d, ll, lr = best
    if ll <= 0 or lr <= 0:
        return None
    anchors = [(0.0, 0.0)]
    for l, r in pairs[1:-1]:
        if on(l) and on(r):
            tl, tr = span(l0, pos(l), d) / ll, span(r0, pos(r), -d) / lr
            if anchors[-1][0] < tl < 1 and anchors[-1][1] < tr < 1:
                anchors.append((tl, tr))
    anchors.append((1.0, 1.0))
    at = lambda s0, ln, dd, t: ring.interpolate((s0 + dd * ln * t) % L)
    out = []
    for (a0, b0), (a1, b1) in zip(anchors, anchors[1:]):
        m = max(1, int(round(max((a1 - a0) * ll, (b1 - b0) * lr) / step_mm)))
        for k in range(m):
            t = k / m
            pl = at(l0, ll, d, a0 + (a1 - a0) * t)
            pr = at(r0, lr, -d, b0 + (b1 - b0) * t)
            out.append(((pl.x, pl.y), (pr.x, pr.y)))
    out.append((tuple(pairs[-1][0]), tuple(pairs[-1][1])))
    out[0] = (tuple(pairs[0][0]), tuple(pairs[0][1]))
    return out


def medial_rungs(pairs, step_mm: float = 0.8, smooth_mm: float = 1.5):
    """Re-pair a column so every rung is square to its middle line: the middle is traced from the
    left rail to the nearest point of the right, smoothed over smooth_mm and resampled every step_mm;
    at each sample the line along the normal is cut by both rails. Samples whose hits don't move on
    along both rails (the inside of a tight turn) are dropped, so the turn keeps sparse pairs for
    spread_turns to tilt. End pairs are kept as planned. None if fewer than 3 pairs come out."""
    import numpy as np
    from shapely.geometry import LineString, Point

    if len(pairs) < 3:
        return None
    left = [tuple(map(float, p[0])) for p in pairs]
    right = [tuple(map(float, p[1])) for p in pairs]
    Lr, Rr = LineString(left), LineString(right)
    if Lr.length < 2 * step_mm or Rr.length < 2 * step_mm:
        return None
    mids = []
    for t in np.arange(0, Lr.length + 1e-9, 0.25):
        pl = Lr.interpolate(t)
        pr = Rr.interpolate(Rr.project(pl))
        mids.append(((pl.x + pr.x) / 2, (pl.y + pr.y) / 2))
    mids = np.asarray(mids)
    s = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(mids, axis=0).T))])
    keep = np.concatenate([[True], np.diff(s) > 1e-6])
    mids, s = mids[keep], s[keep]
    if len(mids) < 3:
        return None
    sm = np.empty_like(mids)
    for i in range(len(mids)):
        w = np.abs(s - s[i]) <= smooth_mm
        sm[i] = mids[w].mean(axis=0)
    ss = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(sm, axis=0).T))])
    if ss[-1] < 2 * step_mm:
        return None
    t = np.arange(step_mm, ss[-1] - step_mm / 2, step_mm)
    mx, my = np.interp(t, ss, sm[:, 0]), np.interp(t, ss, sm[:, 1])
    width = max(float(np.hypot(*np.subtract(a, b))) for a, b in zip(left, right))
    out_pos = [(0.0, 0.0)]
    for i in range(len(t)):
        a = max(0, i - 1)
        b = min(len(t) - 1, i + 1)
        tg = np.array([mx[b] - mx[a], my[b] - my[a]])
        n = np.hypot(*tg)
        if n == 0:
            continue
        nr = np.array([-tg[1], tg[0]]) / n
        m = np.array([mx[i], my[i]])
        line = LineString([tuple(m - nr * 2 * width), tuple(m + nr * 2 * width)])
        hits = []
        for rail in (Lr, Rr):
            x = line.intersection(rail)
            pts = [g for g in getattr(x, "geoms", [x]) if g.geom_type == "Point" and not g.is_empty]
            if not pts:
                break
            hits.append(rail.project(min(pts, key=lambda g: g.distance(Point(m)))))
        if len(hits) != 2:
            continue
        sl, sr = hits
        if sl > out_pos[-1][0] + 0.05 and sr > out_pos[-1][1] + 0.05 and sl < Lr.length - 0.05 and sr < Rr.length - 0.05:
            out_pos.append((sl, sr))
    if len(out_pos) < 3:
        return None
    out_pos.append((Lr.length, Rr.length))
    # Where samples were dropped (inside a tight turn) one rail has a long gap: the engine would sew
    # its chord and cut the outline's corner. Fill it with pairs in proportion, as between anchors.
    dense = [out_pos[0]]
    for (a0, b0), (a1, b1) in zip(out_pos, out_pos[1:]):
        m = int(np.ceil(max(a1 - a0, b1 - b0) / step_mm))
        for k in range(1, m):
            dense.append((a0 + (a1 - a0) * k / m, b0 + (b1 - b0) * k / m))
        dense.append((a1, b1))
    out = [(left[0], right[0])]
    for sl, sr in dense[1:-1]:
        pl, pr = Lr.interpolate(sl), Rr.interpolate(sr)
        out.append(((pl.x, pl.y), (pr.x, pr.y)))
    out.append((left[-1], right[-1]))
    return out


# ---------------------------------------------------------------- tight turns

# Where a column turns tightly, its inner rail is much shorter than its outer. The engine spreads a
# stretch's stitches in proportion along each rail between two consecutive pairs, so if the planner
# set a run of pairs whose inner ends sit within a millimetre while the outer ends sweep a whole
# bowl, every stitch in that run starts from nearly one point: a pinch, thread piled on the inside
# and gaps outside. A digitizer instead tilts the rungs into the turn. The inner ends start the turn
# earlier and finish it later, spread evenly along the inner curve, and short stitches thin the
# inside. spread_turns does the tilting.
TURN_RATIO = 0.25        # a span whose shorter rail moves less than this share of the longer one
TURN_MIN_MM = 0.2        # ...ignored if the longer rail moves less than this
TURN_MAX_TILT_DEG = 55.0  # a rung may lean this far from square to the column, no further


def _cum(points):
    out = [0.0]
    for a, b in zip(points, points[1:]):
        out.append(out[-1] + math.dist(a, b))
    return out


def _span_ratios(sL, sR):
    """Per span: (shorter rail's move / longer rail's move, longer move)."""
    out = []
    for k in range(len(sL) - 1):
        a, b = sL[k + 1] - sL[k], sR[k + 1] - sR[k]
        lo, hi = min(a, b), max(a, b)
        out.append((lo / hi if hi > 1e-9 else 1.0, hi))
    return out


def _max_tilt_deg(pairs) -> float:
    """How far the column's rungs lean from square to its centreline, worst case."""
    mids = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in pairs]
    worst = 0.0
    for k in range(1, len(pairs) - 1):
        tx, ty = mids[k + 1][0] - mids[k - 1][0], mids[k + 1][1] - mids[k - 1][1]
        rx, ry = pairs[k][1][0] - pairs[k][0][0], pairs[k][1][1] - pairs[k][0][1]
        tn, rn = math.hypot(tx, ty), math.hypot(rx, ry)
        if tn < 1e-9 or rn < 1e-9:
            continue
        # a square rung is perpendicular to the centreline: |cos| between them is 0
        c = abs(tx * rx + ty * ry) / (tn * rn)
        worst = max(worst, math.degrees(math.asin(min(1.0, c))))
    return worst


def spread_turns(pairs, ratio: float = TURN_RATIO, max_tilt_deg: float = TURN_MAX_TILT_DEG):
    """A column's pairs with the inner ends of tight turns spread along the inner rail.

    Each run of spans where one rail barely moves (shorter/longer below `ratio`) is widened a pair at
    a time, and inside it both rails' pair positions are made even (the converged result of smoothing
    them). The run grows until every span in it reaches `ratio` or a rung would lean more than
    max_tilt_deg; the last widening that kept the tilt is used. Rails are the column's own (the
    polylines through its pairs, which follow the outline), so the outline is unchanged; the end
    pairs (the column's cuts) never move. Returns (pairs, changed)."""
    from shapely.geometry import LineString

    n = len(pairs)
    if n < 5:
        return pairs, False
    Lp, Rp = [tuple(p[0]) for p in pairs], [tuple(p[1]) for p in pairs]
    sL, sR = _cum(Lp), _cum(Rp)
    if sL[-1] < 1e-6 or sR[-1] < 1e-6:
        return pairs, False
    rL, rR = LineString(Lp), LineString(Rp)
    bad = [k for k, (r, hi) in enumerate(_span_ratios(sL, sR)) if r < ratio and hi >= TURN_MIN_MM]
    if not bad:
        return pairs, False
    # group the bad spans into runs (spans k..j means pairs k..j+1)
    runs = []
    for k in bad:
        if runs and k <= runs[-1][1] + 2:
            runs[-1][1] = k
        else:
            runs.append([k, k])
    base_tilt = _max_tilt_deg(pairs)
    tilt_cap = max(max_tilt_deg, base_tilt)   # never refuse a run because the plan already leaned
    nL, nR = list(sL), list(sR)
    changed = False
    for a, b in runs:
        best = None
        lo, hi = a, b + 1                      # pair indices whose neighbours anchor the run
        while True:
            lo, hi = max(1, lo - 1), min(n - 2, hi + 1)
            tL, tR = list(nL), list(nR)
            for s, t in ((sL, tL), (sR, tR)):
                x0, x1 = s[lo - 1], s[hi + 1]
                m = hi + 1 - (lo - 1)
                for q in range(lo, hi + 1):
                    t[q] = x0 + (x1 - x0) * (q - (lo - 1)) / m
            cand = [(rL.interpolate(tL[q]).coords[0], rR.interpolate(tR[q]).coords[0]) for q in range(n)]
            cand[0], cand[-1] = pairs[0], pairs[-1]
            seg = cand[max(0, lo - 2):min(n, hi + 3)]
            if _max_tilt_deg(seg) > tilt_cap:
                break
            best = (tL, tR)
            worst = min(r for r, h in _span_ratios(tL[lo - 1:hi + 2], tR[lo - 1:hi + 2]))
            if worst >= ratio or (lo == 1 and hi == n - 2):
                break
        if best is not None:
            nL, nR = best
            changed = True
    if not changed:
        return pairs, False
    out = [(tuple(map(float, rL.interpolate(nL[q]).coords[0])), tuple(map(float, rR.interpolate(nR[q]).coords[0])))
           for q in range(n)]
    out[0], out[-1] = (tuple(pairs[0][0]), tuple(pairs[0][1])), (tuple(pairs[-1][0]), tuple(pairs[-1][1]))
    return out, True


def _crossed(pairs) -> int:
    """Consecutive rungs that cross each other (a twist the engine would sew as a bow-tie)."""
    from shapely.geometry import LineString

    return sum(1 for p, q in zip(pairs, pairs[1:])
               if LineString(p).crosses(LineString(q)))


def spread_letter_turns(planned: PlannedLetter, ratio: float = TURN_RATIO) -> PlannedLetter:
    """spread_turns on every open column of a planned shape; a column keeps its new pairs only if no
    rungs cross and it has no more fans than before. Lists the changed columns in check["spread_turns"]."""
    from cli_anything_inkstitch.trace import column_checks as cc

    done = []
    for k, c in enumerate(planned.columns):
        if c.closed:
            continue
        pairs = list(zip(c.left, c.right))
        new, changed = spread_turns(pairs, ratio)
        if not changed or _crossed(new) > _crossed(pairs) or len(cc.fans(new)) > len(cc.fans(pairs)):
            continue
        c.left, c.right = [p[0] for p in new], [p[1] for p in new]
        done.append(k)
    if done:
        planned.check["spread_turns"] = done
    return planned


# ---------------------------------------------------------------- slanted / pointed ends

# Where a column's end is cut on a slant or runs to a point (a V's tip, a diagonal leg tucked into a
# stem, a mitred corner), the end pair sits at the cut's angle while the column's interior rungs are
# square to the spine. Left to the engine, the rungs turn from square to the cut angle in the last
# couple of millimetres, so the stitches fan/pinch at the tip. A digitizer eases that turn in over a
# longer run. This is spread_turns' idea applied at the ends: smoothstep the rung angle from the end
# cut's angle at the tip to the column's own angle L mm in (StrokeStyles maps this to easing toward
# the stroke-end/L straight-transition direction; the paper gives the target angle, the easing is
# empirical). The end cut itself (the end pair) is not moved, so the outline and any junction trim
# are unchanged.
END_EASE_MM = 15.0        # ease a slanted end over about this far...
END_EASE_POINT_MM = 10.0  # ...a bit less into a near-pointed end
END_POINT_WIDTH_MM = 1.0  # an end narrower than this reads as a point
END_EASE_STEP_MM = 0.7
END_EASE_MIN_TILT_DEG = 20.0  # only ease an end whose cut leans at least this far from square
END_EASE_SPINE_FRAC = 0.6     # never ease more than this share of the column's length
# End style (P4-6, Ruky 2026-12-10: "follow the slant" for cap lettering). "path": the stitches
# keep the end cut's slant for END_HOLD_MM before the ease starts, so a V point or a slanted arm end
# reads crisp; "ease": the turn starts at the tip (the shapes-to-satin default before P4-6);
# "engine": the planner's rungs as they are (text-to-satin before P4-6).
END_HOLD_MM = 4.0
END_HOLD_SPINE_FRAC = 0.25    # never hold more than this share of the column's length
END_STYLES = ("path", "ease", "engine")
# a W's stroke leans ~15 deg off its level cut: "path" holds that too (the rungs turn 14.7 deg)
END_STYLE_MIN_TILT_DEG = {"path": 10.0, "ease": END_EASE_MIN_TILT_DEG}


def _rung_angle(pair) -> float:
    (lx, ly), (rx, ry) = pair
    return math.atan2(ry - ly, rx - lx)


def ease_end(pairs, ease_mm: float = END_EASE_MM, point_mm: float = END_EASE_POINT_MM,
             step_mm: float = END_EASE_STEP_MM, hold_mm: float = 0.0,
             min_tilt_deg: float = END_EASE_MIN_TILT_DEG):
    """Re-pair the near end (index 0) so the rung angle eases from the end cut's angle at the tip to
    the column's own angle `ease_mm` (or `point_mm` for a pointed end) in, by a smoothstep. Rungs are
    cast across the column's own rails, so the outline is unchanged; the end pair (the cut) and every
    pair beyond the eased run are kept. Returns new pairs, or None when the end is already near-square
    or the column is too short/odd to ease.

    hold_mm (end style "path"): the rungs keep the cut's angle for this far before the ease starts."""
    from shapely.geometry import LineString, Point

    if len(pairs) < 5:
        return None
    L = [tuple(map(float, p[0])) for p in pairs]
    R = [tuple(map(float, p[1])) for p in pairs]
    rL, rR = LineString(L), LineString(R)
    mids = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(L, R)]
    s = [0.0]
    for a, b in zip(mids, mids[1:]):
        s.append(s[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    total = s[-1]
    if total < 3 * step_mm:
        return None
    end_width = math.dist(L[0], R[0])
    want = point_mm if end_width < END_POINT_WIDTH_MM else ease_mm
    hold = min(hold_mm, total * END_HOLD_SPINE_FRAC)
    span = min(want + hold, total * END_EASE_SPINE_FRAC)
    if span < 2 * step_mm:
        return None
    k = next((i for i, v in enumerate(s) if v >= span), len(s) - 1)
    if k < 2:
        return None
    a0 = _rung_angle((L[0], R[0]))          # the end cut's angle
    a1 = _rung_angle((L[k], R[k]))          # the column's own angle, span mm in
    da = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
    if abs(da) < math.radians(min_tilt_deg):
        return None                          # already near-square: nothing to ease
    cl = LineString(mids)
    sk = s[k]
    new = [(L[0], R[0])]                      # keep the cut
    t = step_mm
    while t < sk - 1e-9:
        u = max(0.0, (t - hold) / (sk - hold)) if sk > hold else 1.0
        w = u * u * (3 - 2 * u)               # smoothstep: 0 at the tip (to hold), 1 at span
        a = a1 - da * (1 - w)                 # cut angle at the tip -> square angle at span
        d = (math.cos(a), math.sin(a))
        cp = cl.interpolate(t).coords[0]
        big = LineString([(cp[0] - 30 * d[0], cp[1] - 30 * d[1]),
                          (cp[0] + 30 * d[0], cp[1] + 30 * d[1])])
        hits = []
        for rail in (rL, rR):
            x = big.intersection(rail)
            pts = [g for g in getattr(x, "geoms", [x]) if g.geom_type == "Point" and not g.is_empty]
            if not pts:
                break
            hits.append(min(pts, key=lambda g: g.distance(Point(cp))).coords[0])
        if len(hits) == 2:
            new.append((hits[0], hits[1]))
        t += step_mm
    new += [(L[i], R[i]) for i in range(k, len(pairs))]
    if len(new) < 3:
        return None
    return [((float(a[0]), float(a[1])), (float(b[0]), float(b[1]))) for a, b in new]


TUCK_RECAST_MM = 3.0      # a tucked end's rungs are re-cast over at least this far before its cut...
TUCK_STEP_MM = 0.5        # ...every this far, all at one angle


def straight_tucked_end(pairs, host, outline, others=None, keep_mm: float = 0.4,
                        step_mm: float = TUCK_STEP_MM):
    """Re-pair the near end (index 0) of a column whose end tucks under another column (`host`, a
    polygon), so its stitches keep the band's own angle right to the end.

    Stitch direction follows the stroke's path: perpendicular to its centre line, turning only where
    the centre line turns. A slanted end cut does not rotate the stitches; they keep their angle and
    simply end on the slanted edge, getting shorter (a hand-digitized band ending on a slanted strand;
    EmbroideryStudio keeps such a band square too). So from just before the cut on, rungs are cast at
    one angle, perpendicular to the band's centre line there, every step_mm, across the band's end
    region, which is:
      the column's own area, plus the shape's outline inside a strip that carries the band's two
      sides straight on (so the band's outer edge runs all the way to the other piece: no notch where
      the planned end cut stopped short of it), up to the host's edge moved keep_mm in (the tuck),
      never into any other column (`others`).
    Each rung is that region's extent along the rung line, so the band's end follows the host's edge
    even where it bends, and ends with the last rung that still has width. Returns new pairs (end
    first), or None when the end is already square or the column is too short."""
    from shapely.geometry import LineString, Point, Polygon
    from shapely.ops import unary_union

    if len(pairs) < 2:
        return None
    P = [(tuple(map(float, a)), tuple(map(float, b))) for a, b in pairs][::-1]   # body first, end last
    width = math.dist(*P[-1]) or 1.0
    mids = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in P]
    cl = LineString(mids)
    if cl.length < 3 * step_mm:
        return None
    body_w = sorted(math.dist(a, b) for a, b in P)[len(P) // 2]
    # the band's direction just behind its end region (body -> end)
    back = min(cl.length * 0.6, max(2.0 * body_w, 2.0))
    q0, q1 = cl.interpolate(cl.length - back), cl.interpolate(cl.length - back / 2)
    tx, ty = q1.x - q0.x, q1.y - q0.y
    tn = math.hypot(tx, ty)
    if tn == 0:
        return None
    tx, ty = tx / tn, ty / tn
    nx, ny = -ty, tx                                   # rung direction: square to the band
    (la, ra) = P[-1]
    cut = (ra[0] - la[0], ra[1] - la[1])
    if abs(cut[0] * tx + cut[1] * ty) / (math.hypot(*cut) or 1.0) < math.sin(math.radians(END_EASE_MIN_TILT_DEG)):
        return None                                    # already square: nothing to do
    proj = lambda p: (p[0] - q0.x) * tx + (p[1] - q0.y) * ty
    inner = min(proj(la), proj(ra))                    # where the slanted cut begins
    s0 = inner - max(TUCK_RECAST_MM, 1.5 * body_w)
    if s0 < proj(mids[0]) + step_mm:
        return None
    # planned pairs wholly before the re-cast (a slanted one reaching past it would cross the first
    # re-cast rung)
    keep = [pr for pr in P if max(proj(pr[0]), proj(pr[1])) < s0 - 0.5 * step_mm]
    if len(keep) < 1:
        return None
    # the band's two sides where the re-cast starts, carried straight on
    side = lambda pt: (pt[0] - q0.x) * nx + (pt[1] - q0.y) * ny
    base = keep[-1]
    lo, hi = sorted((side(base[0]), side(base[1])))
    left_is_hi = side(base[0]) > side(base[1])
    far = proj(la) + proj(ra) + 4 * body_w + 10
    pt = lambda s_, o_: (q0.x + tx * s_ + nx * o_, q0.y + ty * s_ + ny * o_)
    strip = Polygon([pt(s0 - step_mm, lo - 0.05), pt(far, lo - 0.05), pt(far, hi + 0.05), pt(s0 - step_mm, hi + 0.05)])
    own = Polygon([p[0] for p in P] + [p[1] for p in P][::-1]).buffer(0)
    ink = strip.intersection(outline.buffer(0.02))
    if others is not None and not others.is_empty:
        ink = ink.difference(others)
    # up to the host's edge: the piece of the outline joined to the band (not a sliver of the shape
    # the host doesn't cover farther along), then on under the host by keep_mm
    # (opened by 0.25 mm: a sliver of outline the host leaves along its own edge is not band)
    fill = ink.difference(host).buffer(-0.25).buffer(0.25)
    reach_ = own.union(fill).buffer(0)
    pieces = [g for g in getattr(reach_, "geoms", [reach_]) if g.intersects(own.buffer(-0.01))]
    if not pieces:
        return None
    region = unary_union(pieces)
    if keep_mm > 0:
        # the tuck: only the host's edge band keep_mm deep, next to the band
        edge_band = host.difference(host.buffer(-keep_mm))
        region = region.union(region.buffer(keep_mm).intersection(edge_band).intersection(ink))
    region = region.union(own.difference(host.buffer(-keep_mm) if keep_mm > 0 else host)).buffer(0)
    new = []
    s = s0
    reach = abs(hi - lo) + 4 * body_w + 5
    while s < far:
        o_mid = (lo + hi) / 2
        line = LineString([pt(s, o_mid - reach), pt(s, o_mid + reach)])
        x = line.intersection(region)
        segs = [g for g in getattr(x, "geoms", [x]) if g.geom_type == "LineString" and g.length > 0]
        if not segs:
            break
        g = min(segs, key=lambda g: g.distance(Point(pt(s, o_mid))))
        a_, b_ = g.coords[0], g.coords[-1]
        if g.length < 0.2:
            break
        a_hi = side(a_) > side(b_)
        pair = (a_, b_) if a_hi == left_is_hi else (b_, a_)
        new.append(((float(pair[0][0]), float(pair[0][1])), (float(pair[1][0]), float(pair[1][1]))))
        s += step_mm
    if len(new) < 2:
        return None
    out = keep + new
    return out[::-1]                                   # end first again


def _head_turn_tilt(pairs, within_mm: float = 3.0) -> float:
    """Worst rung-to-rung angle step (deg) within `within_mm` of the head (index 0): how sharply the
    rungs turn as they approach that cut. The defect ease_end spreads out. Measured on the head alone
    so easing one end is judged by that end only (the caller orients the end being eased to index 0)."""
    if len(pairs) < 3:
        return 0.0
    mids = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in pairs]
    s = [0.0]
    for a, b in zip(mids, mids[1:]):
        s.append(s[-1] + math.hypot(b[0] - a[0], b[1] - a[1]))
    worst = 0.0
    for i in range(len(pairs) - 1):
        if s[i] > within_mm:
            break
        da = (_rung_angle(pairs[i + 1]) - _rung_angle(pairs[i]) + math.pi) % (2 * math.pi) - math.pi
        worst = max(worst, abs(math.degrees(da)))
    return worst


def ease_letter_ends(planned: PlannedLetter, ease_mm: float = END_EASE_MM,
                     keep_mm: float | None = None, end_style: str = "ease",
                     tucked: bool = True) -> PlannedLetter:
    """Ease the rung angle into every open column's free slanted or pointed ends (ease_end), one end
    at a time. An end that tucks under another column (joins._host) is not eased: its rungs stay at
    the band's own angle right to the end, and its end region runs to the other column's edge,
    keep_mm under it (straight_tucked_end, check["squared_tucked_ends"]). An
    end's new pairs are kept only if they leave no more crossings and no more fans than before and,
    for an ease, actually reduce how sharply the rungs turn into that end. Rails (the outline) are
    never moved. Lists the eased columns in check["eased_ends"].

    end_style: see END_STYLES; "engine" leaves free ends as planned (tucked ends are still squared).
    tucked=False leaves tucked ends as they are (text-to-satin, whose letters skip tidy_joins)."""
    if end_style not in END_STYLES:
        raise ValueError(f"end_style must be one of {END_STYLES}")
    hold = END_HOLD_MM if end_style == "path" else 0.0
    min_tilt = END_STYLE_MIN_TILT_DEG.get(end_style, END_EASE_MIN_TILT_DEG)
    from shapely.ops import unary_union

    from cli_anything_inkstitch.trace import column_checks as cc
    from cli_anything_inkstitch.trace.joins import KEEP_MM, _bare, _host, _outline, _poly

    keep_mm = KEEP_MM if keep_mm is None else keep_mm
    outline = _outline(planned.contours)
    done, squared, kept_ease = [], [], []
    # which ends tuck under which column, decided on the columns as they are now: a re-cast end
    # grows to its host's edge, and must not make a neighbour's free end look tucked into it
    hosts = {(k, end): _host(planned.columns, k, end, skip_acute_v=False)
             for k, c in enumerate(planned.columns) if not c.closed and len(c.left) >= 2
             for end in (0, -1)} if len(planned.columns) > 1 else {}
    tucked_now = set()
    if not tucked:
        tucked_now = {key for key, j in hosts.items() if j is not None}
        hosts = {}
    for k, c in enumerate(planned.columns):
        if c.closed:
            continue
        for end in (0, -1):
            pairs = list(zip(c.left, c.right))
            work = pairs if end == 0 else pairs[::-1]       # the end being eased is now index 0
            j = hosts.get((k, end))
            if j is not None:
                if outline is None:
                    continue
                others = unary_union([_poly(o) for n, o in enumerate(planned.columns) if n not in (k, j)]) \
                    if len(planned.columns) > 2 else None
                st = straight_tucked_end(work, _poly(planned.columns[j]), outline, others, keep_mm)
                ok = st is not None and _crossed(st) <= _crossed(work)
                if ok:
                    trial = list(planned.columns)
                    trial[k] = PlannedColumn(left=[p[0] for p in st], right=[p[1] for p in st], closed=c.closed)
                    ok = (_bare(outline, trial) <= _bare(outline, planned.columns) + 0.05
                          and _poly(trial[k]).difference(outline.buffer(0.1)).area < 0.05)
                if ok:
                    st = st if end == 0 else st[::-1]
                    c.left, c.right = [p[0] for p in st], [p[1] for p in st]
                    squared.append([k, end])
                    continue
                if st is not None:
                    # the straight re-cast would cross pairs, leave the ink or bare fabric: ease that
                    # end as before (ease_end), so its cut stays covered
                    kept_ease.append([k, end])
                # (st None: already square or too short; ease_end below leaves a square end alone)
            if (k, end) in tucked_now or end_style == "engine":
                continue                    # tucked and asked to leave those, or free ends as planned
            def _better(head):
                return head is not None and not (
                    _head_turn_tilt(head) >= _head_turn_tilt(work)
                    or _crossed(head) > _crossed(work)
                    or len(cc.fans(head)) > len(cc.fans(work)))
            eased_head = ease_end(work, ease_mm, hold_mm=hold, min_tilt_deg=min_tilt)
            if hold and not _better(eased_head):
                # holding the slant would fan or cross the stitches (a steep cut on a narrow
                # stroke): ease from the tip instead, as "ease" does
                eased_head = ease_end(work, ease_mm)
            if not _better(eased_head):
                continue
            eased = eased_head if end == 0 else eased_head[::-1]
            c.left, c.right = [p[0] for p in eased], [p[1] for p in eased]
            if k not in done:
                done.append(k)
    if done:
        planned.check["eased_ends"] = done
    if squared:
        planned.check["squared_tucked_ends"] = squared
    if kept_ease:
        planned.check["tucked_ends_eased"] = kept_ease
    return planned


def place_rungs(planned: PlannedLetter, rungs, step_mm: float = 1.0) -> PlannedLetter:
    """Override: hand-placed rungs. Each rung is a segment ((x1, y1), (x2, y2)) in mm, y up, across one
    column. The column's pairs are rebuilt with those rungs as anchors (its end pairs kept), and between
    anchors pairs follow both rails in proportion every ~step_mm. A rung that doesn't cross both rails
    of a column is ignored (listed in check["rungs_ignored"])."""
    from shapely.geometry import LineString, Point

    ignored, used = [], 0
    for c in planned.columns:
        if c.closed or len(c.left) < 2:
            continue
        rL, rR = LineString(c.left), LineString(c.right)
        sL0, sL1 = 0.0, rL.length
        sR0, sR1 = 0.0, rR.length
        anchors = []
        for seg in rungs:
            (x1, y1), (x2, y2) = seg
            dx, dy = x2 - x1, y2 - y1
            line = LineString([(x1 - 0.15 * dx, y1 - 0.15 * dy), (x2 + 0.15 * dx, y2 + 0.15 * dy)])
            hits = []
            for rail in (rL, rR):
                x = line.intersection(rail)
                pts = [g for g in getattr(x, "geoms", [x]) if g.geom_type == "Point" and not g.is_empty]
                if not pts:
                    break
                mid = Point((x1 + x2) / 2, (y1 + y2) / 2)
                hits.append(rail.project(min(pts, key=lambda p: p.distance(mid))))
            if len(hits) == 2 and sL0 < hits[0] < sL1 and sR0 < hits[1] < sR1:
                anchors.append(tuple(hits))
        if not anchors:
            continue
        anchors.sort()
        keep = [(sL0, sR0)]
        for a in anchors:                       # drop any rung that would cross the previous one
            if a[0] > keep[-1][0] and a[1] > keep[-1][1]:
                keep.append(a)
        keep.append((sL1, sR1))
        used += len(keep) - 2
        out = []
        for (a0, b0), (a1, b1) in zip(keep, keep[1:]):
            m = max(1, int(round(max(a1 - a0, b1 - b0) / step_mm)))
            for q in range(m):
                t = q / m
                out.append((rL.interpolate(a0 + (a1 - a0) * t).coords[0], rR.interpolate(b0 + (b1 - b0) * t).coords[0]))
        out.append((c.left[-1], c.right[-1]))
        out[0] = (c.left[0], c.right[0])
        c.left = [tuple(map(float, p[0])) for p in out]
        c.right = [tuple(map(float, p[1])) for p in out]
    planned.check["rungs_placed"] = used
    ignored = len(rungs) - used
    if ignored:
        planned.check["rungs_ignored"] = ignored
    return planned


def _split_at(i, arrs, sc, label, points):
    """Override: cut the shape's strokes at the given points (mm, y up) and re-plan. Each point cuts
    the stroke whose centreline passes nearest it; the two pieces butt there."""
    import numpy as np
    from cli_anything_inkstitch.planner import columns as col

    ac, _ = require_planner()
    lt = sc.letter
    box = lt.box
    W, H = (box[2] - box[0]) or 1.0, (box[3] - box[1]) or 1.0
    strokes = list(lt.strokes)
    for pt in points:
        uv = np.array([(pt[0] - box[0]) / W, (pt[1] - box[1]) / H])
        best = None
        for k, s in enumerate(strokes):
            P = np.asarray(s.path, float)
            if s.closed or len(P) < 2:
                continue
            dense = [P[0]]
            for a, b in zip(P, P[1:]):
                for t in np.linspace(0, 1, 12)[1:]:
                    dense.append(a + (b - a) * t)
            dense = np.array(dense)
            d = np.hypot((dense[:, 0] - uv[0]) * W, (dense[:, 1] - uv[1]) * H)
            j = int(np.argmin(d))
            if best is None or d[j] < best[0]:
                best = (d[j], k, dense, j)
        if best is None:
            continue
        _, k, dense, j = best
        if j < 2 or j > len(dense) - 3:
            continue
        s = strokes[k]
        a = col.Stroke(path=[tuple(map(float, p)) for p in dense[:j + 1]], smooth=s.smooth,
                       start_cut=s.start_cut, end_cut="perpendicular")
        b = col.Stroke(path=[tuple(map(float, p)) for p in dense[j:]], smooth=s.smooth,
                       start_cut="perpendicular", end_cut=s.end_cut)
        strokes[k:k + 1] = [a, b]
    try:
        sc2 = ac.plan_shape(i, arrs, strokes=strokes)
    except Exception:  # noqa: BLE001
        return None
    if sc2.letter is None:
        return None
    p = _from_letter(sc2.letter, bool(sc2.ok), sc2.check or {}, label)
    p.check["split_at"] = [list(map(float, q)) for q in points]
    return p


def _move_ring_seam(planned: PlannedLetter, at) -> PlannedLetter:
    """Override: start each ring (closed column) at the pair nearest `at` (mm, y up), keeping its
    overlap length past the seam (planner columns.RING_OVERLAP_MM, ~0.3 mm along the centre)."""
    import math as m

    for c in planned.columns:
        if not c.closed or len(c.left) < 4:
            continue
        mids = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(c.left, c.right)]
        # the ring proper ends at the first pair that repeats pairs[0]; later pairs are the overlap
        n = next((k for k in range(1, len(mids)) if m.dist(mids[k], mids[0]) < 1e-6), len(mids))
        ring_l, ring_r = c.left[:n], c.right[:n]
        k = min(range(n), key=lambda q: m.dist(mids[q], at))
        L = ring_l[k:] + ring_l[:k]
        R = ring_r[k:] + ring_r[:k]
        over = 0.3
        nxt_l, nxt_r = L[1 % n], R[1 % n]
        ml, mr = m.dist(L[0], nxt_l) or 1.0, m.dist(R[0], nxt_r) or 1.0
        mid_step = (ml + mr) / 2
        t = min(1.0, over / mid_step)
        ext_l = (L[0][0] + (nxt_l[0] - L[0][0]) * t, L[0][1] + (nxt_l[1] - L[0][1]) * t)
        ext_r = (R[0][0] + (nxt_r[0] - R[0][0]) * t, R[0][1] + (nxt_r[1] - R[0][1]) * t)
        c.left = L + [L[0], ext_l]
        c.right = R + [R[0], ext_r]
    planned.check["seam_at"] = list(map(float, at))
    return planned


# ---------------------------------------------------------------- SVG output

def make_transform(uu_per_mm: float, cx: float, cy: float, rotate_deg: float = 0.0):
    """mm (y up, centred on 0, 0) → document user units (y down) at (cx, cy).
    rotate_deg is counter-clockwise as seen (a slight upward tilt is +5)."""
    a = math.radians(rotate_deg)
    ca, sa = math.cos(a), math.sin(a)

    def tx(p):
        x, y = p
        xr, yr = x * ca - y * sa, x * sa + y * ca
        return (cx + xr * uu_per_mm, cy - yr * uu_per_mm)
    return tx


def _fmt(pts) -> str:
    return " L ".join(f"{x:.3f},{y:.3f}" for x, y in pts)


def satin_d(column: PlannedColumn, tx) -> str:
    """Two rails, one node per planned pair, no rung subpaths. The engine
    pairs the nodes in order (lib/elements/satin_column.py
    `_synthesize_rungs`, which needs equal node counts)."""
    left = [tx(p) for p in column.left]
    right = [tx(p) for p in column.right]
    assert len(left) == len(right) >= 2
    return f"M {_fmt(left)} M {_fmt(right)}"


def satin_d_curves(column: PlannedColumn, tx, tol: float, skew_tol: float | None = None,
                   max_gap: int = 60) -> str:
    """Like satin_d, but with a few explicit rungs and bezier-refit rails, so
    the column arrives in the editor with a handful of handles instead of one
    node per stitch pair (Bob 11/15: the keep-curves fix, 40b5136, skips
    rung-less satins, so every planner column stayed a node forest).

    Engine contract: lib/elements/satin_column.py ``rungs`` treats every
    subpath that is not a rail as a rung (rails by intersection,
    ``rail_indices``), and between two rungs the satin walks both rail
    sections in proportion. ``_synthesize_rungs`` (what satin_d's two-subpath
    layout gets) makes one rung per node pair, the pair's line scaled 1.1
    about its midpoint. We write a SUBSET of those same lines as explicit
    rungs, chosen greedily: a planner pair is dropped only when walking the
    rails in proportion between the kept rungs on either side puts it within
    ``skew_tol`` (document units, default tol / 2: measured, 0.1 mm let a
    25-degree twisted test column drift 8 degrees) of where the planner put
    it, so the stitch angle the planner chose survives everywhere.
    trace/satinize.py ``simplify_satin_d`` then refits the rails within
    ``tol`` while proving every rung still crosses both rails. Columns too
    short to need it fall back to satin_d unchanged."""
    import math as _m
    from cli_anything_inkstitch.trace.satinize import simplify_satin_d
    left = [tx(p) for p in column.left]
    right = [tx(p) for p in column.right]
    assert len(left) == len(right) >= 2
    n = len(left)
    if n < 5:
        return satin_d(column, tx)
    skew_tol = tol / 2 if skew_tol is None else skew_tol

    def arclen(pts):
        out = [0.0]
        for p, q in zip(pts, pts[1:]):
            out.append(out[-1] + _m.dist(p, q))
        return out
    s0, s1 = arclen(left), arclen(right)

    def fits(i, j):
        """Every pair strictly between i and j reproduced by proportional walking."""
        d0, d1 = s0[j] - s0[i], s1[j] - s1[i]
        if d0 <= 0 or d1 <= 0:
            return False
        for k in range(i + 1, j):
            t0 = (s0[k] - s0[i]) / d0
            t1 = (s1[k] - s1[i]) / d1
            if abs(t0 - t1) * max(d0, d1) > skew_tol:
                return False
        return True

    keep, i = [], 0
    while i < n - 1:
        j = i + 1
        while j + 1 <= n - 1 and j + 1 - i <= max_gap and fits(i, j + 1):
            j += 1
        if j < n - 1:
            keep.append(j)
        i = j

    def rung(k):
        (ax, ay), (bx, by) = left[k], right[k]
        cx, cy = (ax + bx) / 2, (ay + by) / 2
        return [(cx + (ax - cx) * 1.1, cy + (ay - cy) * 1.1),
                (cx + (bx - cx) * 1.1, cy + (by - cy) * 1.1)]

    if not keep:                       # the engine needs a rung; one mid-column pair is exact
        keep = [n // 2]
    d = " ".join([f"M {_fmt(left)}", f"M {_fmt(right)}"] + [f"M {_fmt(rung(k))}" for k in keep])
    new_d, _, _ = simplify_satin_d(d, tolerance=tol)
    return new_d


def fill_ds(contours, tx) -> list[str]:
    """The letter's outline as fill paths, one per separate piece (an i's
    dot is its own path). The engine's FillStitch.original_shape
    (lib/elements/fill_stitch.py) treats a path's biggest subpath as the
    outer edge and every other subpath as a hole. A dot written in the
    same path as its stem would be cut out as a hole, so each piece gets
    its own path."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    polys = [Polygon(c) for c in contours if len(c) >= 3]
    polys = [p if p.is_valid else p.buffer(0) for p in polys]
    polys.sort(key=lambda p: -p.area)
    shape = None
    for p in polys:                      # outer contours add, counters subtract
        if shape is None:
            shape = p
        elif shape.contains(p.representative_point()):
            shape = shape.difference(p)
        else:
            shape = unary_union([shape, p])
    out = []
    for piece in getattr(shape, "geoms", [shape]) if shape is not None else []:
        if piece.is_empty or piece.geom_type != "Polygon":
            continue
        rings = [list(piece.exterior.coords)[:-1]] + [list(r.coords)[:-1] for r in piece.interiors]
        out.append(" ".join(f"M {_fmt([tx(p) for p in r])} Z" for r in rings))
    return out


# ---------------------------------------------------------------- routing

EXPOSED_TRAVEL_MM = 0.5   # travel this long over bare fabric shows as a stray thread


def exposed_travel_mm(letter: PlannedLetter) -> float:
    """How much straight travel between this letter's columns, sewn in
    planned order, would lie on bare fabric (mm).

    The engine starts each satin at the end nearest where the last one
    stopped (satin param start_at_nearest_point, on by default) and sews
    it to the other end, so the walk is simulated: each column starts at
    its end nearer the current position and leaves the needle at its far
    end. The part of each straight travel outside the letter is what
    shows. An E's top arm to
    its middle arm crosses the counter (exposed); a 2's diagonal into its
    base stays inside the letter (not exposed). Callers route only the
    letters where this is above EXPOSED_TRAVEL_MM, because the engine's
    auto_satin cuts columns at every crossing, and on a 2 whose diagonal
    tucks into the base it split the base and added three trims (measured
    on Lato Black 16.4 mm, 2026-11-08).
    """
    return sum(mm for _, mm in exposed_hops(letter))


def column_ends(left, right):
    """A column's two ends: the midpoints of its first and last rail pair,
    (end_a, end_b). The engine's start_at_nearest_point enters the column at one
    of these and leaves at the other."""
    mid = lambda i: ((left[i][0] + right[i][0]) / 2.0, (left[i][1] + right[i][1]) / 2.0)
    return mid(0), mid(-1)


def glyph_polygon(contours):
    """The filled glyph as one shapely geometry: outer rings add, rings they
    contain cut out as counters. None when there is nothing fillable. Shared by
    exposed_hops and the artifact /route endpoint so both test travel against
    the same covered area."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    polys = [Polygon(c) for c in contours if len(c) >= 3]
    polys = [p if p.is_valid else p.buffer(0) for p in polys]
    polys.sort(key=lambda p: -p.area)
    glyph = None
    for p in polys:
        if glyph is None:
            glyph = p
        elif glyph.contains(p.representative_point()):
            glyph = glyph.difference(p)
        else:
            glyph = unary_union([glyph, p])
    return glyph


def centre_line(left, right, samples: int = 40):
    """A column's centre line from its two rails: the midpoints of its rail pairs when the rails
    pair node for node (the planner's columns, the engine's rung-less pairing), else both rails
    resampled at `samples` even steps. The engine walks a satin's offset_center_line
    (lib/elements/satin_column.py) for start_at_nearest_point's hidden entry run."""
    if len(left) == len(right):
        return [((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0) for a, b in zip(left, right)]
    from shapely.geometry import LineString

    ls, rs = LineString(left), LineString(right)
    out = []
    for i in range(samples + 1):
        a, b = ls.interpolate(i / samples, normalized=True), rs.interpolate(i / samples, normalized=True)
        out.append(((a.x + b.x) / 2.0, (a.y + b.y) / 2.0))
    return out


def _flags(v, n):
    if v is None or isinstance(v, bool):
        return [bool(v)] * n
    if isinstance(v, (set, frozenset)):
        return [k in v for k in range(n)]
    return [bool(x) for x in v]


def route_walk(ends, covered=None, *, as_drawn=None, centre_lines=None, exact=None, start=None):
    """Simulate the engine's sew-walk over a sequence of columns, given each column's two ends
    (column_ends) in SEWING ORDER.

    Returns one record per column, in order:
      {"order": k, "entry": (x, y), "exit": (x, y), "exposed": float,
       "is_jump_before": bool, "arrive": (x, y), "travel": float, "hidden_run": float}

    Default model (end_at_nearest_point on, the engine default): the first column is taken to sew
    end_a -> end_b (entry=end_a, exit=end_b); each later column starts at whichever of its ends is
    nearer where the previous column left the needle and leaves it at the far end -- exactly as
    exposed_hops measures travel, so the entry/exit decision lives in one place.

    as_drawn (one bool for all, or per column: a list of bools or a set of indexes): the column has
    end_at_nearest_point off, so it sews end_a -> end_b as drawn: the engine neither picks the end
    nor splits the top layer to finish near the next element (lib/elements/satin_column.py
    end_point / _split_top_layer). Its exit is end_b. With start_at_nearest_point on
    (start_point) the needle lands on the point of its centre line (centre_lines[k], when given)
    nearest the previous exit and runs back along it, under the column, to end_a: that hidden
    run's length is `hidden_run`. exact (same forms): start_at_nearest_point off, so the needle
    lands on end_a itself.

    `arrive` is where the travel into the column lands, `travel` its straight length. `exposed` is
    the part of that travel outside `covered` (a shapely geometry, same units as the ends): 0 for
    the first column (unless `start`, the needle's position before column 0, is given) and
    whenever `covered` is None. is_jump_before is True when that travel crosses bare fabric at
    all; callers that only care about visible jumps apply their own length threshold to
    `exposed`."""
    out = []
    if not ends:
        return out
    n = len(ends)
    drawn, ex = _flags(as_drawn, n), _flags(exact, n)
    if covered is not None or centre_lines is not None:
        from shapely.geometry import LineString, Point
    cur = start
    for k in range(n):
        a, b = ends[k]
        hidden = 0.0
        if drawn[k] or cur is None:
            entry, far = a, b
            arrive = a
            if drawn[k] and not ex[k] and cur is not None and centre_lines is not None \
                    and len(centre_lines[k]) >= 2:
                cl = LineString(centre_lines[k])
                t = cl.project(Point(cur))
                q = cl.interpolate(t)
                arrive, hidden = (q.x, q.y), t
        else:
            entry, far = (a, b) if math.dist(cur, a) <= math.dist(cur, b) else (b, a)
            arrive = entry
        travel = math.dist(cur, arrive) if cur is not None else 0.0
        exposed = 0.0
        if covered is not None and travel > 1e-6:
            exposed = LineString([cur, arrive]).difference(covered).length
        out.append({"order": k, "entry": entry, "exit": far, "exposed": exposed,
                    "is_jump_before": exposed > 0.0, "arrive": arrive, "travel": travel,
                    "hidden_run": hidden})
        cur = far
    return out


# The engine's collapse_len default (metadata collapse_len_mm, 3 mm: read in lib/elements/satin_column.py
# min_jump_stitch_len and stitch_groups_to_stitch_plan): travel longer than
# this becomes a jump the machine sews as a long loose stitch unless it is trimmed.
ONE_PASS_TRIM_MM = 3.0
# ...measured from the planned rails, which the needle overshoots: pull compensation widens a satin
# (0.2-0.3 mm a side) and the last stitch lands past the rail, so a 2.99 mm planned handoff sewed as
# a 3.2 mm jump. Handoffs within this margin of trim_mm are trimmed too.
ONE_PASS_TRIM_MARGIN_MM = 0.5


def _reverse_column(c: PlannedColumn) -> None:
    c.left, c.right = list(c.left)[::-1], list(c.right)[::-1]


def plan_one_pass(letter: PlannedLetter, arrival=None, trim_handoffs: bool = True,
                  outward_from=None,
                  trim_mm: float = ONE_PASS_TRIM_MM, exposed_mm: float = EXPOSED_TRAVEL_MM,
                  margin_mm: float = ONE_PASS_TRIM_MARGIN_MM) -> dict:
    """Orient a shape's columns so each sews in ONE pass, and say where to trim.

    The engine's satin default end_at_nearest_point splits a column's top layer into two passes
    that meet mid-column, so it can finish near the next element (lib/elements/satin_column.py
    end_point / _split_top_layer): a visible seam. With it off a column sews end_a -> end_b as
    drawn, so the planner picks the direction instead, in sewing order (columns are reversed in
    place; their rail pairing is kept):

      1. each column but the last finishes at the end nearest the next column;
      2. trim after a column whose farther end rail point is more than trim_mm less margin_mm from
         the next column's outline (the engine would jump it: within collapse_len of the outline it
         stitches through; the margin is for the needle overshooting the planned rail by the pull
         compensation) or lies on bare fabric for more than exposed_mm (route_walk, as drawn);
         the shape's last column always trims (shapes-to-satin trims between shapes);
      3. a column that trims afterwards instead starts at the end nearest where the needle
         arrives (a shorter hidden entry run, or a shorter jump), and a column the needle reaches
         after a trim starts exactly at its start (start_at_nearest_point off: `start_exact`).

    arrival: where the needle is before this shape (the previous shape's exit), or None.
    outward_from: a point (stretch fabric's sewing origin); a column that trims afterwards then
    starts at its end nearer that point instead of nearest the arrival, so it sews outward.
    trim_handoffs False: no trims inside the shape (only the orientation).

    Returns {"trim_after": [k...] (inside the shape, not the last column), "start_exact": [k...],
    "reversed": [k...], "exit": (x, y), "hidden_runs": [mm per column]}."""
    cols = letter.columns
    n = len(cols)
    if n == 0:
        return {"trim_after": [], "start_exact": [], "reversed": [], "exit": arrival, "hidden_runs": []}
    from shapely.geometry import LineString, Point, Polygon

    def band(c):
        p = Polygon(list(c.left) + list(c.right)[::-1])
        return p if p.is_valid else p.buffer(0)

    flipped: set[int] = set()

    def flip(k):
        _reverse_column(cols[k])
        flipped.symmetric_difference_update({k})

    for k in range(n - 1):                       # 1. finish nearest the next column
        if cols[k].closed:
            continue
        a, b = column_ends(cols[k].left, cols[k].right)
        nxt = band(cols[k + 1])
        if nxt.distance(Point(a)) < nxt.distance(Point(b)):
            flip(k)
    covered = glyph_polygon(letter.contours)
    covered = covered.buffer(0.05) if covered is not None else None
    trims = {n - 1}
    if trim_handoffs:                            # 2. trims where the handoff is a jump or bare
        recs = route_walk([column_ends(c.left, c.right) for c in cols], covered, as_drawn=True,
                          centre_lines=[centre_line(c.left, c.right) for c in cols])
        bands = [band(c) for c in cols]

        def jump_mm(k):
            # The engine jumps into column k only when its outline is at least collapse_len from the
            # needle; nearer, it starts from the outline and stitches through
            # (lib/elements/satin_column.py start_point). The needle is wherever the top layer's
            # last stitch landed: on a RAIL at the column's end, up to half its width from the
            # centre-line end the walk uses, so measure from the farther end rail point.
            prev = cols[k - 1]
            return max(bands[k].distance(Point(prev.left[-1])), bands[k].distance(Point(prev.right[-1])))

        trims |= {k - 1 for k in range(1, n)
                  if jump_mm(k) > trim_mm - margin_mm or recs[k]["exposed"] > exposed_mm}
    cur = arrival                                # 3. a trimmed column starts nearest its arrival
    for k in range(n):                           #    (or, outward, nearest the origin)
        a, b = column_ends(cols[k].left, cols[k].right)
        ref = outward_from if outward_from is not None else cur
        if k in trims and ref is not None and not cols[k].closed and math.dist(ref, b) < math.dist(ref, a):
            flip(k)
            a, b = b, a
        cur = b
    exact = {0} | {k + 1 for k in trims if k + 1 < n}
    recs = route_walk([column_ends(c.left, c.right) for c in cols], None, as_drawn=True,
                      centre_lines=[centre_line(c.left, c.right) for c in cols], exact=exact,
                      start=arrival)
    return {"trim_after": sorted(trims - {n - 1}), "start_exact": sorted(exact),
            "reversed": sorted(flipped), "exit": recs[-1]["exit"],
            "hidden_runs": [r["hidden_run"] for r in recs]}


ROUTE_EXACT_MAX = 7       # route_order tries every column order up to this many columns
OUTWARD_TOL_MM = 3.0      # route_order's guard: sewing a column this much farther from the origin before a
                          # nearer one doesn't count against the outward order (small shapes reorder freely)


def route_order(letter: PlannedLetter, outward_from=None, tol_mm: float = OUTWARD_TOL_MM) -> list[int]:
    """A sewing order for a shape's columns that lays less travel on bare fabric than the planned
    (drawing) order, or the planned order unchanged when nothing strictly beats it.

    The planner cuts a shape into strokes at its junctions in drawing order, which can sew one part,
    jump across bare fabric, and fill the rest from the other way (a bracket sewing its top arm, then
    jumping its open mouth); --travel trim drops a trim on each such jump. Only whole columns are
    reordered: no column's geometry, rails or ring changes. An order is costed with route_walk, the
    same walk exposed_hops and the trims use (start_at_nearest_point entry).

    Guard (Bob 11/16: "prioritize our preferred stitch-out order when it matters"): with
    `outward_from` (the fabric's sew origin for centre_out / bottom_out), an order may not sew farther
    columns before nearer ones (by more than tol_mm) any more than the planned order already does,
    so cutting trims never undoes the outward push. Without it (thread order) any order may win.
    A tucked joint end always keeps sewing before the column it runs under (tuck_precedence)."""
    import itertools

    import numpy as np

    n = len(letter.columns)
    identity = list(range(n))
    if n < 2 or any(c.closed for c in letter.columns):
        return identity
    glyph = glyph_polygon(letter.contours)
    if glyph is None:
        return identity
    glyph = glyph.buffer(0.05)
    ends = [column_ends(c.left, c.right) for c in letter.columns]

    def cost(order):
        big = [r["exposed"] for r in route_walk([ends[i] for i in order], glyph)[1:]
               if r["exposed"] > EXPOSED_TRAVEL_MM]
        return (len(big), round(sum(big), 3))

    inward = None
    if outward_from is not None:
        ox, oy = outward_from
        cen = [np.mean([((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(c.left, c.right)], axis=0)
               for c in letter.columns]
        dist = [math.hypot(float(x) - ox, float(y) - oy) for x, y in cen]

        def inward(order):     # how much farther-before-nearer sewing the order does, past tol_mm
            return sum(max(0.0, dist[order[i]] - dist[order[j]] - tol_mm)
                       for i in range(n) for j in range(i + 1, n))
        limit = inward(identity) + 1e-9
    from cli_anything_inkstitch.trace.joins import tuck_precedence
    tucks = tuck_precedence(letter.columns)      # a tucked end sews before the column it runs under (#60)
    base = cost(identity)
    if base == (0, 0.0):
        return identity
    best_order, best_cost = identity, base
    candidates = (itertools.permutations(identity) if n <= ROUTE_EXACT_MAX
                  else _route_heuristic(ends, glyph))
    for order in candidates:
        order = list(order)
        if inward is not None and inward(order) > limit:
            continue
        if tucks:
            pos = {c: i for i, c in enumerate(order)}
            if any(pos[k] > pos[j] for k, j in tucks):
                continue
        c = cost(order)
        if c < best_cost:
            best_cost, best_order = c, order
    return best_order if best_cost < base else identity


def _route_heuristic(ends, glyph):
    """Nearest-neighbour orders, one per first column, for shapes with too many columns to permute;
    route_order keeps one only when it strictly beats the planned order, so a weak seed never
    regresses."""
    from shapely.geometry import LineString
    n = len(ends)

    def hop(a_far, b):
        e0, e1 = ends[b]
        start, far = (e0, e1) if math.dist(a_far, e0) <= math.dist(a_far, e1) else (e1, e0)
        mm = LineString([a_far, start]).difference(glyph).length if math.dist(a_far, start) > 1e-6 else 0.0
        return mm, far

    seeds = []
    for first in range(n):
        order, used, cur = [first], {first}, ends[first][1]
        while len(order) < n:
            nxt = min((j for j in range(n) if j not in used), key=lambda j: hop(cur, j)[0])
            _, cur = hop(cur, nxt)
            order.append(nxt)
            used.add(nxt)
        seeds.append(order)
    return seeds


def exposed_hops(letter: PlannedLetter) -> list[tuple[int, float]]:
    """(k, mm) for each travel from column k to column k+1, sewn in planned order, that would lie
    on bare fabric for more than a hair (exposed_travel_mm sums these)."""
    if len(letter.columns) < 2:
        return []
    glyph = glyph_polygon(letter.contours)
    if glyph is None:
        return []
    glyph = glyph.buffer(0.05)
    ends = [column_ends(c.left, c.right) for c in letter.columns]
    return [(r["order"] - 1, r["exposed"])
            for r in route_walk(ends, glyph)[1:] if r["exposed"] > 0.0]
