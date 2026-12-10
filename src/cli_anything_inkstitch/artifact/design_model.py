"""Design model — the shared state the artifact loop edits.

Read side: project SVG → editor JSON (objects with stable element ids, kind
classification, satin rail/rung decomposition, fill start/end handles).

Write side: edit ops → SVG mutations routed through the same primitives the
CLI commands use (project lock, SHA-256 coherence, history patches), so undo
and external-edit detection keep working and the binary's per-element stitch
plan cache keys stay stable.

No Click in this module (repo convention: pure logic outside commands/).
"""

from __future__ import annotations

import os
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from lxml import etree

from cli_anything_inkstitch.errors import ProjectError, UserError
from cli_anything_inkstitch.history import (
    attr_diff,
    document_replace,
    make_entry,
    node_delete,
    node_insert,
    push,
    subtree_replace,
)
from cli_anything_inkstitch.project import ProjectFile, project_lock
from cli_anything_inkstitch.svg.attrs import (
    SVG_NS,
    XLINK_NS,
    iter_inkstitch_attrs,
    qname,
)
from cli_anything_inkstitch.svg.document import (
    find_by_id,
    load_svg,
    save_svg,
    sha256_of,
)
from cli_anything_inkstitch.svg.elements import classify, element_summary

# stitch_plan_preview args mirroring `preview generate` defaults
# render-jumps=false is load-bearing: the engine's renderer
# (lib/svg/rendering.py color_block_to_point_lists) SPLICES jumps into the
# same polyline as stitches when rendering them, making travel visually
# indistinguishable from stitching. With false, paths split at every jump —
# so the gaps BETWEEN consecutive paths are exactly the jump/trim moves,
# which extract_stitch_blocks surfaces explicitly.
_PREVIEW_ARGS = {
    "render-mode": "simple",
    "needle-points": "false",
    "visual-commands": "false",
    "render-jumps": "false",
    "insensitive": "false",
}


@contextmanager
def _open_locked(project_file: str, *, mutate: bool = False):
    """Non-Click twin of commands._helpers.open_project: lock, load, SHA-check,
    yield (proj, tree), save on clean exit when mutating."""
    with project_lock(project_file):
        proj = ProjectFile.load(project_file)
        if not proj.svg_path:
            raise ProjectError("project has no SVG attached (run `document open` first)")
        if not Path(proj.svg_path).exists():
            raise ProjectError(f"SVG referenced by project not found: {proj.svg_path}")
        current_sha = sha256_of(proj.svg_path)
        if proj.svg_sha256 and current_sha != proj.svg_sha256:
            raise ProjectError(
                "SVG modified outside cli-anything-inkstitch since last command "
                "(re-open with `document open --force` to resync)"
            )
        tree = load_svg(proj.svg_path)
        yield proj, tree
        if mutate:
            proj.svg_sha256 = save_svg(tree, proj.svg_path)
            proj.save()


# -- read side ----------------------------------------------------------------

_SUBPATH_SPLIT = re.compile(r"(?=[Mm])")


def split_subpaths(d: str) -> list[str]:
    """Split a path's `d` into subpath strings (each starting with M/m)."""
    return [s.strip() for s in _SUBPATH_SPLIT.split(d or "") if s.strip()]


def _kind_of(elem, stitch_type: str) -> str:
    """Element kind the way the ENGINE classes elements
    (lib/elements/utils/nodes.py node_to_elements): satin_column param on a
    stroked path → SatinColumn, any fill paint → FillStitch, any stroke →
    Stroke. Method params (fill_method / stroke_method) are sub-parameters
    of the class, never the class — deriving kind from paint keeps unknown
    or newer-than-binary method values from orphaning an element as
    'other' (bit us live with cross_stitch)."""
    from cli_anything_inkstitch.svg.elements import has_fill, has_stroke
    if stitch_type == "satin_column":
        return "satin"
    if has_fill(elem):
        return "fill"
    if has_stroke(elem):
        return "run"
    return "other"


def _command_uses(tree, elem) -> list[dict[str, Any]]:
    """The element's visual commands: real connector-attached ones (what the
    engine honors) plus legacy bare-child markers (flagged legacy: the engine
    ignores those; a drag in the editor migrates them)."""
    from cli_anything_inkstitch.svg.commands import find_commands, find_legacy_markers
    return find_commands(tree, elem) + find_legacy_markers(elem)


def _is_command_use(elem) -> bool:
    if etree.QName(elem.tag).localname != "use":
        return False
    href = elem.get(f"{{{XLINK_NS}}}href") or elem.get("href") or ""
    return "inkstitch_" in href


def _is_command_plumbing(elem) -> bool:
    """Command connectors, anything inside a command group, and anything
    inside <defs>/<symbol> (e.g. the command symbols' own artwork) are
    infrastructure, not design objects — they must not render, list, or
    count as stitchable elements."""
    from cli_anything_inkstitch.svg.commands import CONNECTION_END, CONNECTION_START
    if elem.get(CONNECTION_START) or elem.get(CONNECTION_END):
        return True
    parent = elem.getparent()
    while parent is not None:
        if isinstance(parent.tag, str) and \
                etree.QName(parent.tag).localname in ("defs", "symbol"):
            return True
        if (parent.get("id") or "").startswith("command_group_"):
            return True
        parent = parent.getparent()
    return False


def _param_meta_for(stitch_type: str, param_names) -> dict[str, dict]:
    """Typed control metadata for the editor inspector, from the param schema.

    Only covers the params actually present on the element. Params the schema
    doesn't know (or a missing schema entirely) simply get no meta — the
    editor falls back to a free-text input, same as before.
    """
    try:
        from cli_anything_inkstitch.schema.cache import load_schema
        stitch_types = load_schema()["stitch_types"]
        params = stitch_types.get(stitch_type, {}).get("params", {})
    except Exception:  # noqa: BLE001 — schema cache problems must never break /design
        return {}

    def lookup(name: str):
        spec = params.get(name)
        if isinstance(spec, dict):
            return spec
        # Param not in this stitch type's schema (e.g. leftovers from a
        # previous fill method) — param definitions are shared across
        # inkstitch element types, so any type's spec is authoritative.
        for other in stitch_types.values():
            spec = (other.get("params") or {}).get(name)
            if isinstance(spec, dict):
                return spec
        return None

    meta: dict[str, dict] = {}
    for name in param_names:
        spec = lookup(name)
        if not isinstance(spec, dict):
            continue
        meta[name] = _meta_from_spec(spec)
    return meta


def _meta_from_spec(spec: dict) -> dict[str, Any]:
    m: dict[str, Any] = {"type": spec.get("type", "string")}
    for k in ("min", "max", "engine_min", "engine_max", "default", "tooltip", "gui_text", "value_kind",
              "sort_index", "group"):
        if spec.get(k) is not None:
            m[k] = spec[k]
    # honor the engine's read contract when it disagrees with the GUI type:
    # multi-value/list params must stay free-text (a number input would
    # reject "10 20"); int-declared-float-read params widen to float
    kind = m.get("value_kind")
    if kind in ("multi_float", "multi_int", "json"):
        m["type"] = "string"
    elif kind == "string" and m["type"] in ("float", "int"):
        m["type"] = "string"
    elif kind == "float" and m["type"] == "int":
        m["type"] = "float"
    options = spec.get("options") or spec.get("enum")
    if options:
        if m["type"] == "dropdown":
            # Ink/Stitch reads every dropdown param via get_int_param():
            # the stored value is the option's INDEX, the label is GUI-only
            m["options"] = [{"value": str(i), "label": str(o)}
                            for i, o in enumerate(options)]
        elif m["type"] == "combo":
            # combo params store the ParamOption id string verbatim —
            # engine reads plain get_param() (fill_stitch.py fill_method,
            # stroke.py stroke_method); option_labels are GUI-only
            labels = spec.get("option_labels") or options
            m["options"] = [{"value": str(o), "label": str(lb)}
                            for o, lb in zip(options, labels)]
        elif m["type"] in ("string", "str"):
            m["options"] = [{"value": str(o), "label": str(o)} for o in options]
    # normalize default to the STORED-value form the control commits
    # (the extractor renders dropdown defaults as labels for readability;
    # the editor select's option values are indexes/ids)
    if m.get("options") and m.get("default") is not None:
        d = str(m["default"])
        vals = [opt["value"] for opt in m["options"]]
        if d not in vals:
            labs = [opt["label"] for opt in m["options"]]
            if d in labs:
                m["default"] = vals[labs.index(d)]
        else:
            m["default"] = d
    return m


# The stitch-method selectors: the discriminator params the schema filters
# per-method params by. The editor promotes these inline even when unset.
_PRIMARY_PARAMS = frozenset({"fill_method", "stroke_method"})


