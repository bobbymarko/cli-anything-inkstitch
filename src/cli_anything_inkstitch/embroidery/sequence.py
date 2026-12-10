"""Cap sequencing (P3-3): bottom-up, centre-out, colours kept as they are.

A cap front is curved and only held at the bill, so digitizers sew from the
bill upward and from the centre seam outward: the fabric is pushed toward
the free edges instead of into a bubble, and outlines sewn later still meet
their fills.

Engine contract (readers cited):
* stitch order is document order: lib/elements/utils/nodes.py iterate_nodes
  walks the tree children-first in document order, so reordering siblings
  reorders stitching. Nothing else is written.
* thread colour per element: lib/elements/utils/nodes.py node_to_elements
  makes a FillStitch from fill paint, then a Stroke/SatinColumn from stroke
  paint, reversed when stroke_first is set.

Colour grouping: the document is cut into runs of consecutive siblings that
sew in one single colour, and only units inside a run move. No colour
changes are added and no element passes another of a different colour, so a
designer's layering (fill under outline) is kept. A group moves as a whole.

Routes stay whole: a group the engine's Auto-Route wrote (it holds
`inkstitch:path_type` *-underpath travel, lib/stitches/auto_satin.py and
auto_run.py set it) and a `tools text-to-satin` letter group (id textN_lM,
its columns planned as one route) are moved as a unit, never reordered
inside: centre-out inside one letter only adds travel, and reordering a
route strands its travel runs.

Trims follow the new neighbours: a unit's trim lives on its last stitched
leaf as `inkstitch:trim_after` (lib/elements/element.py trim_after,
get_boolean_param('trim_after', False)). After a reorder the run's new last
unit takes the trim the old last unit had (the run's boundary), and every
other unit gets a trim: the jump between two units now goes somewhere else,
so an earlier keep/strip decision no longer holds, and trimming is the safe
default (`tools optimize-trims` then strips the ones that are not needed).
Measured on small_lettering: "Brooklyn NY" ended untrimmed and relied on
its 40 mm jump to "EST 2026", which DST stores as 4 jumps and a machine reads
as a trim. Reordered, the jump was 14 mm, 2 jumps, and laid 16.6 mm of
untrimmed thread across the cap.

Ordering inside a run: units are put into rows by vertical overlap; rows go
bottom first (SVG y grows downward, the bill is at the bottom); inside a row
the unit nearest the design's centre line goes first, then the units to its
left outward, then the units to its right outward.
"""

from __future__ import annotations

import re

from lxml import etree

from cli_anything_inkstitch.svg.elements import _style_dict, has_fill, has_stroke

SVG_NS = "http://www.w3.org/2000/svg"
INK_NS = "http://inkstitch.org/namespace"
# lib/svg/tags.py EMBROIDERABLE_TAGS (+ <use> clones, lib/elements/clone.py)
EMBROIDERABLE = {"path", "circle", "rect", "ellipse", "line", "polyline", "polygon", "use"}
ROW_OVERLAP = 0.5   # share of the smaller height two units must overlap to share a row


def _local(e) -> str | None:
    return etree.QName(e.tag).localname if isinstance(e.tag, str) else None


def _paint(elem, prop: str) -> str:
    return ((_style_dict(elem).get(prop) or elem.get(prop) or "").strip().lower())


def paints(elem) -> list[str]:
    """Thread colours one node sews, in order (node_to_elements)."""
    out = []
    if has_fill(elem):
        out.append(_paint(elem, "fill"))
    if has_stroke(elem):
        out.append(_paint(elem, "stroke"))
    if (elem.get(f"{{{INK_NS}}}stroke_first") or "").lower() == "true":
        out.reverse()
    return out


def _is_plumbing(e) -> bool:
    from cli_anything_inkstitch.artifact.design_model import (
        _is_command_plumbing,
        _is_command_use,
    )
    return _is_command_plumbing(e) or _is_command_use(e)


def _leaves(e):
    name = _local(e)
    if name is None or name in ("defs", "metadata") or _is_plumbing(e):
        return
    if name == "g":
        for c in e:
            yield from _leaves(c)
    elif name in EMBROIDERABLE:
        yield e


_LETTER_ID = re.compile(r"^text\d+_l\d+$")


def is_route(g) -> bool:
    """A group whose children's order is a planned route (see module doc)."""
    if _LETTER_ID.match(g.get("id") or ""):
        return True
    return any((e.get(f"{{{INK_NS}}}path_type") or "").endswith("-underpath")
               for e in g if isinstance(e.tag, str))


def unit_colors(e) -> list[str]:
    """Colours a sibling sews, consecutive repeats collapsed."""
    seq = []
    for leaf in _leaves(e):
        for c in paints(leaf):
            if not seq or seq[-1] != c:
                seq.append(c)
    return seq


