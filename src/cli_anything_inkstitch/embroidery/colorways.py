"""Colorways (P6-5): several thread schemes for one design.

A colorway is an ordered list of threads, one per *slot*. A design's slots
are its distinct stitched colors in the order the engine first sews them, so
"slot 1" is the first color the machine runs, whatever its hex is. That is
how a colorway written once in a brand profile ("Navy on white": navy,
white, orange) applies to every design of that brand with the same number of
colors.

Sewing order, as the engine builds it:
* nodes in document order (lib/elements/utils/nodes.py iterate_nodes: a
  postorder walk, and only leaves stitch, so leaf order is document order);
* per node, FillStitch before Stroke/SatinColumn, reversed when
  inkstitch:stroke_first is set (node_to_elements: ``elements.reverse()``
  under ``get_boolean_param("stroke_first")``);
* a ``<use>`` clone sews its source's elements at the clone's position, in
  the source's colors: lib/elements/clone.py resolve_clone merges
  ``self.node.style + cloned_node.style``, so the source's style wins;
* skipped as the engine skips them: display:none, marker objects, command
  connectors, images and text (embroidery/thread_match.py palette_targets).

Recoloring writes the colorway thread's exact hex, so the exported stitch
plan holds exactly those colors; with ``thread-palette`` naming a palette of
exactly those threads, lib/threads/catalog.py apply_palette names every
block by ``palette.nearest_color`` at distance 0 (embroidery/brand.py
colorway_palette). A slot whose thread repeats another slot's merges with it
wherever the two blocks are adjacent: one colour change fewer.
"""

from __future__ import annotations

from cli_anything_inkstitch.embroidery.thread_match import _set_style, _style


def _source_of(tree, use):
    href = use.get("{http://www.w3.org/1999/xlink}href") or use.get("href") or ""
    if not href.startswith("#"):
        return None
    from cli_anything_inkstitch.svg.document import find_by_id
    return find_by_id(tree, href[1:])


def _node_props(elem) -> list[str]:
    """Stitched color properties of one node, in the engine's order."""
    from cli_anything_inkstitch.svg.attrs import get_inkstitch, parse_bool
    from cli_anything_inkstitch.svg.elements import has_fill, has_stroke
    props = []
    if has_fill(elem):
        props.append("fill")
    if has_stroke(elem):
        props.append("stroke")
    sf = get_inkstitch(elem, "stroke_first")
    if sf is not None and parse_bool(sf):
        props.reverse()
    return props


def sewing_targets(tree, _seen=None):
    """[(elem, prop)] in sewing order. A clone contributes its source's
    targets at its own position (the source element is what gets recolored,
    so the clone follows it)."""
    from cli_anything_inkstitch.embroidery.thread_match import palette_targets
    from cli_anything_inkstitch.svg.document import all_addressable_elements
    from cli_anything_inkstitch.trace.shape_prep import hidden
    # keyed by the element itself: lxml makes a new proxy (and a new id())
    # for an element nobody holds a reference to, so id() keys mis-match
    targets = palette_targets(tree)
    stitched = {e for e, _p in targets}
    out = []
    for elem in all_addressable_elements(tree):
        tag = elem.tag.rsplit("}", 1)[-1]
        if tag == "use":
            if hidden(elem):
                continue
            src = _source_of(tree, elem)
            if src is None:
                continue
            nodes = [src] if src.tag.rsplit("}", 1)[-1] != "g" else [
                n for n in src.iter() if isinstance(n.tag, str) and n in stitched]
            for n in nodes:
                if n in stitched:
                    out.extend((n, p) for p in _node_props(n))
            continue
        if elem in stitched:
            out.extend((elem, p) for p in _node_props(elem))
    return out


def design_slots(tree) -> list[dict]:
    """Distinct stitched colors in first-sewn order:
    [{"slot": 1, "color": "#rrggbb", "ids": [...]}]. Gradients and other
    non-hex paints are not slots (the engine has no single thread for them)."""
    from cli_anything_inkstitch.trace.shape_prep import normalize_color
    slots: dict[str, dict] = {}
    for elem, prop in sewing_targets(tree):
        c = normalize_color(_style(elem, prop))
        if c is None:
            continue
        row = slots.setdefault(c, {"slot": len(slots) + 1, "color": c, "ids": []})
        eid = elem.get("id")
        if eid and eid not in row["ids"]:
            row["ids"].append(eid)
    return list(slots.values())


def check_fit(slots: list[dict], colorway: dict) -> list[str]:
    """Raise when the colorway has fewer threads than the design has slots;
    return warnings for threads left over."""
    n, k = len(slots), len(colorway["threads"])
    if k < n:
        raise ValueError(f"colorway {colorway['name']!r} has {k} thread(s) but the design "
                         f"sews {n} color(s) ({', '.join(s['color'] for s in slots)})")
    if k > n:
        return [f"colorway {colorway['name']!r} has {k} threads, the design uses only the "
                f"first {n}"]
    return []


def recolor(tree, slots: list[dict], colorway: dict, dry_run: bool = False) -> list[dict]:
    """Paint each slot's elements in the colorway thread of that slot.
    Returns one row per slot: from, to, thread, number."""
    from cli_anything_inkstitch.trace.shape_prep import normalize_color
    threads = colorway["threads"]
    by_color = {s["color"]: threads[s["slot"] - 1] for s in slots}
    if not dry_run:
        done = set()
        for elem, prop in sewing_targets(tree):
            key = (elem, prop)
            if key in done:
                continue            # a clone's source is listed once per clone
            done.add(key)
            c = normalize_color(_style(elem, prop))
            if c in by_color:
                _set_style(elem, prop, by_color[c]["hex"])
    return [{"slot": s["slot"], "from": s["color"], "to": by_color[s["color"]]["hex"],
             "thread": by_color[s["color"]]["name"],
             "number": by_color[s["color"]]["number"]} for s in slots]


def merged_slots(rows: list[dict]) -> list[list[int]]:
    """Slots that the colorway sends to one thread."""
    by = {}
    for r in rows:
        by.setdefault(r["to"], []).append(r["slot"])
    return [v for v in by.values() if len(v) > 1]