def _available_params(stitch_type: str, set_names) -> dict[str, dict]:
    """Schema params applicable to this stitch type but NOT set on the element.

    Lets the editor offer every parameter the engine would read for the
    current stitch method (with schema defaults) instead of requiring the
    user to know inkstitch attr names. Changing fill_method/stroke_method
    reclassifies the element (svg/elements.py classify returns the method
    value as the stitch_type), so the applicable set follows automatically
    on the next design read.
    """
    try:
        from cli_anything_inkstitch.schema.cache import load_schema
        params = load_schema()["stitch_types"].get(stitch_type, {}).get("params", {})
    except Exception:  # noqa: BLE001 — schema cache problems must never break /design
        return {}
    out: dict[str, dict] = {}
    for name, spec in params.items():
        if name in set_names or not isinstance(spec, dict):
            continue
        m = _meta_from_spec(spec)
        if name in _PRIMARY_PARAMS:
            m["primary"] = True
        out[name] = m
    return out


def read_design(project_file: str) -> dict[str, Any]:
    """The design as editor JSON. Read-only (no lock held after return)."""
    with _open_locked(project_file) as (proj, tree):
        root = tree.getroot()
        objects: list[dict[str, Any]] = []
        for elem in root.iter():
            if not isinstance(elem.tag, str):
                continue
            local = etree.QName(elem.tag).localname
            if local not in ("path", "rect", "circle", "ellipse", "line", "polygon", "polyline"):
                continue
            if _is_command_use(elem) or _is_command_plumbing(elem) or not elem.get("id"):
                continue
            summary = element_summary(elem)
            stitch_type = summary["stitch_type"]
            kind = _kind_of(elem, stitch_type)
            from cli_anything_inkstitch.svg.commands import INKSCAPE_LABEL
            obj: dict[str, Any] = {
                "id": elem.get("id"),
                "label": elem.get(INKSCAPE_LABEL),
                "transform": elem.get("transform"),
                "kind": kind,
                "stitch_type": stitch_type,
                "tag": local,
                "d": elem.get("d"),
                "fill": summary["fill"],
                "stroke": summary["stroke"],
                "params": dict(iter_inkstitch_attrs(elem)),
                "commands": _command_uses(tree, elem),
            }
            obj["param_meta"] = _param_meta_for(stitch_type, obj["params"])
            obj["available_params"] = _available_params(stitch_type, obj["params"])
            if kind == "satin" and elem.get("d"):
                subpaths = split_subpaths(elem.get("d"))
                obj["rails"] = subpaths[:2]
                obj["rungs"] = subpaths[2:]
            if kind in ("fill", "satin"):
                # SatinColumn reads the same commands as fills — engine
                # satin_column.py start_point()/end_point() call
                # _get_command_point('starting_point'/'ending_point'), and
                # the command wins over nearest-point routing when present.
                # Engine names first; legacy invented names still display so
                # old designs show their (inert) markers until migrated.
                for cmd in obj["commands"]:
                    name = cmd["command"]
                    entry = {"x": cmd["x"], "y": cmd["y"], "use_id": cmd["use_id"],
                             **({"legacy": True} if cmd.get("legacy") else {})}
                    if name in ("starting_point", "fill_start"):
                        obj["start"] = entry
                    elif name in ("ending_point", "fill_end"):
                        obj["end"] = entry
            objects.append(obj)
        return {
            "origin": _origin_command_point(root),
            "svg_path": proj.svg_path,
            "width": root.get("width"),
            "height": root.get("height"),
            "viewBox": root.get("viewBox"),
            "objects": objects,
            # design-intent context (document set-context) + machine settings —
            # the constraints that drove digitizing decisions belong in front
            # of whoever is correcting the design
            "context": proj.session.get("context") or {},
            "reference": proj.session.get("reference") or None,
            "svg_path": proj.svg_path,
            "session": {k: proj.session.get(k)
                        for k in ("hoop", "thread_palette", "machine_target")
                        if proj.session.get(k)},
            # installed binary vs the source the schema was mined from — a
            # NEWER schema offers options an older binary silently ignores
            # (the gate's ignored_fill_method check measures actual cases)
            "engine": _engine_versions(),
        }


def _origin_command_point(root) -> list[float] | None:
    """The export origin the engine will use, if the design pins one.

    Engine reader: lib/output.py get_origin — a global "origin" command
    wins, else the centre of the stitch plan's bounding box. Global commands
    are standalone <use xlink:href="#inkstitch_origin"> symbols
    (lib/commands.py _standalone_commands / global_command, which errors on
    more than one); the point is the use's x/y through its transforms
    (StandaloneCommand.point). Returned in root user units, like every other
    editor coordinate; None when absent or ambiguous.
    """
    from cli_anything_inkstitch.svg.geometry import apply_matrix, ctm_for
    xlink = "{http://www.w3.org/1999/xlink}href"
    uses = [u for u in root.iter("{http://www.w3.org/2000/svg}use")
            if (u.get(xlink) or u.get("href") or "") == "#inkstitch_origin"]
    if len(uses) != 1:
        return None
    u = uses[0]
    x, y = apply_matrix(ctm_for(u), float(u.get("x", 0)), float(u.get("y", 0)))
    return [round(x, 4), round(y, 4)]


def _engine_versions() -> dict[str, Any]:
    out: dict[str, Any] = {}
    try:
        from cli_anything_inkstitch.binary import detect_binary_version, discover
        out["binary"] = detect_binary_version(discover())
    except Exception:  # noqa: BLE001
        out["binary"] = None
    try:
        from cli_anything_inkstitch.schema.cache import load_schema
        out["schema"] = load_schema().get("inkstitch_version")
    except Exception:  # noqa: BLE001
        out["schema"] = None
    try:
        # measured per-binary verdicts (schema/probe.py) — populated in the
        # background by the artifact server; absent until the probe has run
        from cli_anything_inkstitch.schema.probe import get_cached
        probe = get_cached()
        if probe is not None:
            out["ignored_fill_methods"] = probe.get("no_effect", [])
    except Exception:  # noqa: BLE001
        pass
    return out


def history_entries(project_file: str, limit: int = 50) -> dict[str, Any]:
    """Project history for the editor's History panel (read-only)."""
    from cli_anything_inkstitch.history import can_redo, can_undo
    with _open_locked(project_file) as (proj, _tree):
        entries = proj.history.get("entries", [])
        cursor = proj.history.get("cursor", -1)
        recent = entries[-limit:] if limit > 0 else entries
        offset = len(entries) - len(recent)
        return {
            "entries": [{
                "index": offset + i,
                "id": e["id"],
                "command": e["command"],
                "ts": e["ts"],
                "current": (offset + i) == cursor,
            } for i, e in enumerate(recent)],
            "cursor": cursor,
            "total": len(entries),
            "can_undo": can_undo(proj.history),
            "can_redo": can_redo(proj.history),
        }


# -- write side ---------------------------------------------------------------

def _find_use(tree, use_id: str):
    elem = find_by_id(tree, use_id)
    if elem is None or etree.QName(elem.tag).localname != "use":
        raise UserError(f"no <use> command with id={use_id!r}")
    return elem


def _xpath(svg_id: str) -> str:
    return f"//*[@id='{svg_id}']"


def _validated_param_value(elem, param: str, value: str) -> str:
    """Normalize a param write through the same validator `params set` uses.

    Known params get full validation against the engine's read contract
    (ranges, dropdown indexes, multi-value lists). Params the schema doesn't
    know pass through unchanged — set_attr must stay usable for attrs beyond
    the param surface.
    """
    try:
        from cli_anything_inkstitch.schema.cache import load_schema
        from cli_anything_inkstitch.schema.validate import validate_param
        stitch_types = load_schema()["stitch_types"]
        summary = element_summary(elem)
        spec = stitch_types.get(summary["stitch_type"], {})
        if param not in spec.get("params", {}):
            # cross-type lookup: shared definitions (e.g. leftovers from a
            # previous fill method) still deserve validation
            for other in stitch_types.values():
                if param in (other.get("params") or {}):
                    spec = other
                    break
            else:
                return value
        return validate_param(spec, param, value)
    except UserError:
        raise
    except Exception:  # noqa: BLE001 — schema problems must never block edits
        return value


