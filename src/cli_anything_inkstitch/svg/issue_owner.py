"""Which element an Ink/Stitch troubleshoot issue belongs to (P1-23).

The engine's troubleshoot layer carries, per issue, only a position and the
element's ``inkscape:label`` (lib/extensions/troubleshoot.py insert_pointer:
the pointer path starts at ``problem.position``; the label text is
``element.node.label``). Unlabelled designs — everything our tools generate —
leave the label empty, so a warning could not be traced back to an element.

Every position is a point the engine computed from the element's own
geometry (lib/elements/*.py validation_warnings / validation_errors: a rail
coordinate, ``representative_point()``, an interpolated point on a center
line or rung, a crossing of the border). So:

1. Geometry: map the point to the elements whose outline (or filled area)
   lies within ``tol_mm`` of it. Positions are in the engine's px space —
   user units through the ancestor transforms and the document's viewBox
   transform (lib/svg/units.py get_viewbox_transform) — so element geometry
   is taken into the same space before measuring.
2. Engine: where several elements qualify (text on a fill: the fill's area
   contains the letter's points), re-run troubleshoot on each candidate alone
   (the extension validates only the selection, lib/extensions/base.py
   get_nodes) and keep the candidates that report the same issue at the same
   point. That is the engine's own answer, not ours.

Proven against per-element troubleshoot runs on every reference design
(tests/test_issue_owner.py, docs/evidence/P1-23/).
"""

from __future__ import annotations

import re
from typing import Callable, Iterable

from lxml import etree

from cli_anything_inkstitch.svg.geometry import (
    IDENTITY, PIXELS_PER_MM, ctm_for, matrix_multiply, transform_d)
from cli_anything_inkstitch.svg.units import parse_doc_length_px

TOL_MM = 0.1
_SHAPES = {"path", "rect", "circle", "ellipse", "line", "polygon", "polyline"}
_SKIP_ANCESTORS = {"defs", "clipPath", "mask", "symbol", "marker", "pattern", "metadata"}
_NUM = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")


def viewbox_matrix(root) -> tuple:
    """lib/svg/units.py get_viewbox_transform: translate(-vb_x, -vb_y) then
    scale(doc_size / vb_size), uniform unless preserveAspectRatio='none'."""
    vb = [float(v) for v in _NUM.findall(root.get("viewBox") or "")]
    if len(vb) != 4 or vb[2] <= 0 or vb[3] <= 0:
        return IDENTITY
    w = parse_doc_length_px(root.get("width"))
    h = parse_doc_length_px(root.get("height"))
    sx = w / vb[2] if w else 1.0
    sy = h / vb[3] if h else 1.0
    par = root.get("preserveAspectRatio", "xMidYMid meet")
    if par != "none":
        sx = sy = max(sx, sy) if "slice" in par else min(sx, sy)
    # translate first, then scale: p' = S(p + t)
    return matrix_multiply((sx, 0.0, 0.0, sy, 0.0, 0.0), (1.0, 0.0, 0.0, 1.0, -vb[0], -vb[1]))


def _shape_d(el) -> str | None:
    tag = etree.QName(el.tag).localname
    f = lambda a: float(el.get(a) or 0)  # noqa: E731
    if tag == "path":
        return el.get("d")
    if tag == "rect":
        x, y, w, h = f("x"), f("y"), f("width"), f("height")
        return f"M{x},{y} H{x + w} V{y + h} H{x} Z" if w > 0 and h > 0 else None
    if tag in ("circle", "ellipse"):
        cx, cy = f("cx"), f("cy")
        rx = f("r") if tag == "circle" else f("rx")
        ry = f("r") if tag == "circle" else f("ry")
        if rx <= 0 or ry <= 0:
            return None
        return (f"M{cx + rx},{cy} A{rx},{ry} 0 1 1 {cx - rx},{cy} "
                f"A{rx},{ry} 0 1 1 {cx + rx},{cy} Z")
    if tag == "line":
        return f"M{f('x1')},{f('y1')} L{f('x2')},{f('y2')}"
    if tag in ("polygon", "polyline"):
        nums = _NUM.findall(el.get("points") or "")
        if len(nums) < 4:
            return None
        pts = " L".join(f"{nums[i]},{nums[i + 1]}" for i in range(0, len(nums) - 1, 2))
        return f"M{pts}" + (" Z" if tag == "polygon" else "")
    return None


def _geometry(el, vbm, outline_only: bool = False):
    """Shapely geometry of `el` in the engine's px space: every subpath as a
    line, plus the area of the closed ones (fill warnings sit inside it)
    unless `outline_only`."""
    import shapely.geometry as sg
    from shapely.ops import unary_union

    from cli_anything_inkstitch.artifact.gate import flatten_path

    d = _shape_d(el)
    if not d:
        return None
    absolute = transform_d(d, matrix_multiply(vbm, ctm_for(el)))
    parts = []
    for sub in re.split(r"(?=M)", absolute):
        if not sub.strip():
            continue
        pts = flatten_path(sub, per_curve=24)
        if len(pts) >= 2:
            parts.append(sg.LineString(pts))
        if not outline_only and len(pts) >= 3 and (re.search(r"Z\s*$", sub) or pts[0] == pts[-1]):
            poly = sg.Polygon(pts)
            if poly.is_valid and poly.area > 0:
                parts.append(poly)
    return unary_union(parts) if parts else None