def _bbox(e):
    from cli_anything_inkstitch.svg.geometry import element_bbox_in_root
    boxes = [element_bbox_in_root(leaf)[0] for leaf in _leaves(e)]
    boxes = [b for b in boxes if b is not None]
    if not boxes:
        return None
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def cap_order(items: list[tuple[object, tuple]], center_x: float) -> list[object]:
    """items: [(unit, (x0, y0, x1, y1))] -> units bottom-up, centre-out."""
    rows: list[dict] = []
    for unit, bb in sorted(items, key=lambda it: -it[1][3]):
        for row in rows:
            lo, hi = max(row["y0"], bb[1]), min(row["y1"], bb[3])
            smaller = min(row["y1"] - row["y0"], bb[3] - bb[1]) or 1e-9
            if hi - lo >= ROW_OVERLAP * smaller:
                row["items"].append((unit, bb))
                row["y0"], row["y1"] = min(row["y0"], bb[1]), max(row["y1"], bb[3])
                break
        else:
            rows.append({"y0": bb[1], "y1": bb[3], "items": [(unit, bb)]})
    rows.sort(key=lambda r: -r["y1"])
    out = []
    for row in rows:
        cx = [((bb[0] + bb[2]) / 2, unit) for unit, bb in row["items"]]
        first = min(cx, key=lambda t: abs(t[0] - center_x))
        rest = [t for t in cx if t is not first]
        left = sorted((t for t in rest if t[0] < first[0]), key=lambda t: -t[0])
        right = sorted((t for t in rest if t[0] >= first[0]), key=lambda t: t[0])
        out += [first[1]] + [t[1] for t in left] + [t[1] for t in right]
    return out


def plan(root, center_x: float | None = None) -> list[dict]:
    """One record per run that changes: {parent, color, before, after} (ids)."""
    if center_x is None:
        boxes = [b for b in (_bbox(c) for c in root) if b]
        if not boxes:
            return []
        center_x = (min(b[0] for b in boxes) + max(b[2] for b in boxes)) / 2
    changes = []

    def visit(parent):
        run, run_color = [], None

        def flush():
            if len(run) > 1:
                boxed = [(u, _bbox(u)) for u in run]
                if all(bb is not None for _, bb in boxed):
                    new = cap_order(boxed, center_x)
                    if new != run:
                        changes.append({"parent": parent, "color": run_color,
                                        "units": list(run), "order": new,
                                        "trims": [_trimmed(u) for u in run]})

        for child in list(parent):
            name = _local(child)
            colors = unit_colors(child) if name and not _is_plumbing(child) else []
            if len(colors) == 1:
                if colors[0] != run_color:
                    flush()
                    run, run_color = [], colors[0]
                run.append(child)
            else:
                flush()
                run, run_color = [], None
            if name == "g" and colors and not is_route(child):
                visit(child)      # letters inside a lettering group, too
        flush()

    visit(root)
    return changes


TRIM = f"{{{INK_NS}}}trim_after"


def _last_leaf(u):
    leaves = list(_leaves(u))
    return leaves[-1] if leaves else None


def _trimmed(u) -> bool:
    leaf = _last_leaf(u)
    return leaf is not None and (leaf.get(TRIM) or "").lower() == "true"


def _set_trim(u, on: bool) -> bool:
    """Returns True when the attribute changed."""
    leaf = _last_leaf(u)
    if leaf is None or _trimmed(u) == on:
        return False
    if on:
        leaf.set(TRIM, "True")
    else:
        leaf.attrib.pop(TRIM, None)
    return True


def apply(changes) -> int:
    """Reorder each run in place, then re-place its trims (see module doc).
    Returns the number of units that moved; each change gains `trims_changed`."""
    moved = 0
    for ch in changes:
        parent, units, order = ch["parent"], ch["units"], ch["order"]
        slots = [parent.index(u) for u in units]
        # lift the run out, then put it back into the same slots in the new order
        for u in units:
            parent.remove(u)
        for slot, u in sorted(zip(slots, order, strict=True), key=lambda t: t[0]):
            parent.insert(slot, u)
        moved += sum(1 for a, b in zip(units, order, strict=True) if a is not b)
    # trims after every reorder, inner runs first (plan() lists them first),
    # so an outer run sees each unit's final last leaf
    for ch in changes:
        boundary, inner = ch["trims"][-1], True
        changed = 0
        for i, u in enumerate(ch["order"]):
            changed += _set_trim(u, boundary if i == len(ch["order"]) - 1 else inner)
        ch["trims_changed"] = changed
    return moved


def describe(changes) -> list[dict]:
    return [{"color": ch["color"],
             "before": [u.get("id") for u in ch["units"]],
             "after": [u.get("id") for u in ch["order"]],
             **({"trims_changed": ch["trims_changed"]} if "trims_changed" in ch else {})}
            for ch in changes]