def _apply_one(proj: ProjectFile, tree, op: dict[str, Any]) -> dict[str, Any]:
    name = op.get("op")
    if name == "set_attr":
        elem = find_by_id(tree, op["id"])
        if elem is None:
            raise UserError(f"no element with id={op['id']!r}")
        key = qname(str(op["name"]))
        before = {key: elem.get(key)}
        elem.set(key, _validated_param_value(elem, str(op["name"]), str(op["value"])))
        push(proj.history, make_entry(
            command=f"artifact edit set_attr --id {op['id']} {op['name']}={op['value']}",
            patch=attr_diff(_xpath(op["id"]), before, {key: elem.get(key)})))
        return {"op": name, "id": op["id"], "name": op["name"]}

    if name == "set_svg_attr":
        # plain (non-inkstitch) presentation attrs — needed for conversions
        # like fill→satin where the element must become a stroke element.
        # Whitelisted: this op must not become a generic XML escape hatch.
        # "label" maps to inkscape:label — the human-friendly display name
        # (ids stay stable; connectors and history reference them).
        from cli_anything_inkstitch.svg.commands import INKSCAPE_LABEL
        allowed = {"fill", "stroke", "stroke-width", "style", "opacity", "label"}
        attr = str(op["name"])
        if attr not in allowed:
            raise UserError(
                f"set_svg_attr: {attr!r} not allowed (one of {sorted(allowed)})")
        key = INKSCAPE_LABEL if attr == "label" else attr
        elem = find_by_id(tree, op["id"])
        if elem is None:
            raise UserError(f"no element with id={op['id']!r}")
        before = {key: elem.get(key)}
        elem.set(key, str(op["value"]))
        # inline style beats presentation attrs in the SVG cascade (and the
        # engine reads the cascade winner) — a competing style declaration
        # would make this write a silent visual no-op, so strip it in the
        # same undoable patch
        style = elem.get("style")
        if attr != "label" and style and attr in style:
            decls = [s.strip() for s in style.split(";")
                     if s.strip() and not s.strip().startswith(attr + ":")]
            before["style"] = style
            if decls:
                elem.set("style", "; ".join(decls))
            else:
                del elem.attrib["style"]
        after = {key: elem.get(key)}
        if "style" in before:
            after["style"] = elem.get("style")
        push(proj.history, make_entry(
            command=f"artifact edit set_svg_attr --id {op['id']} {attr}={op['value']}",
            patch=attr_diff(_xpath(op["id"]), before, after)))
        return {"op": name, "id": op["id"], "name": attr}

    if name == "del_attr":
        elem = find_by_id(tree, op["id"])
        if elem is None:
            raise UserError(f"no element with id={op['id']!r}")
        key = qname(str(op["name"]))
        before = {key: elem.get(key)}
        if key in elem.attrib:
            del elem.attrib[key]
        push(proj.history, make_entry(
            command=f"artifact edit del_attr --id {op['id']} {op['name']}",
            patch=attr_diff(_xpath(op["id"]), before, {key: None})))
        return {"op": name, "id": op["id"], "name": op["name"]}

    if name == "set_path":
        elem = find_by_id(tree, op["id"])
        if elem is None:
            raise UserError(f"no element with id={op['id']!r}")
        before = {"d": elem.get("d")}
        new_d, rungs_added = str(op["d"]), 0
        if (elem.get(qname("satin_column")) or "").lower() == "true":
            # A hand edit that leaves a rung-less satin's rails at different node counts pairs
            # unrelated nodes (the gate's twist_risk): pair them with square rungs, leaving the
            # rails exactly as drawn (resampling them would move the outline).
            import math

            from cli_anything_inkstitch.svg.geometry import ctm_for
            from cli_anything_inkstitch.trace.rungs import pair_unpaired_rails
            m = ctm_for(elem)
            scale = math.sqrt(abs(m[0] * m[3] - m[1] * m[2])) or 1.0
            new_d, rungs_added = pair_unpaired_rails(new_d, _uu_per_mm(tree.getroot()) / scale)
        elem.set("d", new_d)
        push(proj.history, make_entry(
            command=f"artifact edit set_path --id {op['id']}",
            patch=attr_diff(_xpath(op["id"]), before, {"d": elem.get("d")})))
        return {"op": name, "id": op["id"], **({"rungs_added": rungs_added} if rungs_added else {})}

    if name == "move_command":
        from cli_anything_inkstitch.svg import commands as vc
        use = _find_use(tree, op["use_id"])
        group = use.getparent()
        real = (etree.QName(group.tag).localname == "g"
                and (group.get("id") or "").startswith("command_group_"))
        if real:
            before_xml = etree.tostring(group).decode()
            result = vc.move_command(tree, op["use_id"], float(op["x"]), float(op["y"]))
            push(proj.history, make_entry(
                command=f"artifact edit move_command --use-id {op['use_id']}",
                patch=subtree_replace(_xpath(group.get("id")), before_xml,
                                      etree.tostring(group).decode())))
        else:
            # legacy bare-child marker: migrating it to the engine-recognized
            # connector structure IS the move (two history entries)
            elem = group
            index = list(elem).index(use)
            before_xml = etree.tostring(use).decode()
            result = vc.move_command(tree, op["use_id"], float(op["x"]), float(op["y"]))
            push(proj.history, make_entry(
                command=f"artifact edit move_command --use-id {op['use_id']} (remove legacy)",
                patch=node_delete(parent_xpath=_xpath(elem.get("id")), index=index,
                                  before_xml=before_xml)))
            new_group = result.pop("group")
            parent = new_group.getparent()
            _ensure_id(parent)
            push(proj.history, make_entry(
                command=f"artifact edit move_command --use-id {op['use_id']} (migrate)",
                patch=node_insert(parent_xpath=_xpath(parent.get("id")),
                                  index=list(parent).index(new_group),
                                  after_xml=etree.tostring(new_group).decode())))
        result.pop("group", None)
        return {"op": name, **result}

    if name == "attach_command":
        from cli_anything_inkstitch.svg import commands as vc
        elem = find_by_id(tree, op["id"])
        if elem is None:
            raise UserError(f"no element with id={op['id']!r}")
        result = vc.attach_command(tree, elem, str(op["command"]),
                                   float(op.get("x") or 0), float(op.get("y") or 0))
        group = result.pop("group")
        parent = group.getparent()
        _ensure_id(parent)
        push(proj.history, make_entry(
            command=f"artifact edit attach_command --id {op['id']} --command {result['command']}",
            patch=node_insert(parent_xpath=_xpath(parent.get("id")),
                              index=list(parent).index(group),
                              after_xml=etree.tostring(group).decode())))
        return {"op": name, "id": op["id"], **result}

    if name == "detach_command":
        from cli_anything_inkstitch.svg import commands as vc
        use = _find_use(tree, op["use_id"])         # validates existence
        container_probe = use.getparent()
        container = (container_probe.getparent()
                     if (container_probe.get("id") or "").startswith("command_group_")
                     else container_probe)
        _ensure_id(container)
        result = vc.detach_command(tree, op["use_id"])
        push(proj.history, make_entry(
            command=f"artifact edit detach_command --use-id {op['use_id']}",
            patch=node_delete(parent_xpath=_xpath(result["parent_id"]),
                              index=result["index"], before_xml=result["xml"])))
        return {"op": name, "use_id": op["use_id"]}

    if name == "flatten_transform":
        # engine tools (convert_to_satin, ...) emit elements with compensating
        # transforms; the editor works in root coordinates, so bake the
        # transform into the geometry and drop the attribute
        from cli_anything_inkstitch.svg.geometry import parse_transform, transform_d
        elem = find_by_id(tree, op["id"])
        if elem is None:
            raise UserError(f"no element with id={op['id']!r}")
        t = elem.get("transform")
        if not t:
            return {"op": name, "id": op["id"], "changed": False}
        before = {"d": elem.get("d"), "transform": t}
        elem.set("d", transform_d(elem.get("d") or "", parse_transform(t)))
        del elem.attrib["transform"]
        push(proj.history, make_entry(
            command=f"artifact edit flatten_transform --id {op['id']}",
            patch=attr_diff(_xpath(op["id"]), before,
                            {"d": elem.get("d"), "transform": None})))
        return {"op": name, "id": op["id"], "changed": True}

    if name == "reorder_element":
        # element order IS stitch order — the Layers panel's drag-to-reorder
        # is a digitizing operation. Moves elem before `before_id`, or to the
        # end of its parent when before_id is null.
        elem = find_by_id(tree, op["id"])
        if elem is None:
            raise UserError(f"no element with id={op['id']!r}")
        before_id = op.get("before_id")
        target = None
        if before_id:
            target = find_by_id(tree, str(before_id))
            if target is None:
                raise UserError(f"no element with id={before_id!r}")
            if target.getparent() is not elem.getparent():
                # The Layers panel lists shapes, but a shape often sits in its own group (a satin's
                # <g elem_..._sat>), so two neighbours in the list need not be SVG siblings (Bob 2026-11-21:
                # swapping two outline shapes errored). Stitch order is document order, so move the
                # ancestor of each that are siblings under their nearest common group.
                anc_t = [target] + list(target.iterancestors())
                chain = [elem] + list(elem.iterancestors())
                common = next((a for a in chain[1:] if any(a is x for x in anc_t)), None)
                if common is None or any(elem is x for x in anc_t):
                    raise UserError(f"can't move {op['id']!r} before {before_id!r}")
                elem = next(a for a in chain if a.getparent() is common)
                target = next(a for a in anc_t if a.getparent() is common)
                if elem is target:
                    return {"op": name, "id": op["id"], "changed": False}
        parent = elem.getparent()
        _ensure_id(parent)
        old_index = list(parent).index(elem)
        xml = etree.tostring(elem).decode()
        push(proj.history, make_entry(
            command=f"artifact edit reorder_element --id {op['id']} (remove)",
            patch=node_delete(parent_xpath=_xpath(parent.get("id")),
                              index=old_index, before_xml=xml)))
        parent.remove(elem)
        new_index = list(parent).index(target) if target is not None else len(parent)
        parent.insert(new_index, elem)
        push(proj.history, make_entry(
            command=f"artifact edit reorder_element --id {op['id']} (insert)",
            patch=node_insert(parent_xpath=_xpath(parent.get("id")),
                              index=new_index,
                              after_xml=etree.tostring(elem).decode())))
        return {"op": name, "id": op["id"], "moved": elem.get("id"), "index": new_index}

    if name == "delete_element":
        from cli_anything_inkstitch.svg import commands as vc
        elem = find_by_id(tree, op["id"])
        if elem is None:
            raise UserError(f"no element with id={op['id']!r}")
        # attached command groups reference the element by id — remove them
        # first so no dangling connectors survive (each its own undo step)
        removed_commands = 0
        for cmd in vc.find_commands(tree, elem):
            result = vc.detach_command(tree, cmd["use_id"])
            push(proj.history, make_entry(
                command=f"artifact edit delete_element --id {op['id']} "
                        f"(detach {cmd['command']})",
                patch=node_delete(parent_xpath=_xpath(result["parent_id"]),
                                  index=result["index"], before_xml=result["xml"])))
            removed_commands += 1
        parent = elem.getparent()
        _ensure_id(parent)
        index = list(parent).index(elem)
        before_xml = etree.tostring(elem).decode()
        parent.remove(elem)
        push(proj.history, make_entry(
            command=f"artifact edit delete_element --id {op['id']}",
            patch=node_delete(parent_xpath=_xpath(parent.get("id")),
                              index=index, before_xml=before_xml)))
        return {"op": name, "id": op["id"], "removed_commands": removed_commands}

    if name == "convert_element":
        return _convert_element(proj, tree, op)

    if name == "add_element":
        return _add_element(proj, tree, op)

    if name == "knife":
        return _knife(proj, tree, op)

    raise UserError(f"unknown edit op: {name!r}")


