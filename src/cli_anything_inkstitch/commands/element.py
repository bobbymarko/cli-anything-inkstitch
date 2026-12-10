"""`element` command group."""

from __future__ import annotations

import secrets

import click
from lxml import etree

from cli_anything_inkstitch.commands._helpers import (
    open_project,
    record,
    require_id,
    xpath_for_id,
)
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.history import attr_diff, node_delete
from cli_anything_inkstitch.output import emit, print_table
from cli_anything_inkstitch.svg.attrs import INKSTITCH_PREFIX, qname
from cli_anything_inkstitch.svg.document import all_addressable_elements
from cli_anything_inkstitch.svg.elements import classify, describe_element, element_summary


@click.group("element")
def element():
    """Enumerate and inspect SVG elements."""


@element.command("list")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--refresh", is_flag=True, help="Rescan the SVG and rebuild cached snapshot.")
@click.option("--filter", "stitch_type_filter", default=None,
              help="Only show elements of this stitch type.")
@click.option("--with-params", is_flag=True, help="Include set_params in output.")
@click.pass_context
def list_cmd(ctx, project_path, refresh, stitch_type_filter, with_params):
    with open_project(ctx, project_path, mutate=refresh) as (proj, tree):
        if tree is None:
            raise UserError("project has no SVG attached; use `document open --svg <path>`")
        rows = []
        for elem in all_addressable_elements(tree):
            if not elem.get("id"):
                continue
            summary = element_summary(elem)
            if stitch_type_filter and summary["stitch_type"] != stitch_type_filter:
                continue
            rows.append(summary)
        if refresh:
            proj.elements.clear()
            for r in rows:
                proj.elements[r["id"]] = {
                    "tag": r["tag"],
                    "stitch_type": r["stitch_type"],
                    "set_params": r["set_params"],
                }
        # Surface design-intent context so the LLM sees it on every list call.
        ctx_obj = proj.session.get("context") or {}
        payload = {"elements": rows, "count": len(rows)}
        if ctx_obj:
            payload["document_context"] = ctx_obj
        if with_params or ctx.obj.get("json"):
            emit(ctx, payload)
        else:
            cols = ["id", "tag", "label", "stitch_type", "fill", "stroke"]
            emit(ctx, payload, human=lambda c: print_table(rows, cols))


@element.command("get")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "svg_id", required=True)
@click.pass_context
def get(ctx, project_path, svg_id):
    with open_project(ctx, project_path) as (_proj, tree):
        elem = require_id(tree, svg_id)
        attrs = {k: v for k, v in elem.attrib.items()}
        result = {
            "id": svg_id,
            **element_summary(elem),
            "attributes": attrs,
        }
        emit(ctx, result)


@element.command("describe")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "svg_id", default=None,
              help="Describe a single element. Omit to describe all addressable elements.")
@click.option("--neighbors/--no-neighbors", default=True,
              help="Include bbox-overlap relationships with other elements.")
@click.pass_context
def describe(ctx, project_path, svg_id, neighbors):
    """Rich, derived per-element context for AI reasoning.

    Returns geometry-derived facts that aren't on the element directly:
    bbox in mm and as % of the design, position (3x3 grid descriptor),
    aspect ratio, area %, closest named color, and (if --neighbors)
    bbox-overlap relationships with other elements.

    Use this before calling `params set` so the LLM knows what each element
    is and how it relates to its surroundings.
    """
    from cli_anything_inkstitch.svg.geometry import (
        bbox_area,
        design_bbox_from_root,
        element_bbox_in_root,
        px_to_mm,
    )

    with open_project(ctx, project_path) as (proj, tree):
        root = tree.getroot()
        d_bbox = design_bbox_from_root(root)
        d_w_px = max(d_bbox[2] - d_bbox[0], 1.0)
        d_h_px = max(d_bbox[3] - d_bbox[1], 1.0)
        d_area_px = bbox_area(d_bbox) or 1.0

        all_elems: list[tuple[object, object]] = []
        geom_meta: dict[str, dict] = {}
        for e in all_addressable_elements(tree):
            if not e.get("id"):
                continue
            try:
                bb, meta = element_bbox_in_root(e)
            except Exception:  # noqa: BLE001
                bb, meta = None, {}
            geom_meta[e.get("id")] = meta
            all_elems.append((e, bb))

        doc_context = proj.session.get("context") or {}

        # P4-3: satin, split satin or fill, from each satin's widths
        from cli_anything_inkstitch.artifact.gate import mm_per_unit
        from cli_anything_inkstitch.embroidery.wide_shapes import satin_advice
        mm_uu = mm_per_unit(root.get("width"), root.get("viewBox"))

        def _advice(e):
            if classify(e) != "satin_column":
                return {}
            a = satin_advice(e, mm_uu)
            return {"width_advice": a} if a else {}

        if svg_id is not None:
            target = next(((e, bb) for e, bb in all_elems if e.get("id") == svg_id), None)
            if target is None:
                raise UserError(f"no element with id={svg_id!r} in SVG")
            description = describe_element(
                target[0], target[1], d_bbox,
                all_elems if neighbors else [],
                d_w_px, d_h_px, d_area_px,
            )
            description.update(geom_meta.get(svg_id, {}))
            description.update(_advice(target[0]))
            if doc_context:
                description["document_context"] = doc_context
            emit(ctx, description)
            return

        out = []
        for e, bb in all_elems:
            desc = describe_element(
                e, bb, d_bbox,
                all_elems if neighbors else [],
                d_w_px, d_h_px, d_area_px,
            )
            desc.update(geom_meta.get(e.get("id"), {}))
            desc.update(_advice(e))
            out.append(desc)
        payload = {
            "design_bbox_px": list(d_bbox),
            "design_size_mm": [round(px_to_mm(d_w_px), 2),
                                round(px_to_mm(d_h_px), 2)],
            "elements": out,
            "count": len(out),
        }
        if doc_context:
            payload["document_context"] = doc_context
        emit(ctx, payload)