def candidate_elements(root, ids: Iterable[str] | None = None):
    """Shape elements the engine could have validated, with an id.

    With `ids` (the export's selection), only those elements and their
    descendants — the same nodes troubleshoot walked."""
    wanted = set(ids or [])
    for el in root.iter():
        if not isinstance(el.tag, str) or etree.QName(el.tag).localname not in _SHAPES:
            continue
        if not el.get("id"):
            continue
        anc = [a for a in el.iterancestors() if isinstance(a.tag, str)]
        if any(etree.QName(a.tag).localname in _SKIP_ANCESTORS for a in anc):
            continue
        if any((a.get("id") or "").startswith("__validation") for a in anc):
            continue
        if wanted and el.get("id") not in wanted and not any(a.get("id") in wanted for a in anc):
            continue
        yield el


def near(root, x_px: float, y_px: float, tol_mm: float = TOL_MM,
         ids: Iterable[str] | None = None, outline_only: bool = False) -> list[str]:
    """Ids of elements whose geometry lies within tol_mm of the point, nearest first."""
    import shapely.geometry as sg
    vbm = viewbox_matrix(root)
    p = sg.Point(x_px, y_px)
    tol = tol_mm * PIXELS_PER_MM
    hits = []
    for el in candidate_elements(root, ids):
        g = _geometry(el, vbm, outline_only)
        if g is None:
            continue
        dist = g.distance(p)
        if dist <= tol:
            hits.append((dist, el.get("id")))
    return [i for _, i in sorted(hits)]


def _paint(el, prop: str) -> str | None:
    """The element's own or nearest ancestor's `prop` (style outranks the
    presentation attribute, as in inkex); None when nobody sets it."""
    from cli_anything_inkstitch.svg.elements import _style_dict
    for node in [el, *el.iterancestors()]:
        if not isinstance(node.tag, str):
            continue
        v = _style_dict(node).get(prop) or node.get(prop)
        if v not in (None, ""):
            return v.strip()
    return None


def engine_classes(el) -> set[str] | None:
    """Engine element classes the node becomes, over-approximated.

    Mirrors lib/elements/utils/nodes.py node_to_elements: a FillStitch when
    it has a fill colour (SVG's default fill is black, so an unset fill
    counts), a SatinColumn or Stroke when it has a stroke colour. Both
    satin classes are kept for satin_column="True", since a single narrow
    path falls back to Stroke. None = cannot tell (keep every candidate).
    Over-approximating only means fewer candidates are dropped.
    """
    from cli_anything_inkstitch.svg.attrs import get_inkstitch
    if not isinstance(el.tag, str):
        return None
    out = {"EmptyDObject", "MarkerObject"}
    fill = _paint(el, "fill")
    opacity = _paint(el, "fill-opacity")
    if fill != "none" and opacity not in ("0", "0.0"):
        out.add("FillStitch")
    stroke = _paint(el, "stroke")
    if stroke not in (None, "none"):
        sat = (get_inkstitch(el, "satin_column") or "").strip().lower()
        out |= {"SatinColumn", "Stroke"} if sat in ("true", "1", "yes") else {"Stroke"}
    return out


def can_raise(el, message: str, owners: dict[str, list[str]]) -> bool:
    """False only when the mined table says no class this node becomes can
    raise `message` (schema/engine_warnings.json, P1-34)."""
    classes = owners.get(message)
    mine = engine_classes(el)
    if not classes or mine is None:
        return True
    return bool(mine & set(classes))


def attribute(root, issues: list[dict], *,
              confirm: Callable[[str], list[dict]] | None = None,
              tol_mm: float = TOL_MM, ids: Iterable[str] | None = None,
              owners: dict[str, list[str]] | None = None, narrow: bool = True) -> None:
    """Add ``id`` to each issue in place (and ``id_candidates`` when unresolved).

    `issues` are parse_validation_layer issues (with px ``x``/``y``).
    `confirm(element_id)` runs troubleshoot on that element alone and returns
    its issues; it settles ties. Results are memoised per element.
    """
    cache: dict[str, list[dict]] = {}

    def reported_by(eid, issue):
        if eid not in cache:
            cache[eid] = confirm(eid) or []
        tol = tol_mm * PIXELS_PER_MM
        return any(o["name"] == issue["name"]
                   and abs(o["x"] - issue["x"]) <= tol and abs(o["y"] - issue["y"]) <= tol
                   for o in cache[eid])

    if owners is None:
        from cli_anything_inkstitch.schema.bootstrap import load_warning_owners
        owners = load_warning_owners()
    by_id = {el.get("id"): el for el in candidate_elements(root, ids)}

    for issue in issues:
        cands = near(root, issue["x"], issue["y"], tol_mm, ids)
        if narrow and len(cands) > 1:
            # (a) drop elements whose engine class can never raise this message
            able = [c for c in cands if c not in by_id or can_raise(by_id[c], issue["name"], owners)]
            cands = able or cands
        if narrow and len(cands) > 1:
            # (b) an element whose outline carries the point beats one whose
            # area merely contains it: satin and stroke warnings sit on a
            # rail, rung or centre line; only fill warnings sit inside an area
            on_line = near(root, issue["x"], issue["y"], tol_mm, ids, outline_only=True)
            outlined = [c for c in cands if c in on_line]
            cands = outlined or cands
        if len(cands) > 1 and confirm is not None:
            cands = [c for c in cands if reported_by(c, issue)] or cands
        if len(cands) == 1:
            issue["id"] = cands[0]
        else:
            issue["id"] = None
            if cands:
                issue["id_candidates"] = cands