# -- knife ---------------------------------------------------------------------

_KNIFE_SRC = "data-knife-src"        # our own marker; the engine never reads it


def _design_elements(tree):
    """Stitchable shapes: not command plumbing, not template geometry inside
    defs/symbol/marker (svg/attrs.py in_nonrendered_container cites the
    engine readers that skip those)."""
    from cli_anything_inkstitch.svg.attrs import in_nonrendered_container
    for e in tree.getroot().iter():
        if (isinstance(e.tag, str) and e.get("id")
                and etree.QName(e.tag).localname in _SHAPE_TAGS
                and not _is_command_use(e) and not _is_command_plumbing(e)
                and not in_nonrendered_container(e)):
            yield e


def _fresh_id(tree, taken: set[str]) -> str:
    import secrets
    while True:
        cand = "elem_" + secrets.token_hex(3)
        if cand not in taken and find_by_id(tree, cand) is None:
            taken.add(cand)
            return cand


def _knife(proj: ProjectFile, tree, op: dict[str, Any]) -> dict[str, Any]:
    """Slice shapes along a polyline (editor knife tool). Atomic: every cut
    element is replaced by its pieces under ONE history entry, so a single
    undo restores all of them.

    op = {"op": "knife", "line": [[x, y], ...], "ids": [...] (optional)}
    ``line`` is in root user units (the editor's canvas space); without
    ``ids`` every design element is a candidate (Illustrator's knife cuts
    whatever lies under it).

    * fill / run: svg/knife.py, exact bezier subdivision. The line is mapped
      into each element's own coordinate system (inverse of its composed
      transform — an affine map keeps a straight cut straight), so pieces
      keep the original's transform and need no baking.
    * satin: the engine's own tool (CLAUDE.md "prefer the engine's tool"),
      see _knife_satins.

    Pieces are deep copies of the original — style, inkscape:label (with a
    piece suffix) and every inkstitch:* param carry over — with fresh ids,
    inserted where the original was (element order is stitch order).
    Commands attached to the original (fill start/end, …) reference its id
    and would dangle, so they are detached, as delete_element does.
    """
    from cli_anything_inkstitch.history import multi_patch
    from cli_anything_inkstitch.svg import commands as vc
    from cli_anything_inkstitch.svg.geometry import apply_matrix, ctm_for
    from cli_anything_inkstitch.svg.knife import knife_fill, knife_run

    raw = op.get("line") or []
    try:
        line = [(float(p[0]), float(p[1])) for p in raw]
    except (TypeError, ValueError, IndexError):
        raise UserError("knife: 'line' must be a list of [x, y] points")
    if len(line) < 2:
        raise UserError("knife: 'line' needs at least two points")
    ids = op.get("ids")
    if ids:
        targets = []
        for i in ids:
            e = find_by_id(tree, str(i))
            if e is None:
                raise UserError(f"no element with id={i!r}")
            targets.append(e)
    else:
        targets = list(_design_elements(tree))

    plans: list[tuple[Any, list[str]]] = []     # (element, piece d's)
    satins = []
    skipped: list[dict[str, str]] = []
    for elem in targets:
        kind = _kind_of(elem, classify(elem))
        if etree.QName(elem.tag).localname != "path":
            if ids:
                skipped.append({"id": elem.get("id"), "reason": "not a <path>"})
            continue
        if kind == "satin":
            satins.append(elem)
            continue
        if kind not in ("fill", "run"):
            continue
        m = _invert(ctm_for(elem))
        local = [apply_matrix(m, x, y) for x, y in line]
        d = elem.get("d") or ""
        try:
            pieces = (knife_fill if kind == "fill" else knife_run)(d, local)
        except (ValueError, IndexError, ZeroDivisionError):
            skipped.append({"id": elem.get("id"), "reason": "unreadable path data"})
            continue
        if pieces:
            plans.append((elem, pieces))
    if satins:
        plans.extend(_knife_satins(proj, tree, satins, line))
    if not plans:
        return {"op": "knife", "cut": [], "pieces": {}, "skipped": skipped}

    patches: list[dict] = []
    taken: set[str] = set()
    result_pieces: dict[str, list[str]] = {}
    for elem, pieces in plans:
        src_id = elem.get("id")
        for cmd in vc.find_commands(tree, elem):
            r = vc.detach_command(tree, cmd["use_id"])
            patches.append(node_delete(parent_xpath=_xpath(r["parent_id"]),
                                       index=r["index"], before_xml=r["xml"]))
        parent = elem.getparent()
        _ensure_id(parent)
        index = list(parent).index(elem)
        patches.append(node_delete(parent_xpath=_xpath(parent.get("id")), index=index,
                                   before_xml=etree.tostring(elem).decode("utf-8")))
        parent.remove(elem)
        from cli_anything_inkstitch.svg.commands import INKSCAPE_LABEL
        label = elem.get(INKSCAPE_LABEL) or src_id
        new_ids = []
        for k, piece in enumerate(pieces):
            if isinstance(piece, str):
                node = _copy_node(elem)
                node.set("d", piece)
            else:
                node = piece                       # engine-made satin piece
            # one label scheme for every kind, numbered in stitch order
            # (cut_satin's own "label n" counts backwards)
            node.set(INKSCAPE_LABEL, f"{label} {k + 1}")
            node.set("id", _fresh_id(tree, taken))
            node.tail = elem.tail
            parent.insert(index + k, node)
            patches.append(node_insert(parent_xpath=_xpath(parent.get("id")),
                                       index=index + k,
                                       after_xml=etree.tostring(node).decode("utf-8")))
            new_ids.append(node.get("id"))
        result_pieces[src_id] = new_ids
    cut = list(result_pieces)
    push(proj.history, make_entry(
        command=f"artifact edit knife ({', '.join(cut)})",
        patch=multi_patch(patches)))
    return {"op": "knife", "cut": cut, "pieces": result_pieces, "skipped": skipped}


def _copy_node(elem):
    import copy
    node = copy.deepcopy(elem)
    node.tail = None
    return node


def _invert(m):
    a, b, c, d, e, f = m
    det = a * d - b * c
    if abs(det) < 1e-15:
        raise UserError("knife: element has a degenerate transform")
    return (d / det, -b / det, -c / det, a / det,
            (c * f - d * e) / det, (b * e - a * f) / det)