@element.command("identify")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "svg_id", required=True)
@click.pass_context
def identify(ctx, project_path, svg_id):
    """Echo the element-class dispatch for one element."""
    with open_project(ctx, project_path) as (_proj, tree):
        elem = require_id(tree, svg_id)
        emit(ctx, {"id": svg_id, "stitch_type": classify(elem),
                   "tag": etree.QName(elem.tag).localname})


@element.command("delete")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "svg_id", required=True)
@click.pass_context
def delete(ctx, project_path, svg_id):
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        elem = require_id(tree, svg_id)
        parent = elem.getparent()
        if parent is None:
            raise UserError(f"cannot delete root element")
        index = list(parent).index(elem)
        before_xml = etree.tostring(elem).decode()
        parent.remove(elem)
        proj.elements.pop(svg_id, None)
        record(proj.history, f"element delete --id {svg_id}",
               node_delete(parent_xpath=_xpath(parent), index=index, before_xml=before_xml))
        emit(ctx, {"deleted": svg_id})


@element.command("clear-params")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "svg_id", required=True)
@click.option("--keep-commands", is_flag=True)
@click.pass_context
def clear_params(ctx, project_path, svg_id, keep_commands):
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        elem = require_id(tree, svg_id)
        before: dict[str, str | None] = {}
        after: dict[str, str | None] = {}
        for k, v in list(elem.attrib.items()):
            if isinstance(k, str) and k.startswith(INKSTITCH_PREFIX):
                before[k] = v
                after[k] = None
                del elem.attrib[k]
        if not keep_commands:
            for child in list(elem):
                if etree.QName(child.tag).localname == "use":
                    href = child.get(qname("href", "http://www.w3.org/1999/xlink")) or child.get("href") or ""
                    if "inkstitch_" in href:
                        elem.remove(child)
        if before:
            record(proj.history, f"element clear-params --id {svg_id}",
                   attr_diff(xpath_for_id(svg_id), before, after))
        if svg_id in proj.elements:
            proj.elements[svg_id]["stitch_type"] = classify(elem)
            proj.elements[svg_id]["set_params"] = []
        emit(ctx, {"id": svg_id, "cleared": list(before.keys())})


@element.command("clear-commands")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "svg_id", required=True)
@click.pass_context
def clear_commands(ctx, project_path, svg_id):
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        elem = require_id(tree, svg_id)
        removed = []
        for child in list(elem):
            if etree.QName(child.tag).localname == "use":
                href = child.get(qname("href", "http://www.w3.org/1999/xlink")) or child.get("href") or ""
                if "inkstitch_" in href:
                    removed.append(href)
                    elem.remove(child)
        emit(ctx, {"id": svg_id, "removed": removed})


@element.command("ensure-id")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--xpath", required=True)
@click.pass_context
def ensure_id(ctx, project_path, xpath):
    with open_project(ctx, project_path, mutate=True) as (_proj, tree):
        matches = tree.getroot().xpath(xpath)
        if not matches:
            raise UserError(f"xpath matched no nodes: {xpath}")
        if len(matches) > 1:
            raise UserError(f"xpath matched {len(matches)} nodes; need a unique selector")
        elem = matches[0]
        if elem.get("id"):
            emit(ctx, {"id": elem.get("id"), "created": False})
            return
        new_id = f"el_{secrets.token_hex(4)}"
        elem.set("id", new_id)
        emit(ctx, {"id": new_id, "created": True})


def _xpath(elem) -> str:
    """Best-effort xpath to a node (used as a coarse pointer in history)."""
    if elem.get("id"):
        return f"//*[@id='{elem.get('id')}']"
    return etree.ElementTree(elem).getpath(elem)