def _rails_bbox(d: str):
    """Bbox of a satin's two rails ON the curve (flattened), not of the
    bezier control polygon — control points overstate a curved rail's span
    and made the drift guard below fire on an exact cut."""
    from cli_anything_inkstitch.artifact.gate import flatten_path
    pts = [q for sub in split_subpaths(d)[:2] for q in flatten_path(sub, 32)]
    if not pts:
        return None
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _knife_satins(proj: ProjectFile, tree, satins, line) -> list[tuple[Any, list]]:
    """Cut satin columns with the engine's own cut_satin extension.

    Engine contract (inkstitch/lib/extensions/cut_satin.py CutSatin):
    selected Stroke elements are cut lines — each subpath separately
    (``_select_elements``: ``as_multi_line_string().geoms``) — and a line
    cuts a satin where it intersects a rail in exactly one point
    (``_get_cut_points``: ``geom_type == "Point"``). The cut itself is
    ``SatinColumn.split(None, cut_points)`` (lib/elements/satin_column.py):
    rails are cut at the projected points, existing rungs go to the piece
    whose two rails they cross (``_assign_rungs_to_split_rails``) and rungs
    are added where a piece would lack them (``_add_rungs_if_necessary``).
    Pieces are inserted at the satin's index with the correction transform
    applied (``insert_satin``: ``apply_transform``), the satin and the cut
    lines are deleted.

    So the knife polyline is handed over with every segment as its own
    subpath (one rail crossing per segment, as the engine requires), in root
    coordinates on a root-level stroke. The engine runs on a scratch copy of
    the IN-MEMORY tree, so this op batches safely with others.

    The engine rebuilds rails from flattened coordinates, so pieces come
    back as polylines; their rails are refit as beziers the same way
    convert_element does (trace/satinize.py simplify_satin_d).
    """
    import tempfile
    from cli_anything_inkstitch.binary import require, run_extension
    from cli_anything_inkstitch.svg import commands as vc
    from cli_anything_inkstitch.svg.geometry import (
        apply_matrix,
        ctm_for,
        parse_transform,
        transform_d,
        transformed_bbox,
    )
    from cli_anything_inkstitch.svg.knife import knife_run
    from cli_anything_inkstitch.svg.units import check_scale_drift
    from cli_anything_inkstitch.trace.satinize import simplify_satin_d
    from cli_anything_inkstitch.commands.tools import _fit_tolerance

    # only satins whose rails the line actually crosses go to the engine
    crossed = []
    for s in satins:
        m = _invert(ctm_for(s))
        local = [apply_matrix(m, x, y) for x, y in line]
        subs = split_subpaths(s.get("d") or "")
        if any(knife_run(sub, local) for sub in subs[:2]):
            crossed.append(s)
    if not crossed:
        return []

    binary = require(None, proj.session)
    root_copy = etree.fromstring(etree.tostring(tree.getroot()))
    work = etree.ElementTree(root_copy)
    for s in crossed:
        twin = find_by_id(work, s.get("id"))
        twin.set(_KNIFE_SRC, s.get("id"))
        # the satin's own satin_cut_point commands would ALSO cut it
        # (cut_satin reads satin.get_commands("satin_cut_point")); the knife
        # is the only cut the user asked for, and every attached command is
        # detached from the original anyway
        for cmd in vc.find_commands(work, twin):
            vc.detach_command(work, cmd["use_id"])
    cut_id = "knife_cut_line"
    cut = etree.SubElement(root_copy, f"{{{SVG_NS}}}path")
    cut.set("id", cut_id)
    cut.set("d", " ".join(f"M{a[0]:.6g},{a[1]:.6g} L{b[0]:.6g},{b[1]:.6g}"
                          for a, b in zip(line, line[1:])))
    cut.set("fill", "none")
    cut.set("stroke", "#000000")       # a Stroke element (classify by paint)
    with tempfile.TemporaryDirectory() as tmp:
        tmp_svg = str(Path(tmp) / "knife.svg")
        Path(tmp_svg).write_bytes(etree.tostring(work, xml_declaration=True,
                                                 encoding="utf-8"))
        stdout = run_extension(binary, "cut_satin", tmp_svg,
                               ids=[s.get("id") for s in crossed] + [cut_id],
                               capture_stdout=True)
    if not stdout:
        return []
    out_root = etree.fromstring(stdout)
    tol = _fit_tolerance(tree)
    plans = []
    for s in crossed:
        sid = s.get("id")
        pieces = [e for e in out_root.iter()
                  if isinstance(e.tag, str) and e.get(_KNIFE_SRC) == sid]
        if len(pieces) < 2:
            continue                   # engine found no usable cut point
        before = _rails_bbox(s.get("d") or "")
        boxes = []
        for p in pieces:
            del p.attrib[_KNIFE_SRC]
            p.tail = None
            # insert_satin applied the correction transform; anything left
            # would mean raw d is not effective geometry (CLAUDE.md rule 5)
            if p.get("transform"):
                p.set("d", transform_d(p.get("d"), parse_transform(p.get("transform"))))
                del p.attrib["transform"]
            new_d, nb, na = simplify_satin_d(p.get("d"), tolerance=tol)
            if na < nb:
                p.set("d", new_d)
            bb = _rails_bbox(p.get("d"))
            if bb:
                boxes.append(bb)
        if s.get("transform") and before:
            # (bbox of a transformed box: the guard only checks spans)
            # pieces are baked into the parent's space; compare like for like
            before = transformed_bbox(before, parse_transform(s.get("transform")))
        if boxes:
            after = (min(b[0] for b in boxes), min(b[1] for b in boxes),
                     max(b[2] for b in boxes), max(b[3] for b in boxes))
            check_scale_drift("cut_satin", before, after, tolerance=0.05)
        plans.append((s, pieces))
    return plans


def _add_element(proj: ProjectFile, tree, op: dict[str, Any]) -> dict[str, Any]:
    """Create a new <path> from drawn geometry (editor pen tool).

    kind picks the paint so the engine classifies it as intended
    (svg/elements.py classify): "fill" → filled path (auto_fill),
    "run" → stroked path (running_stitch; also usable as rung guides for
    the engine's fill_to_satin). Appended after the last design element so
    it stitches last and inherits the same parent/layer context.
    """
    d = str(op.get("d") or "").strip()
    if not d or not d.upper().startswith("M"):
        raise UserError("add_element: 'd' must be SVG path data starting at M")
    kind = str(op.get("kind") or "run")
    if kind not in ("fill", "run"):
        raise UserError("add_element: 'kind' must be fill or run")
    color = str(op.get("color") or "#000000")
    import secrets
    new_id = "elem_" + secrets.token_hex(3)
    elem = etree.SubElement(tree.getroot(), f"{{{SVG_NS}}}path")
    elem.set("id", new_id)
    elem.set("d", d)
    if kind == "fill":
        elem.set("fill", color)
        elem.set("stroke", "none")
    else:
        elem.set("fill", "none")
        elem.set("stroke", color)
        elem.set("stroke-width", "1")
    # place after the last design element (element order IS stitch order)
    last = None
    for e in tree.getroot().iter():
        if (isinstance(e.tag, str) and e is not elem and e.get("id")
                and etree.QName(e.tag).localname in
                ("path", "rect", "circle", "ellipse", "line", "polygon", "polyline")
                and not _is_command_use(e) and not _is_command_plumbing(e)):
            last = e
    parent = tree.getroot()
    if last is not None:
        # re-home next to the last design element — which may live inside a
        # group (engine tools wrap their output in <g>s), so detach from
        # OUR parent (the root), not the destination's
        parent = last.getparent()
        elem.getparent().remove(elem)
        parent.insert(list(parent).index(last) + 1, elem)
    _ensure_id(parent)
    push(proj.history, make_entry(
        command=f"artifact edit add_element --kind {kind} ({new_id})",
        patch=node_insert(parent_xpath=_xpath(parent.get("id")),
                          index=list(parent).index(elem),
                          after_xml=etree.tostring(elem).decode("utf-8"))))
    return {"op": "add_element", "id": new_id, "kind": kind}


# -- stitch-type conversion -------------------------------------------------------

# (from_kind, to_kind) → (engine extension, args). Each extension rewrites
# the whole document on stdout; verified against
# ./inkstitch/lib/extensions/<name>.py (same tools `tools convert-*` wrap).
_ENGINE_CONVERSIONS = {
    ("run", "satin"): ("stroke_to_satin", {}),
    ("satin", "run"): ("satin_to_stroke", {"keep_satin": "false"}),
    ("fill", "run"): ("fill_to_stroke", {}),
}


def _convert_element(proj: ProjectFile, tree, op: dict[str, Any]) -> dict[str, Any]:
    elem = find_by_id(tree, op["id"])
    if elem is None:
        raise UserError(f"no element with id={op['id']!r}")
    kind = _kind_of(elem, classify(elem))
    to = str(op.get("to") or "")
    if to not in ("satin", "fill", "run"):
        raise UserError("convert_element: 'to' must be one of satin, fill, run")
    if to == kind:
        raise UserError(f"element {op['id']} is already a {kind}")
    if kind == "fill" and to == "satin":
        # the engine's fill_to_satin demands user-drawn rung guide lines
        # crossing the shape (lib/extensions/fill_to_satin.py errors without
        # them) — not a one-click conversion
        raise UserError(
            "fill → satin needs rung guide lines crossing the shape; "
            "ask the agent to add rungs and run the engine's fill_to_satin, "
            "or convert to a running stitch first")
    if (kind, to) in _ENGINE_CONVERSIONS:
        return _convert_via_engine(proj, tree, elem, op["id"], kind, to)
    if kind == "satin" and to == "fill":
        return _satin_to_fill(proj, tree, elem, op["id"])
    if kind == "run" and to == "fill":
        return _stroke_to_fill(proj, tree, elem, op["id"])
    raise UserError(f"conversion {kind} → {to} is not supported")


def _convert_via_engine(proj: ProjectFile, tree, elem, svg_id: str,
                        kind: str, to: str) -> dict[str, Any]:
    from cli_anything_inkstitch.binary import require, run_extension
    from cli_anything_inkstitch.svg.attrs import ensure_inkstitch_namespace
    ext, args = _ENGINE_CONVERSIONS[(kind, to)]
    binary = require(None, proj.session)
    # the binary reads the file on disk — apply_edits guarantees this op is
    # alone in its batch, so disk still matches the in-memory tree here
    before_xml = etree.tostring(tree.getroot()).decode("utf-8")
    stdout = run_extension(binary, ext, proj.svg_path, args=args,
                           ids=[svg_id], capture_stdout=True)
    if not stdout:
        raise UserError(
            f"{ext}: engine made no changes — the element may not meet the "
            "tool's geometry requirements")
    new_root = etree.fromstring(stdout)
    # fill_to_stroke leaves its px-space correction transform as an attribute
    # (engine writer lib/extensions/fill_to_stroke.py _insert_elements;
    # svg/units.py has the measured details) — bake it so raw path data
    # equals effective geometry, then refuse output that still drifted.
    # Same per-tool tolerances as commands/tools.py _SCALE_GUARD: span
    # checks are meaningless for stroke_to_satin (a zigzag run legitimately
    # collapses to the satin band around its spine).
    from cli_anything_inkstitch.svg.units import (
        art_bbox,
        bake_transforms,
        check_scale_drift,
    )
    new_tree = etree.ElementTree(new_root)
    bake_transforms(new_tree)
    tol = {"fill_to_stroke": 0.5, "satin_to_stroke": 0.5}.get(ext)
    if tol is not None:
        check_scale_drift(ext, art_bbox(tree), art_bbox(new_tree),
                          tolerance=tol)
    # node economy: simplify rails of satins this conversion produced
    # (same guard as commands/tools.py — untouched elements pass through)
    from cli_anything_inkstitch.commands.tools import (
        _fit_new_strokes,
        _simplify_new_satin_rails,
    )
    _simplify_new_satin_rails(ext, before_xml, new_tree)
    _fit_new_strokes(ext, before_xml, new_tree)
    tree._setroot(new_root)
    ensure_inkstitch_namespace(tree)
    push(proj.history, make_entry(
        command=f"artifact edit convert_element --id {svg_id} --to {to} ({ext})",
        patch=document_replace(before_xml,
                               etree.tostring(new_root).decode("utf-8"))))
    return {"op": "convert_element", "id": svg_id, "to": to, "via": ext}


def _set_paint(elem, fill: str, stroke: str) -> None:
    """Set fill/stroke winning over any inline style (style beats
    presentation attrs in the SVG cascade, so stale declarations must go)."""
    style = elem.get("style")
    if style:
        decls = [s.strip() for s in style.split(";")
                 if s.strip() and not s.strip().startswith(("fill:", "stroke:"))]
        if decls:
            elem.set("style", "; ".join(decls))
        else:
            del elem.attrib["style"]
    elem.set("fill", fill)
    elem.set("stroke", stroke)


def _satin_only_params() -> set[str]:
    """Param names read only by SatinColumn (mined from the schema) —
    cleared on conversion away from satin so no-longer-read attrs don't
    clutter the params panel. Falls back to just satin_column."""
    try:
        from cli_anything_inkstitch.schema.cache import load_schema
        st = load_schema()["stitch_types"]
        satin = set(st.get("satin_column", {}).get("params", {}))
        others: set[str] = set()
        for name, spec in st.items():
            if name in ("satin_column", "satin_zigzag"):
                continue
            others |= set(spec.get("params", {}))
        return (satin - others) | {"satin_column"}
    except Exception:  # noqa: BLE001 — schema problems must never block edits
        return {"satin_column"}


def _satin_to_fill(proj: ProjectFile, tree, elem, svg_id: str) -> dict[str, Any]:
    """Satin column → fill: the stitched band outline becomes the fill shape.

    Geometry only — the band ring is railA + reversed railB, the same
    outline the editor draws for satins. The result is an ordinary filled
    path; the engine classifies any element with a fill color as FillStitch
    (lib/elements/fill_stitch.py) — no invented attrs involved.

    The rails' own segments are reused — rail A forward, rail B reversed
    (exact: a cubic reverses by swapping its controls) — so the user's
    curves and node count survive instead of becoming a 12-points-per-curve
    polyline. Two CLOSED rails (a ring satin) become outer ring + hole:
    FillStitch.original_shape (lib/elements/fill_stitch.py) takes the
    largest subpath as the shape and subtracts the rest.
    """
    from cli_anything_inkstitch.svg.curvefit import (
        parse_segments,
        reverse_segments,
        segments_to_d,
    )
    subpaths = split_subpaths(elem.get("d") or "")
    if len(subpaths) < 2:
        raise UserError("satin → fill needs two rails on the element")
    try:
        a0, a_segs, a_closed = parse_segments(subpaths[0])
        b0, b_segs, b_closed = parse_segments(subpaths[1])
    except (ValueError, IndexError):
        raise UserError("satin → fill: could not read rail geometry")
    if not a_segs or not b_segs:
        raise UserError("satin → fill: could not read rail geometry")
    before_xml = etree.tostring(elem).decode("utf-8")
    color = element_summary(elem)["stroke"] or "#000000"
    if a_closed and b_closed:
        d = (segments_to_d(a0, a_segs, closed=True) + " "
             + segments_to_d(b0, b_segs, closed=True))
    else:
        # rails may be drawn in opposite directions (the engine reverses
        # them as needed, satin_column.py _get_rails_to_reverse): walk B
        # back from whichever of its ends is nearer A's end, or the band
        # outline crosses itself into a bow-tie
        import math as _m
        a_end, b_end = a_segs[-1][-1], b_segs[-1][-1]
        if _m.dist(a_end, b_end) <= _m.dist(a_end, b0):
            b_from, b_walk = reverse_segments(b0, b_segs)
        else:
            b_from, b_walk = b0, b_segs
        d = segments_to_d(a0, a_segs + [("L", b_from)] + b_walk, closed=True)
    elem.set("d", d)
    _set_paint(elem, fill=color, stroke="none")
    for local in _satin_only_params():
        key = qname(local)
        if key in elem.attrib:
            del elem.attrib[key]
    push(proj.history, make_entry(
        command=f"artifact edit convert_element --id {svg_id} --to fill",
        patch=subtree_replace(_xpath(svg_id), before_xml,
                              etree.tostring(elem).decode("utf-8"))))
    return {"op": "convert_element", "id": svg_id, "to": "fill", "via": "band"}


def _stroke_to_fill(proj: ProjectFile, tree, elem, svg_id: str) -> dict[str, Any]:
    """Stroke → fill: keep the path, paint it filled. FillStitch polygonizes
    the path shape (shapely closes open rings), so no geometry change is
    needed."""
    before_xml = etree.tostring(elem).decode("utf-8")
    color = element_summary(elem)["stroke"] or "#000000"
    _set_paint(elem, fill=color, stroke="none")
    push(proj.history, make_entry(
        command=f"artifact edit convert_element --id {svg_id} --to fill",
        patch=subtree_replace(_xpath(svg_id), before_xml,
                              etree.tostring(elem).decode("utf-8"))))
    return {"op": "convert_element", "id": svg_id, "to": "fill", "via": "paint"}


def _ensure_id(elem) -> None:
    if not elem.get("id"):
        import secrets
        elem.set("id", f"g_{secrets.token_hex(3)}")


def apply_edits(project_file: str, ops: list[dict[str, Any]]) -> dict[str, Any]:
    """Apply edit ops in order under one lock/load/save cycle.

    A batch is one user action (a group move, an align, a nudge burst), so
    its entries are folded into ONE history entry (`multi_patch`, which
    undoes its parts in reverse order): one Cmd+Z undoes the whole action.
    Before, an align of three satins with start/end markers took nine undo
    steps. Entries are only folded when all of them are plain SVG patches;
    anything else keeps its own entries. All-or-nothing: an invalid op
    aborts the batch before anything is written to disk.
    """
    if not ops:
        return {"applied": 0}
    if len(ops) > 1 and any(o.get("op") == "convert_element" for o in ops):
        # engine-backed conversions run the binary against the on-disk file
        # and swap in its whole-document output — batching them with other
        # ops would silently drop the earlier in-memory edits
        raise UserError("convert_element must be the only op in its batch")
    results = []
    with _open_locked(project_file, mutate=True) as (proj, tree):
        before_ids = {e.get("id") for e in proj.history.get("entries", [])}
        for op in ops:
            results.append(_apply_one(proj, tree, op))
        _fold_batch_history(proj.history, before_ids)
    proj_after = ProjectFile.load(project_file)
    return {"applied": len(results), "results": results,
            "svg_sha256": proj_after.svg_sha256}


def _fold_batch_history(history: dict, before_ids: set) -> None:
    """Replace the entries a batch just pushed with one multi-patch entry."""
    from cli_anything_inkstitch.history import multi_patch
    entries = history.get("entries", [])
    new = [e for e in entries if e.get("id") not in before_ids]
    if len(new) < 2 or entries[-len(new):] != new:
        return                                  # nothing to fold / not contiguous
    if any(e.get("scope", "svg") != "svg"
           or e["patch"].get("type") in ("oversize", "metadata_diff") for e in new):
        return
    commands = [e["command"] for e in new]
    label = commands[0] if len(set(commands)) == 1 else \
        f"{commands[0]} (+{len(commands) - 1} more)"
    merged = make_entry(command=label,
                        patch=multi_patch([e["patch"] for e in new]))
    history["entries"] = entries[:-len(new)]
    history["cursor"] = len(history["entries"]) - 1
    push(history, merged)


def apply_history_step(project_file: str, *, redo: bool = False) -> dict[str, Any]:
    """Step the project history one entry back (or forward with redo=True).

    Same machinery as `session undo`/`session redo`, so browser Cmd+Z and CLI
    undo interleave on one history. Artifact edits only produce SVG patches;
    a metadata entry (e.g. set-palette) is refused rather than half-applied.
    """
    from cli_anything_inkstitch.history import apply_patch, peek_redo, peek_undo
    with _open_locked(project_file, mutate=True) as (proj, tree):
        entry = (peek_redo if redo else peek_undo)(proj.history)
        if entry is None:
            return {"applied": None, "cursor": proj.history.get("cursor", -1)}
        patch = entry["patch"]
        if patch["type"] == "metadata_diff":
            raise UserError(
                "next history entry is a session-metadata change; "
                "use `session undo` in the CLI for it"
            )
        apply_patch(tree, patch, reverse=not redo)
        proj.history["cursor"] += 1 if redo else -1
        return {"applied": entry["id"], "command": entry["command"],
                "cursor": proj.history["cursor"]}


# -- entry/exit routing for the editor overlay -----------------------------------

_SHAPE_TAGS = ("path", "rect", "circle", "ellipse", "line", "polygon", "polyline")


def _uu_per_mm(root) -> float:
    """User units per millimetre for the document: viewBox width over the mm
    width attr. Falls back to CSS px (96/25.4) when the width is unitless or
    absent, so travel thresholds stay in real millimetres."""
    vb = (root.get("viewBox") or "").replace(",", " ").split()
    m = re.match(r"^\s*([\d.]+)\s*mm\s*$", root.get("width") or "")
    if len(vb) == 4 and m:
        try:
            width_mm = float(m.group(1))
            if width_mm > 0:
                return float(vb[2]) / width_mm
        except ValueError:
            pass
    return 96.0 / 25.4


def _shape_id_for(elem) -> str:
    """The id of the group a column belongs to (its logical shape), so the
    editor can tell whether every column of one shape sews as a single run.
    A satin's immediate parent <g> is its shape group (the planner writes each
    shape as a `shapeNN_sat` group of columns); with no such group the element
    stands alone and is its own shape."""
    parent = elem.getparent()
    if (parent is not None and isinstance(parent.tag, str)
            and etree.QName(parent.tag).localname == "g" and parent.get("id")):
        return parent.get("id")
    return elem.get("id")


def route_plan(project_file: str) -> dict[str, Any]:
    """Entry/exit points for every satin column, in sewing order, for the
    editor's Entry/Exit overlay.

    Each column reports where its stitching starts (`entry`) and ends (`exit`)
    in design user coordinates -- the same space as /preview and the canvas, so
    the client overlays them directly -- plus which shape group it belongs to
    and whether the travel into it from the previous column crosses bare fabric
    (`is_jump_before`). The entry/exit decision and the bare-fabric test are the
    engine's start_at_nearest_point sew-walk, shared with the trim model
    (trace.glyph_columns.route_walk / glyph_polygon), so these markers match
    what auto-route and the exposed-travel checks see. Read-only.

    Columns are walked in document order (element order IS stitch order). The
    covered area is the union of every satin band plus any fill shape, so travel
    that stays under thread is not flagged. `exposed` and the threshold are in
    millimetres. Without the geometry libraries (shapely), entry/exit still come
    back; no travel is classified as a jump.
    """
    from cli_anything_inkstitch.artifact.gate import flatten_path
    from cli_anything_inkstitch.svg.elements import classify
    from cli_anything_inkstitch.svg.geometry import apply_matrix, ctm_for
    from cli_anything_inkstitch.trace.glyph_columns import (
        EXPOSED_TRAVEL_MM,
        centre_line,
        column_ends,
        route_walk,
    )

    def _off(elem, name):
        # readers: lib/elements/satin_column.py start_at_nearest_point / end_at_nearest_point
        # (get_boolean_param, default True)
        return (elem.get(f"{{http://inkstitch.org/namespace}}{name}") or "").strip().lower() in ("false", "0", "no", "off")

    with _open_locked(project_file) as (proj, tree):
        root = tree.getroot()
        uu_per_mm = _uu_per_mm(root)
        columns: list[dict[str, Any]] = []
        fill_rings: list[list[tuple[float, float]]] = []
        for elem in root.iter():
            if not isinstance(elem.tag, str):
                continue
            if etree.QName(elem.tag).localname not in _SHAPE_TAGS:
                continue
            if _is_command_use(elem) or _is_command_plumbing(elem) or not elem.get("id"):
                continue
            d = elem.get("d")
            if not d:
                continue
            stitch_type = classify(elem)
            kind = _kind_of(elem, stitch_type)
            ctm = ctm_for(elem)
            root_pts = lambda pts: [apply_matrix(ctm, x, y) for x, y in pts]
            if kind == "satin":
                subs = split_subpaths(d)
                if len(subs) < 2:
                    continue
                left = root_pts(flatten_path(subs[0]))
                right = root_pts(flatten_path(subs[1]))
                if len(left) < 2 or len(right) < 2:
                    continue
                columns.append({
                    "element_id": elem.get("id"),
                    "shape_id": _shape_id_for(elem),
                    "ends": column_ends(left, right),
                    "band": left + right[::-1],
                    "left": left, "right": right,
                    # end_at_nearest_point off: sewn as drawn (route_walk as_drawn)
                    "as_drawn": _off(elem, "end_at_nearest_point"),
                    "exact": _off(elem, "start_at_nearest_point"),
                })
            elif kind == "fill":
                for sub in split_subpaths(d):
                    ring = root_pts(flatten_path(sub))
                    if len(ring) >= 3:
                        fill_rings.append(ring)

    covered = None
    try:
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
        polys = []
        for c in columns:
            band = c["band"]
            if len(band) >= 3:
                p = Polygon(band)
                polys.append(p if p.is_valid else p.buffer(0))
        for ring in fill_rings:
            p = Polygon(ring)
            polys.append(p if p.is_valid else p.buffer(0))
        if polys:
            covered = unary_union(polys).buffer(0.05 * uu_per_mm)
    except Exception:  # noqa: BLE001 — without geometry libs, show dots, flag no jumps
        covered = None

    ends = [c["ends"] for c in columns]
    lines = None
    if any(c["as_drawn"] for c in columns):
        try:
            lines = [centre_line(c["left"], c["right"]) for c in columns]
        except Exception:  # noqa: BLE001 — without shapely: entry at end_a, no hidden run
            lines = None
    records = route_walk(ends, covered, as_drawn=[c["as_drawn"] for c in columns],
                         centre_lines=lines, exact=[c["exact"] for c in columns])
    threshold_uu = EXPOSED_TRAVEL_MM * uu_per_mm
    rnd = lambda p: [round(p[0], 3), round(p[1], 3)]
    out = []
    for col, rec in zip(columns, records):
        exposed_mm = rec["exposed"] / uu_per_mm if uu_per_mm else 0.0
        out.append({
            "order": rec["order"],
            "shape_id": col["shape_id"],
            "element_id": col["element_id"],
            "entry": rnd(rec["entry"]),
            "exit": rnd(rec["exit"]),
            "is_jump_before": rec["exposed"] > threshold_uu,
            "exposed_mm": round(exposed_mm, 3),
        })
    # A starting_point / ending_point command wins over nearest-point routing in the engine
    # (satin_column.py _get_command_point), so the overlay shows the pinned point (checked: the engine's first stitch is the command point)
    # once Bob drags a dot or adds a start/end point (2026-11-21).
    try:
        pins = {o["id"]: o for o in read_design(project_file)["objects"]
                if (o.get("start") and not o["start"].get("legacy"))
                or (o.get("end") and not o["end"].get("legacy"))}
    except Exception:  # noqa: BLE001 — the overlay never fails over a marker
        pins = {}
    for col, rec in zip(columns, out):
        o = pins.get(col["element_id"])
        if not o:
            continue
        for role, key in (("start", "entry"), ("end", "exit")):
            h = o.get(role)
            if h and not h.get("legacy"):
                rec[key] = rnd((h["x"], h["y"]))   # the engine sews from/to the command point itself
                rec[key + "_pinned"] = True
    return {
        "columns": out,
        "viewBox": root.get("viewBox"),
        "uu_per_mm": uu_per_mm,
        "exposed_threshold_mm": EXPOSED_TRAVEL_MM,
    }


# -- stitch sequence for the editor timeline -------------------------------------

_STROKE_RE = re.compile(r"stroke:\s*([^;]+)")


def extract_stitch_blocks(svg_bytes: bytes) -> dict[str, Any]:
    """Parse Ink/Stitch's stitch-plan SVG into ordered stitch polylines.

    The plan layer (`__inkstitch_stitch_plan__`) is rendered side-by-side with
    the design via a translate() on the layer — we deliberately DROP that
    translate so coordinates land back on the design, and apply each path's
    scale() so they're in design user units. Structure: one group per color
    block, one path per continuous stitch section; every path vertex is a
    needle penetration, in stitch order.
    """
    from cli_anything_inkstitch.artifact.gate import flatten_path
    from cli_anything_inkstitch.svg.geometry import apply_matrix, parse_transform

    svg_ns = "{http://www.w3.org/2000/svg}"
    root = etree.fromstring(svg_bytes)
    plan = None
    for g in root.iter(svg_ns + "g"):
        if g.get("id") == "__inkstitch_stitch_plan__":
            plan = g
            break
    if plan is None:
        raise UserError("no stitch plan layer in preview output")

    blocks: list[dict[str, Any]] = []
    total = 0
    for block in plan:
        if not isinstance(block.tag, str) or etree.QName(block.tag).localname != "g":
            continue
        color = None
        paths: list[list[list[float]]] = []
        for p in block.iter(svg_ns + "path"):
            style = p.get("style") or ""
            if color is None:
                m = _STROKE_RE.search(style)
                color = m.group(1).strip() if m else "#000000"
            # The engine writes each plan path in px with a transform back to user
            # units: scale() when the viewBox starts at 0, but a full matrix() (scale +
            # the viewBox origin) when it doesn't, as in Illustrator exports. Apply the
            # whole transform; reading only scale() drew such designs offset and ~3x big.
            mtx = parse_transform(p.get("transform"))
            pts = [[round(v, 3) for v in apply_matrix(mtx, x, y)]
                   for x, y in flatten_path(p.get("d") or "")]
            if len(pts) >= 2:
                paths.append(pts)
                total += len(pts)
        if paths:
            # paths split at needle-up moves (render-jumps=false), so each
            # inter-path gap is a jump/trim travel segment
            jumps = [[*paths[i - 1][-1], *paths[i][0]]
                     for i in range(1, len(paths))]
            blocks.append({"color": color or "#000000", "paths": paths,
                           "jumps": jumps})
    return {"blocks": blocks, "total_stitches": total}


def _cut_moves(binary: str, svg_path: str,
               ids: list[str] | None = None) -> list[bool] | None:
    """For each needle-up move, in order: was the thread cut before it?

    The plan SVG cannot answer this. It splits the stitching at every needle-up
    move, so a trim and a float look identical in it -- which is why the canvas
    drew both the same and nobody could tell a clean design from one dragging
    thread between letters. Only the machine command stream carries TRIM, so
    this costs a second engine call.
    """
    from cli_anything_inkstitch.binary import run_extension
    try:
        out = run_extension(binary, "output", svg_path,
                            args={"format": "csv"}, ids=list(ids or []),
                            capture_stdout=True)
    except Exception:
        return None                      # never let this break the plan
    if not out:
        return None
    return _cut_from_commands(out)


def _cut_from_commands(out: bytes) -> list[bool]:
    seq = [m.group(1) for m in re.finditer(
        r'"\*","\d+","(\w+)"', out.decode("utf-8", "replace"))]
    cut: list[bool] = []
    for i, cmd in enumerate(seq):
        if cmd != "JUMP":
            continue
        window = seq[max(0, i - 3):i]
        cut.append("TRIM" in window or "COLOR_CHANGE" in window)
    return cut


def _mark_cut(blocks: list[dict[str, Any]], cut: list[bool] | None) -> None:
    """Attach per-gap cut flags to the blocks, aligned by stitch order.

    The command stream has one move the blocks do not: the initial jump into
    the design. Each colour change is likewise a move between blocks rather
    than a gap inside one. Walk both in step.
    """
    if cut is None:
        return
    i = 1                                 # skip the jump into the design
    for b_index, block in enumerate(blocks):
        if b_index:
            i += 1                        # the colour change between blocks
        n = len(block.get("jumps", []))
        flags = cut[i:i + n]
        if len(flags) != n:
            return                        # counts disagree; say nothing
        block["jumps_cut"] = flags
        i += n


def stitch_sequence(project_file: str, *, binary_override: str | None = None,
                    exclude: list[str] | None = None) -> dict[str, Any]:
    """Authoritative stitch order for the editor's plan display + timeline.

    `exclude` drops elements from the plan by re-planning the visible
    subset: stitch_plan_preview accepts a selection (--id per element), so
    the include list is every stitchable element id minus the excluded
    ones. Passing no ids keeps whole-document behavior byte-identical.
    """
    ids: list[str] | None = None
    if exclude:
        dropped = set(exclude)
        shape_tags = ("path", "rect", "circle", "ellipse", "line",
                      "polygon", "polyline")
        with _open_locked(project_file) as (_proj, tree):
            all_ids = [
                elem.get("id") for elem in tree.getroot().iter()
                if isinstance(elem.tag, str)
                and etree.QName(elem.tag).localname in shape_tags
                and elem.get("id")
                and not _is_command_use(elem)
                and not _is_command_plumbing(elem)]
        ids = [i for i in all_ids if i not in dropped]
        if not ids:
            return {"blocks": [], "total_stitches": 0}
    # both engine passes read ONE snapshot: _mark_cut aligns their results
    # move by move, so they must describe the same revision of the design.
    # They are independent reads of that copy, so they run side by side:
    # each binary launch costs ~1.1 s of startup alone, and back to back the
    # editor waited for both (measured on a 14k-stitch design: 3.7 s
    # sequential, 2.2 s parallel, identical plan and trim flags).
    from concurrent.futures import ThreadPoolExecutor
    with engine_snapshot(project_file, binary_override=binary_override) as (binary, path):
        # warm engine: plan SVG + machine commands from ONE stitch plan in one call (Bob 2026-11-21, "as snappy as
        # we can"); same bytes as the two separate passes, which stay the fallback
        if os.environ.get("INKSTITCH_WARM_SOCKET"):
            try:
                import struct as _struct
                from cli_anything_inkstitch.binary import run_extension
                both = run_extension(binary, "editor_plan", path, args=_PREVIEW_ARGS, ids=list(ids or []),
                                     capture_stdout=True) or b""
                (n,) = _struct.unpack(">I", both[:4])
                out = extract_stitch_blocks(both[4:4 + n])
                _mark_cut(out["blocks"], _cut_from_commands(both[4 + n:]))
                return out
            except Exception:
                pass
        with ThreadPoolExecutor(max_workers=2) as pool:
            plan = pool.submit(_render_plan, binary, path, ids)
            cut = pool.submit(_cut_moves, binary, path, ids)
            out = extract_stitch_blocks(plan.result())
            _mark_cut(out["blocks"], cut.result())
    return out


# -- Tier-2: authoritative stitch plan ------------------------------------------

def ensure_prepped(project_file: str) -> bool:
    """Guarantee the on-disk SVG carries inkstitch_svg_version metadata.

    The compiled binary blocks headless invocations with a GUI dialog on
    unversioned SVGs, so the binary must never see one (spec §6a finding 3).
    load_svg stamps the marker in memory; this persists it when missing.
    Returns True if the file was modified.
    """
    with _open_locked(project_file) as (proj, _tree):
        raw = Path(proj.svg_path).read_text(encoding="utf-8", errors="replace")
        if "inkstitch_svg_version" in raw:
            return False
    with _open_locked(project_file, mutate=True):
        pass  # load_svg stamped the marker; mutate=True persists it
    return True


@contextmanager
def engine_snapshot(project_file: str, *, binary_override: str | None = None):
    """Yield ``(binary, path)``: a private copy of the design for the engine.

    Rendering used to run the binary while holding the project lock, so
    every /edit and /design request from the editor queued behind a render
    that takes seconds. Now the lock is held only to copy the file; the
    engine reads the copy. The render may then describe a revision one edit
    old — the editor re-requests the plan after every edit and drops
    superseded answers (editor.html fetchTier2 / tier2Gen).

    The copy lives in a temp dir under the original file name. Nothing the
    engine reads depends on the file's location: the design name comes from
    the in-file sodipodi:docname (inkstitch lib/extensions/base.py
    get_base_file_name), and stitch_plan_preview / output write their own
    temp files (lib/extensions/stitch_plan_preview.py, output.py).
    """
    import tempfile
    from cli_anything_inkstitch.binary import require

    ensure_prepped(project_file)
    with _open_locked(project_file) as (proj, _tree):
        binary = require(binary_override, proj.session)
        src = Path(proj.svg_path)
        data = src.read_bytes()
    with tempfile.TemporaryDirectory(prefix="inkstitch-render-") as td:
        copy = Path(td) / src.name
        copy.write_bytes(data)
        yield binary, str(copy)


def _render_plan(binary: str, svg_path: str, ids: list[str] | None) -> bytes:
    """The engine's stitch-plan SVG. Empty output is an engine failure: the
    engine exits 0 after printing an error (engine_output.py), and lxml then
    reported only "Document is empty" (P1-19's one captured failure, under
    load). Raise with the engine's own stderr instead."""
    from cli_anything_inkstitch.binary import run_extension_full
    from cli_anything_inkstitch.engine_output import EngineOutputError
    out, err = run_extension_full(binary, "stitch_plan_preview", svg_path,
                                  args=_PREVIEW_ARGS, ids=list(ids or []),
                                  capture_stdout=True)
    if not (out or b"").strip():
        raise EngineOutputError("stitch_plan_preview", "wrote no SVG", err)
    return out


def stitch_plan_svg(project_file: str, *, binary_override: str | None = None,
                    ids: list[str] | None = None) -> bytes:
    """Authoritative Tier-2 render: the binary's stitch-plan SVG for the design.

    Runs on an engine_snapshot, so the project lock is free while the
    binary works."""
    with engine_snapshot(project_file, binary_override=binary_override) as (binary, path):
        return _render_plan(binary, path, ids)
