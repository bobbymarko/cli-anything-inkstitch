"""`params` command group — the core digitization surface."""

from __future__ import annotations

import json
import os
from pathlib import Path

import click

from cli_anything_inkstitch.commands._helpers import (
    open_project,
    record,
    require_id,
    xpath_for_id,
)
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.history import attr_diff, multi_patch
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.schema.cache import load_schema, schema_warning
from cli_anything_inkstitch.schema.validate import (RIPPLE_SKIP_PARAMS, range_warnings,
                                                    ripple_skip_warning, validate_geometry,
                                                    validate_param)
from cli_anything_inkstitch.svg.attrs import (
    INKSTITCH_PREFIX,
    del_inkstitch,
    get_inkstitch,
    qname,
    set_inkstitch,
)
from cli_anything_inkstitch.svg.elements import _beaned, classify, set_params_on


@click.group("params")
def params():
    """Set, get, copy stitch params on SVG elements."""


SET_CONTEXT = {"ignore_unknown_options": True, "allow_extra_args": True}


# Stitch types -> the (attr_name, attr_value) that "marks" the type.
# Mirrors STITCH_TYPES[*]['defining_attribute'] in schema/bootstrap.py.
def _defining(stitch_type: str, schema: dict) -> tuple[str, str] | None:
    st = schema["stitch_types"].get(stitch_type)
    if not st:
        return None
    da = st.get("defining_attribute")
    if not da:
        return None
    return da["name"], da["value"]


def _strip_competing_definers(elem, target: str, schema: dict) -> dict[str, str | None]:
    """Remove other stitch types' defining attributes so element classifies as `target`.

    Returns the before-map (qname -> old value) for history.
    """
    keep = _defining(target, schema)
    keep_name = keep[0] if keep else None
    before: dict[str, str | None] = {}
    for st_name, st in schema["stitch_types"].items():
        da = st.get("defining_attribute")
        if not da:
            continue
        if da["name"] == keep_name:
            continue
        # only strip if value matches (don't accidentally remove a shared key)
        existing = get_inkstitch(elem, da["name"])
        if existing == da["value"]:
            before[qname(da["name"])] = existing
            del_inkstitch(elem, da["name"])
    # Pre-v4 definers this CLI used to write. The engine reads neither on a
    # current document, but lib/update.py converts them on an older one
    # (_update_to_four: auto_fill False -> fill_method legacy_fill, overriding
    # any fill_method; _update_to_one/_update_to_two: manual_stitch True ->
    # stroke_method manual_stitch), and classify() still honours them — so a
    # left-over one would pin the element to its old type.
    for name, value in (("auto_fill", "False"), ("manual_stitch", "True"),
                        # P1-37: a stroke_method no engine version knows
                        ("stroke_method", "bean_stitch")):
        if name == keep_name:
            continue
        existing = get_inkstitch(elem, name)
        if existing is not None and existing.strip().lower() == value.lower():
            before.setdefault(qname(name), existing)
            del_inkstitch(elem, name)
    return before


def _apply_params_to_element(elem, stitch_type, extra, schema, force):
    """Apply --stitch-type/params to one element; returns (before, after).

    Raises UserError on validation failure without mutating the element
    beyond what already validated (defining-attr and each param write happen
    only after their own validation).
    """
    effective = stitch_type or classify(elem)
    st_schema = schema["stitch_types"].get(effective)
    if not st_schema:
        raise UserError(f"unknown stitch type: {effective}")

    if stitch_type and not force:
        issues = validate_geometry(stitch_type, schema, elem)
        if issues:
            raise UserError("; ".join(issues) + " (use --force to override)")

    # validate every param BEFORE writing anything, so a failing element is
    # left untouched (matters in bulk mode where we continue past failures)
    normalized_params = {
        raw_name.replace("-", "_"):
            validate_param(st_schema, raw_name.replace("-", "_"), raw_value)
        for raw_name, raw_value in extra.items()
    }

    before: dict[str, str | None] = {}
    after: dict[str, str | None] = {}

    if stitch_type:
        before.update(_strip_competing_definers(elem, stitch_type, schema))
        da = _defining(stitch_type, schema)
        if da:
            key = qname(da[0])
            old = elem.get(key)
            # a bean stroke already beaned keeps its own repeats ("2", "1 2")
            keep = da[0] == "bean_stitch_repeats" and _beaned(elem)
            if old != da[1] and not keep:
                before.setdefault(key, old)
                after[key] = da[1]
                elem.set(key, da[1])

    for attr_local, normalized in normalized_params.items():
        key = qname(attr_local)
        old = elem.get(key)
        if old != normalized:
            before.setdefault(key, old)
            after[key] = normalized
            elem.set(key, normalized)

    return before, after


def _capability_warning(changed: dict) -> str | None:
    """Measured per-binary verdict: warn when a fill_method just written
    provably has no effect on the installed engine (schema/probe.py)."""
    try:
        from cli_anything_inkstitch.schema.probe import get_cached
        probe = get_cached()
        method = changed.get("fill_method")
        if probe and method in probe.get("no_effect", []):
            return (
                f"fill_method='{method}' has no effect on the installed "
                f"Ink/Stitch ({probe.get('binary_version')}) — it stitches "
                "as plain auto fill (measured; the option comes from newer "
                "engine source)")
    except Exception:  # noqa: BLE001 — advisory only
        pass
    return None


@params.command("set", context_settings=SET_CONTEXT)
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "svg_id", default=None)
@click.option("--ids", "ids_csv", default=None,
              help="Comma-separated element ids: apply the same assignments "
                   "to every one, recorded as ONE undoable history entry.")
@click.option("--stitch-type", "stitch_type", default=None,
              help="Optional stitch type to assign (validates geometry).")
@click.option("--force", is_flag=True, help="Skip geometry-compatibility check.")
@click.option("--refresh-schema", is_flag=True,
              help="Re-extract the schema from inkstitch source before loading.")
@click.pass_context
def set_cmd(ctx, project_path, svg_id, ids_csv, stitch_type, force, refresh_schema):
    """Set --stitch-type and any --<param>=<value> on element(s).

    Bulk mode (--ids a,b,c) applies the same assignments to every element in
    one process and one history entry (undo reverts the whole batch);
    per-element validation failures are reported in the payload without
    aborting the rest.
    """
    from cli_anything_inkstitch.binary import installed_version
    binary_version = installed_version(ctx.obj.get("binary_override") if ctx.obj else None)
    schema = load_schema(refresh=refresh_schema, prefer_version=binary_version)
    extra = _parse_extra_kv_args(ctx.args)

    if stitch_type is None and not extra:
        raise UserError("nothing to set: pass --stitch-type and/or one or more --<param>=<value>")
    if bool(svg_id) == bool(ids_csv):
        raise UserError("pass exactly one of --id or --ids")
    ids = [svg_id] if svg_id else [s.strip() for s in ids_csv.split(",") if s.strip()]
    bulk = ids_csv is not None

    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        patches = []
        applied = []
        errors = []
        changed_union: dict[str, str] = {}
        unusual: list[dict] = []
        for one_id in ids:
            try:
                elem = require_id(tree, one_id)
                before, after = _apply_params_to_element(
                    elem, stitch_type, extra, schema, force)
            except UserError as exc:
                if not bulk:
                    raise
                errors.append({"id": one_id, "error": str(exc)})
                continue
            if not after:
                applied.append({"id": one_id, "no_op": True})
                continue
            patches.append(attr_diff(xpath_for_id(one_id), before, after))
            proj.elements.setdefault(one_id, {})
            proj.elements[one_id]["stitch_type"] = classify(elem)
            proj.elements[one_id]["set_params"] = set_params_on(elem)
            changed = {k.replace(INKSTITCH_PREFIX, ""): v for k, v in after.items()}
            changed_union.update(changed)
            st_now = schema["stitch_types"].get(classify(elem)) or {}
            for pname, pval in changed.items():
                for msg in range_warnings(st_now, pname, pval):
                    unusual.append({"id": one_id, "param": pname, "value": pval,
                                    "message": msg})
            if classify(elem) == "ripple_stitch" and set(changed) & set(RIPPLE_SKIP_PARAMS):
                attrs = {k.replace(INKSTITCH_PREFIX, ""): v for k, v in elem.attrib.items()
                         if k.startswith(INKSTITCH_PREFIX)}
                if (msg := ripple_skip_warning(attrs)):
                    unusual.append({"id": one_id, "param": "skip_start",
                                    "value": attrs.get("skip_start", "0"), "message": msg})
            applied.append({"id": one_id, "stitch_type": classify(elem),
                            "changed": changed})

        if patches:
            if bulk:
                record(proj.history, f"params set --ids {','.join(ids)}",
                       multi_patch(patches))
            else:
                record(proj.history, f"params set --id {ids[0]}", patches[0])

        if not bulk:
            result = applied[0] if applied else {"id": ids[0], "no_op": True}
            payload = dict(result)
        else:
            payload = {
                "ids": ids,
                "applied": applied,
                "errors": errors,
                "history_entries": 1 if patches else 0,
            }
        if (w := schema_warning(schema, binary_version)):
            payload["schema_warning"] = w
        if (cw := _capability_warning(changed_union)):
            payload["capability_warning"] = cw
        if unusual:
            # legal-but-unusual: written, but flagged (schema/validate.py
            # range_warnings). Values the engine would clamp never get here.
            payload["range_warnings"] = unusual
        emit(ctx, payload)


@params.command("unset")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "svg_id", required=True)
@click.option("--param", "names", multiple=True, required=True)
@click.pass_context
def unset(ctx, project_path, svg_id, names):
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        elem = require_id(tree, svg_id)
        before: dict[str, str | None] = {}
        after: dict[str, str | None] = {}
        for name in names:
            local = name.replace("-", "_")
            key = qname(local)
            if key in elem.attrib:
                before[key] = elem.attrib[key]
                after[key] = None
                del elem.attrib[key]
        if before:
            record(proj.history, f"params unset --id {svg_id} {' '.join('--param ' + n for n in names)}",
                   attr_diff(xpath_for_id(svg_id), before, after))
        proj.elements.setdefault(svg_id, {})
        proj.elements[svg_id]["stitch_type"] = classify(elem)
        proj.elements[svg_id]["set_params"] = set_params_on(elem)
        emit(ctx, {"id": svg_id, "unset": [n for n in names]})


@params.command("get")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "svg_id", required=True)
@click.option("--param", "name", default=None)
@click.option("--refresh-schema", is_flag=True,
              help="Re-extract the schema from inkstitch source before loading.")
@click.pass_context
def get_cmd(ctx, project_path, svg_id, name, refresh_schema):
    schema = load_schema(refresh=refresh_schema)
    with open_project(ctx, project_path) as (_proj, tree):
        elem = require_id(tree, svg_id)
        st_name = classify(elem)
        st_schema = schema["stitch_types"].get(st_name) or {"params": {}}
        result = {"id": svg_id, "stitch_type": st_name, "params": {}}
        names = [name] if name else list(st_schema["params"].keys()) + sorted(set(set_params_on(elem)) - set(st_schema["params"].keys()))
        for n in names:
            local = n.replace("-", "_")
            spec = st_schema["params"].get(local, {})
            raw = elem.get(qname(local))
            value = _coerce_for_display(raw, spec) if raw is not None else spec.get("default")
            result["params"][local] = {
                "value": value,
                "default": spec.get("default"),
                "type": spec.get("type", "string"),
                "unit": spec.get("unit"),
                "is_default": raw is None,
                "set": raw is not None,
            }
        emit(ctx, result)


@params.command("copy")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--from", "src_id", required=True)
@click.option("--to", "dst_ids", required=True, multiple=True)
@click.option("--only", default=None, help="Comma-separated list of params to copy.")
@click.option("--except", "excluded", default=None, help="Comma-separated list to skip.")
@click.pass_context
def copy_cmd(ctx, project_path, src_id, dst_ids, only, excluded):
    only_set = set((only or "").split(",")) - {""}
    except_set = set((excluded or "").split(",")) - {""}
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        src = require_id(tree, src_id)
        src_attrs = {k: v for k, v in src.attrib.items()
                     if isinstance(k, str) and k.startswith(INKSTITCH_PREFIX)}
        if only_set:
            src_attrs = {k: v for k, v in src_attrs.items()
                         if k.replace(INKSTITCH_PREFIX, "") in only_set}
        if except_set:
            src_attrs = {k: v for k, v in src_attrs.items()
                         if k.replace(INKSTITCH_PREFIX, "") not in except_set}
        results = []
        for dst_id in dst_ids:
            dst = require_id(tree, dst_id)
            before, after = {}, {}
            for k, v in src_attrs.items():
                old = dst.get(k)
                if old != v:
                    before[k] = old
                    after[k] = v
                    dst.set(k, v)
            if after:
                record(proj.history, f"params copy --from {src_id} --to {dst_id}",
                       attr_diff(xpath_for_id(dst_id), before, after))
            results.append({"id": dst_id, "applied": list(after.keys())})
        emit(ctx, {"from": src_id, "to": results})


@params.command("apply-preset")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "svg_id", required=True)
@click.option("--preset", required=True)
@click.option("--refresh-schema", is_flag=True,
              help="Re-extract the schema from inkstitch source before loading.")
@click.pass_context
def apply_preset(ctx, project_path, svg_id, preset, refresh_schema):
    """Apply a saved or built-in preset. `--preset cap` picks the built-in cap
    preset for the project's cap style (document set-context --cap-style) and
    the element's kind (satin or tatami fill)."""
    schema = load_schema(refresh=refresh_schema)
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        elem = require_id(tree, svg_id)
        if preset == "cap":
            preset = _cap_preset_name(proj, classify(elem))
        pf = _preset_path(preset)
        if not pf.exists():
            raise UserError(f"preset not found: {preset} (looked in {_preset_dir()} "
                            f"and the built-in presets)")
        data = json.loads(pf.read_text())
        stitch_type = data.get("stitch_type") or classify(elem)
        st_schema = schema["stitch_types"].get(stitch_type)
        if not st_schema:
            raise UserError(f"preset references unknown stitch type: {stitch_type}")
        before: dict[str, str | None] = {}
        after: dict[str, str | None] = {}
        before.update(_strip_competing_definers(elem, stitch_type, schema))
        da = _defining(stitch_type, schema)
        if da:
            key = qname(da[0])
            old = elem.get(key)
            # a bean stroke already beaned keeps its own repeats ("2", "1 2")
            keep = da[0] == "bean_stitch_repeats" and _beaned(elem)
            if old != da[1] and not keep:
                before.setdefault(key, old)
                after[key] = da[1]
                elem.set(key, da[1])
        for k, v in data.get("params", {}).items():
            normalized = validate_param(st_schema, k, v)
            key = qname(k)
            old = elem.get(key)
            if old != normalized:
                before.setdefault(key, old)
                after[key] = normalized
                elem.set(key, normalized)
        if after:
            record(proj.history, f"params apply-preset --id {svg_id} --preset {preset}",
                   attr_diff(xpath_for_id(svg_id), before, after))
        emit(ctx, {"id": svg_id, "preset": preset, "applied": list(after.keys())})


@params.command("save-preset")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "svg_id", required=True)
@click.option("--preset", required=True)
@click.pass_context
def save_preset(ctx, project_path, svg_id, preset):
    with open_project(ctx, project_path) as (_proj, tree):
        elem = require_id(tree, svg_id)
        st_name = classify(elem)
        params_dict = {}
        for local, value in [(k.replace(INKSTITCH_PREFIX, ""), v) for k, v in elem.attrib.items()
                              if isinstance(k, str) and k.startswith(INKSTITCH_PREFIX)]:
            params_dict[local] = value
        pf = _preset_path(preset)
        pf.parent.mkdir(parents=True, exist_ok=True)
        pf.write_text(json.dumps({
            "name": preset,
            "stitch_type": st_name,
            "params": params_dict,
        }, indent=2))
        emit(ctx, {"preset": preset, "path": str(pf), "stitch_type": st_name,
                   "param_count": len(params_dict)})


@params.command("list-presets")
@click.pass_context
def list_presets(ctx):
    d = _preset_dir()
    presets = []
    seen = set()
    for folder, builtin in ((d, False), (BUILTIN_PRESET_DIR, True)):
        if not folder.exists():
            continue
        for p in sorted(folder.glob("*.json")):
            if p.stem in seen:          # a user preset shadows the built-in one
                continue
            seen.add(p.stem)
            try:
                data = json.loads(p.read_text())
                presets.append({
                    "name": p.stem,
                    "stitch_type": data.get("stitch_type"),
                    "param_count": len(data.get("params", {})),
                    "builtin": builtin,
                })
            except json.JSONDecodeError:
                presets.append({"name": p.stem, "error": "invalid_json", "builtin": builtin})
    emit(ctx, {"presets": presets, "directory": str(d),
               "builtin_directory": str(BUILTIN_PRESET_DIR)})


# ---- P6-4: named styles (embroidery/styles.py) ----

def _style_targets(tree, ids_csv):
    from cli_anything_inkstitch.commands._helpers import require_ids
    from cli_anything_inkstitch.svg.document import all_addressable_elements
    if ids_csv:
        ids = [s.strip() for s in ids_csv.split(",") if s.strip()]
        require_ids(tree, ids)
        return [require_id(tree, i) for i in ids]
    return [e for e in all_addressable_elements(tree) if e.get("id")]


@params.command("save-style")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--name", required=True, help="Style name (saved as its slug).")
@click.option("--ids", "ids_csv", default=None,
              help="Comma-separated element ids to learn from (default: every element).")
@click.option("--skip", default=None,
              help="Comma-separated params never to capture (e.g. angle,ties).")
@click.option("--description", default=None)
@click.option("--brand", default=None, help="Link the style to a brand profile (by name).")
@click.option("--force", is_flag=True, help="Replace a style of the same name.")
@click.pass_context
def save_style(ctx, project_path, name, ids_csv, skip, description, brand, force):
    """Save the design's look as a named style (P6-4).

    Per stitch type, keeps the params that every element of that type sets
    to the same value; a param that differs between elements (a fill angle,
    a start point) is shape-specific and is listed under `varies` instead.
    Type-defining attributes are never captured, so the style never
    re-types an element. Apply with `params apply-style`.
    """
    from cli_anything_inkstitch.embroidery import styles as sty
    schema = load_schema()
    skip_set = {s.strip() for s in (skip or "").split(",") if s.strip()}
    with open_project(ctx, project_path) as (_proj, tree):
        if tree is None:
            raise UserError("project has no SVG attached; use `document open --svg <path>`")
        captured, varies = sty.capture(_style_targets(tree, ids_csv), schema, skip_set)
    if not captured:
        raise UserError("no params to save: no element sets a param that its whole "
                        "stitch type shares" + (f" ({len(varies)} vary)" if varies else ""))
    data = {"name": name}
    if description:
        data["description"] = description
    if brand:
        from cli_anything_inkstitch.embroidery import brand as br
        try:
            data["brand"] = br.load(brand)["name"]
        except FileNotFoundError as e:
            raise UserError(f"brand not found: {brand}") from e
    data["stitch_types"] = captured
    path = sty.save(data, schema, force=force)
    emit(ctx, {"style": name, "path": str(path), "stitch_types": captured,
               "varies": varies},
         human=f"saved style {name!r}: " + ", ".join(
             f"{st} ({len(p)} params)" for st, p in captured.items())
         + (f"; {len(varies)} param(s) vary and were left out" if varies else ""))


@params.command("apply-style")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--style", "style_name", required=True, help="Style name or path to a .json.")
@click.option("--ids", "ids_csv", default=None,
              help="Comma-separated element ids (default: every element).")
@click.option("--dry-run", is_flag=True, help="Report the changes without writing them.")
@click.option("--refresh-schema", is_flag=True,
              help="Re-extract the schema from inkstitch source before loading.")
@click.pass_context
def apply_style(ctx, project_path, style_name, ids_csv, dry_run, refresh_schema):
    """Apply a named style to a design: each element gets its own stitch
    type's params from the style and keeps its type (P6-4). Elements of a
    type the style does not cover are left alone and listed. One history
    entry; undo reverts all of it."""
    from cli_anything_inkstitch.embroidery import styles as sty
    schema = load_schema(refresh=refresh_schema)
    data, path = sty.load(style_name)
    by_type = sty.resolve(data, schema)
    with open_project(ctx, project_path, mutate=not dry_run) as (proj, tree):
        if tree is None:
            raise UserError("project has no SVG attached; use `document open --svg <path>`")
        patches, changed, untouched = [], [], {}
        for elem in _style_targets(tree, ids_csv):
            st = sty.style_type(classify(elem))
            params_for = by_type.get(st)
            if not params_for:
                untouched.setdefault(st, []).append(elem.get("id"))
                continue
            before, after = {}, {}
            for k, v in params_for.items():
                key = qname(k)
                if elem.get(key) != v:
                    before[key], after[key] = elem.get(key), v
                    if not dry_run:
                        elem.set(key, v)
            if after:
                sid = elem.get("id")
                changed.append({"id": sid, "stitch_type": st,
                                "params": {k.replace(INKSTITCH_PREFIX, ""): v
                                           for k, v in after.items()}})
                if not dry_run:
                    patches.append(attr_diff(xpath_for_id(sid), before, after))
                    proj.elements.setdefault(sid, {})["set_params"] = set_params_on(elem)
        if patches:
            record(proj.history, f"params apply-style --style {data.get('name', style_name)}",
                   multi_patch(patches))
    payload = {"style": data.get("name", style_name), "path": str(path), "dry_run": dry_run,
               "changed": changed, "untouched": untouched}
    if (w := schema_warning(schema)):
        payload["schema_warning"] = w
    emit(ctx, payload, human=(
        f"{'would change' if dry_run else 'changed'} {len(changed)} element(s) to style "
        f"{payload['style']!r}" + (f"; untouched types: {', '.join(sorted(untouched))}"
                                   if untouched else "")))


@params.command("list-styles")
@click.option("--brand", default=None, help="Only styles linked to this brand.")
@click.pass_context
def list_styles(ctx, brand):
    from cli_anything_inkstitch.embroidery import styles as sty
    rows = sty.list_styles(brand)
    emit(ctx, {"styles": rows, "directory": str(sty.styles_dir()),
               "builtin_directory": str(sty.BUILTIN_STYLE_DIR)},
         human="\n".join(f"{r['name']}{' (built-in)' if r.get('builtin') else ''}: "
                         f"{', '.join(r.get('stitch_types') or [])}" for r in rows)
         or "no styles")


@params.command("show-style")
@click.option("--style", "style_name", required=True)
@click.pass_context
def show_style(ctx, style_name):
    """A style with its preset references expanded into params."""
    from cli_anything_inkstitch.embroidery import styles as sty
    data, path = sty.load(style_name)
    emit(ctx, {**data, "path": str(path), "resolved": sty.resolve(data, load_schema())})


@params.command("delete-style")
@click.option("--style", "style_name", required=True)
@click.pass_context
def delete_style(ctx, style_name):
    """Delete a user style (built-in styles cannot be deleted)."""
    from cli_anything_inkstitch.embroidery import styles as sty
    p = sty.styles_dir() / f"{sty.slug(style_name)}.json"
    if not p.exists():
        raise UserError(f"no user style {style_name!r} in {sty.styles_dir()}")
    p.unlink()
    emit(ctx, {"deleted": style_name, "path": str(p)})


@params.command("auto-spacing")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", "ids_csv", default=None,
              help="Comma-separated satin ids (default: every satin column).")
@click.option("--thread-weight", type=click.Choice(["30", "40", "60", "100"]), default="40",
              show_default=True, help="Thread weight; heavier thread opens the spacing.")
@click.option("--percent", type=click.FloatRange(50, 200), default=100.0, show_default=True,
              help="Scale every result (over 100 opens, under 100 closes).")
@click.option("--overwrite", is_flag=True,
              help="Also replace a zigzag_spacing_mm the element already sets.")
@click.option("--dry-run", is_flag=True, help="Report the spacings without writing them.")
@click.pass_context
def auto_spacing(ctx, project_path, ids_csv, thread_weight, percent, overwrite, dry_run):
    """Set each satin's zigzag spacing from its column width (P4-1).

    Narrow columns open (fewer penetrations in a thin strip of fabric), wide
    ones close (long stitches cover less), standard widths keep the engine's
    0.4 mm. One value per element: the engine reads a single spacing per
    satin (satin_column.py SatinColumn.zigzag_spacing). Rules and sources:
    embroidery/spacing.py. One history entry; undo reverts all of it.
    """
    from cli_anything_inkstitch.artifact.gate import split_length_mm
    from cli_anything_inkstitch.embroidery import spacing as sp

    satins, scale, wanted = _satins(ctx, project_path, ids_csv)
    plan, skipped = [], []
    for sid in wanted:
        obj = satins.get(sid)
        if obj is None:
            skipped.append({"id": sid, "reason": "not a satin column"})
            continue
        measured = _satin_widths(obj, scale)
        if measured is None:
            skipped.append({"id": sid, "reason": "needs two rails"})
            continue
        w, inner = measured
        old = (obj.get("params") or {}).get("zigzag_spacing_mm")
        # a split satin's stitches are no longer than its split length
        # (gate.split_length_mm, satin_column.py max_stitch_length_px): judge
        # how wide it sews, as check_satin does since P2-8
        split = split_length_mm(obj)
        sewn = min(w, split) if split else w
        new = sp.spacing_for(sewn, thread_weight=int(thread_weight), percent=percent)
        entry = {"id": sid, "width_mm": round(w, 2),
                 "width_range_mm": [round(inner[0], 2), round(inner[-1], 2)],
                 "band": sp.band(sewn), "old": old, "new": f"{new:g}"}
        if split:
            entry["split_mm"] = split
        if not split and sp.band(inner[0]) != sp.band(inner[-1]):
            # one value per element: a column that crosses bands gets its
            # median's; splitting it is the way to give each part its own
            entry["crosses_bands"] = sorted({sp.band(inner[0]), sp.band(inner[-1])})
        if old not in (None, "") and not overwrite:
            entry["skipped"] = "sets zigzag_spacing_mm already (pass --overwrite)"
        plan.append(entry)

    def _same(old, new):
        # unset reads as the engine default (satin_column.py zigzag_spacing);
        # writing 0.4 there would change nothing the engine sews
        try:
            return float(old if old not in (None, "") else sp.ENGINE_DEFAULT_MM) == float(new)
        except ValueError:
            return False
    changes = [e for e in plan if "skipped" not in e and not _same(e["old"], e["new"])]
    for e in plan:
        e["changed"] = e in changes
    if not dry_run and changes:
        _write_params(ctx, project_path,
                      {e["id"]: {"zigzag_spacing_mm": e["new"]} for e in changes},
                      f"params auto-spacing --thread-weight {thread_weight} --percent {percent:g}")
    emit(ctx, {"dry_run": dry_run, "thread_weight": int(thread_weight), "percent": percent,
               "changed": len(changes), "elements": plan, "skipped": skipped})


from cli_anything_inkstitch.embroidery.spacing import AUTO_SPLIT_MAX_MM  # noqa: E402  (P4-2)


@params.command("auto-split")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", "ids_csv", default=None,
              help="Comma-separated satin ids (default: every satin column).")
@click.option("--max-mm", type=click.FloatRange(1.0, 12.0), default=AUTO_SPLIT_MAX_MM,
              show_default=True,
              help="Split stitches longer than this (Wilcom: 7 mm keeps the satin look).")
@click.option("--method", type=click.Choice(["staggered", "random", "simple"]),
              default="staggered", show_default=True,
              help="staggered: splits shift row to row so they never line up into a "
                   "valley; random: random phase per row; simple: centred splits.")
@click.option("--staggers", type=float, default=None,
              help="staggered: rows before the pattern repeats (engine default 4; "
                   "fractions show fewer diagonals).")
@click.option("--jitter", type=click.FloatRange(0, 100), default=None,
              help="random: split length jitter, ± percent (engine default 0).")
@click.option("--overwrite", is_flag=True,
              help="Also re-split a satin that sets max_stitch_length_mm already.")
@click.option("--dry-run", is_flag=True, help="Report without writing.")
@click.pass_context
def auto_split(ctx, project_path, ids_csv, max_mm, method, staggers, jitter, overwrite,
               dry_run):
    """Split the stitches of satins wider than --max-mm (P4-2).

    Writes the engine's own split settings, read in lib/elements/satin_column.py:
    max_stitch_length_mm (SatinColumn.max_stitch_length_px: unset or 0 = no
    split), split_method (default | simple | staggered), random_split_phase and
    random_split_jitter_percent (method default), split_staggers (method
    staggered). Run auto-spacing after it: a split satin's spacing follows the
    length it sews. One history entry.
    """
    from cli_anything_inkstitch.artifact.gate import split_length_mm
    if staggers is not None and method != "staggered":
        raise UserError("--staggers applies to --method staggered")
    if jitter is not None and method != "random":
        raise UserError("--jitter applies to --method random")
    values = {"max_stitch_length_mm": f"{max_mm:g}"}
    if method == "staggered":
        values["split_method"] = "staggered"
        if staggers is not None:
            values["split_staggers"] = f"{staggers:g}"
    elif method == "random":
        # random phase is a setting of the "default" split method
        # (select_items=[('split_method', 'default')])
        values.update(split_method="default", random_split_phase="True")
        if jitter is not None:
            values["random_split_jitter_percent"] = f"{jitter:g}"
    else:
        values["split_method"] = "simple"

    schema = load_schema()
    st = schema["stitch_types"]["satin_column"]
    values = {k: validate_param(st, k, v) for k, v in values.items()}

    satins, scale, wanted = _satins(ctx, project_path, ids_csv)
    plan, skipped = [], []
    for sid in wanted:
        obj = satins.get(sid)
        if obj is None:
            skipped.append({"id": sid, "reason": "not a satin column"})
            continue
        measured = _satin_widths(obj, scale)
        if measured is None:
            skipped.append({"id": sid, "reason": "needs two rails"})
            continue
        w, inner = measured
        widest = inner[-1]
        old = split_length_mm(obj)
        entry = {"id": sid, "width_mm": round(w, 2), "widest_mm": round(widest, 2),
                 "old_split_mm": old}
        if widest <= max_mm:
            entry["split"] = False
        elif old is not None and not overwrite:
            entry["split"] = False
            entry["skipped"] = "splits already (pass --overwrite)"
        else:
            entry["split"] = True
            entry["set"] = dict(values)
            if str((obj.get("params") or {}).get("zigzag_underlay", "")).lower() == "true":
                # the zigzag underlay spans the column too (less its insets):
                # SatinColumn.zigzag_underlay_max_stitch_length splits it
                entry["set"]["zigzag_underlay_max_stitch_length_mm"] = values["max_stitch_length_mm"]
        plan.append(entry)

    changes = {e["id"]: e["set"] for e in plan if e["split"]}
    if not dry_run and changes:
        _write_params(ctx, project_path, changes,
                      f"params auto-split --max-mm {max_mm:g} --method {method}")
    payload = {"dry_run": dry_run, "max_mm": max_mm, "method": method,
               "split": len(changes), "elements": plan, "skipped": skipped}
    if (w := schema_warning(schema)):
        payload["schema_warning"] = w
    emit(ctx, payload)


@params.command("auto-short-stitch")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--ids", "ids_csv", default=None,
              help="Comma-separated satin ids (default: every satin column).")
@click.option("--overwrite", is_flag=True,
              help="Also change a satin that sets short_stitch_inset already.")
@click.option("--dry-run", is_flag=True, help="Measure and report without writing.")
@click.pass_context
def auto_short_stitch(ctx, project_path, ids_csv, overwrite, dry_run):
    """Fix crowded penetrations on the inside of tight satin curves (P4-5).

    Plans each satin alone with the engine and measures how close its stitch
    ends land along each rail. Where any land closer than 0.2 mm, the
    engine's one-level short-stitch inset (default "15") is not enough, and
    the satin gets a second level: "15 30", or "25 50" if that still leaves
    some (lib/elements/satin_column.py short_stitch_inset, applied by
    inset_short_stitches_sawtooth). Satins the default already handles are
    left alone. Rules and measurements: embroidery/short_stitch.py. Split
    satins are not measured (their split points break the rail sequence).
    One history entry.
    """
    from concurrent.futures import ThreadPoolExecutor

    from cli_anything_inkstitch.artifact.design_model import engine_snapshot
    from cli_anything_inkstitch.artifact.gate import split_length_mm
    from cli_anything_inkstitch.commands._helpers import get_project_path
    from cli_anything_inkstitch.embroidery import short_stitch as ss

    schema = load_schema()
    st = schema["stitch_types"]["satin_column"]
    candidates = [validate_param(st, "short_stitch_inset", v)
                  for v in (ss.TWO_LEVEL_INSET, ss.STRONG_INSET)]

    satins, scale, wanted = _satins(ctx, project_path, ids_csv)
    plan, skipped, todo = [], [], []
    for sid in wanted:
        obj = satins.get(sid)
        if obj is None:
            skipped.append({"id": sid, "reason": "not a satin column"})
            continue
        measured = _satin_widths(obj, scale)
        if measured is None:
            skipped.append({"id": sid, "reason": "needs two rails"})
            continue
        if split_length_mm(obj):
            skipped.append({"id": sid, "reason": "split satin (not measured)"})
            continue
        old = (obj.get("params") or {}).get("short_stitch_inset")
        entry = {"id": sid, "old": old}
        # a top-layer stitch spans the column, less at most one 50 % inset
        todo.append((entry, 0.4 * measured[1][0]))
        plan.append(entry)

    def run(job):
        entry, min_mm = job
        before = ss.measure_element(binary, path, entry["id"], scale, min_mm, None)
        entry["before"] = before
        if not before["crowded"] or (entry["old"] not in (None, "") and not overwrite):
            return
        best = None
        for value in candidates:
            after = ss.measure_element(binary, path, entry["id"], scale, min_mm, value)
            if best is None or after["crowded"] < best[1]["crowded"]:
                best = (value, after)
            if not after["crowded"]:
                break
        if best[1]["crowded"] < before["crowded"]:
            entry["new"], entry["after"] = best
            if best[1]["crowded"]:
                entry["still_crowded"] = True

    with engine_snapshot(get_project_path(ctx, project_path)) as (binary, path):
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(run, todo))

    for e in plan:
        if e["before"]["crowded"] and "new" not in e:
            e["skipped"] = ("sets short_stitch_inset already (pass --overwrite)"
                            if e["old"] not in (None, "") and not overwrite
                            else "no inset tried clears it")
    changes = {e["id"]: {"short_stitch_inset": e["new"]} for e in plan if "new" in e}
    for e in plan:
        e["changed"] = e["id"] in changes
    if not dry_run and changes:
        _write_params(ctx, project_path, changes, "params auto-short-stitch")
    payload = {"dry_run": dry_run, "crowded_below_mm": ss.CROWDED_MM,
               "changed": len(changes), "elements": plan, "skipped": skipped}
    if (w := schema_warning(schema)):
        payload["schema_warning"] = w
    emit(ctx, payload)


def _satins(ctx, project_path, ids_csv):
    """(satin objects by id, mm per user unit, ids asked for) from the design."""
    from cli_anything_inkstitch.artifact.design_model import read_design
    from cli_anything_inkstitch.artifact.gate import mm_per_unit
    from cli_anything_inkstitch.commands._helpers import get_project_path
    design = read_design(get_project_path(ctx, project_path))
    scale = mm_per_unit(design.get("width"), design.get("viewBox"))
    satins = {o["id"]: o for o in design["objects"] if o["kind"] == "satin"}
    wanted = ([s.strip() for s in ids_csv.split(",") if s.strip()] if ids_csv
              else list(satins))
    return satins, scale, wanted


def _satin_widths(obj, scale):
    """(median width, sorted interior widths) in mm, or None without two rails.

    Nearest-rail distance, as artifact/gate.py check_satin measures width. The
    ends of an open column taper to ~0, so the range is judged on the interior.
    """
    from cli_anything_inkstitch.artifact.gate import flatten_path, point_to_poly_dist, sample_poly
    flat = [flatten_path(r) for r in obj.get("rails") or []]
    if len(flat) != 2 or any(len(f) < 2 for f in flat):
        return None
    widths = sorted(point_to_poly_dist(p, flat[1]) * scale for p in sample_poly(flat[0], 24))
    inner = sorted(widths[1:-1]) if len(widths) > 4 else widths
    return widths[len(widths) // 2], inner


def _write_params(ctx, project_path, by_id: dict, command: str) -> None:
    """Write {id: {param: value}} as ONE history entry (undo reverts all)."""
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        patches = []
        for sid, values in by_id.items():
            elem = require_id(tree, sid)
            before, after = {}, {}
            for name, value in values.items():
                key = qname(name)
                if elem.get(key) == value:
                    continue
                before[key], after[key] = elem.get(key), value
                elem.set(key, value)
            if after:
                patches.append(attr_diff(xpath_for_id(sid), before, after))
                proj.elements.setdefault(sid, {})["set_params"] = set_params_on(elem)
        if patches:
            record(proj.history, command, multi_patch(patches))


# ---- helpers ----

def _preset_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "cli-anything-inkstitch" / "presets"


# P3-4: presets shipped with the package (cap presets). A user preset of the
# same name in _preset_dir() wins.
BUILTIN_PRESET_DIR = Path(__file__).resolve().parent.parent / "presets"
# cap_style -> preset family: a trucker front is structured (foam + buckram)
_CAP_FAMILY = {"structured": "structured", "trucker": "structured",
               "unstructured": "unstructured", "beanie": "beanie"}
_CAP_KIND = {"satin_column": "satin", "auto_fill": "fill"}


def _preset_path(name: str) -> Path:
    user = _preset_dir() / f"{name}.json"
    if user.exists():
        return user
    builtin = BUILTIN_PRESET_DIR / f"{name}.json"
    return builtin if builtin.exists() else user


def _cap_preset_name(proj, stitch_type: str) -> str:
    style = ((proj.session.get("context") or {}).get("cap_style"))
    if not style:
        raise UserError("--preset cap needs the cap style: "
                        "document set-context --cap-style structured|unstructured|trucker|beanie")
    from cli_anything_inkstitch.schema.probe import fill_method_aliases
    # tatami_fill is 3.3.0's name for the default fill (probe.py)
    kind = _CAP_KIND.get(stitch_type) or ("fill" if stitch_type in fill_method_aliases() else None)
    if kind is None:
        raise UserError(f"no cap preset for stitch type {stitch_type} "
                        f"(cap presets cover satin_column and auto_fill)")
    return f"cap-{_CAP_FAMILY[style]}-{kind}"


def _coerce_for_display(raw: str, spec: dict):
    t = spec.get("type")
    if t == "boolean":
        return raw.lower() in ("true", "1", "yes")
    if t == "int":
        try:
            return int(raw)
        except ValueError:
            return raw
    if t == "float":
        try:
            return float(raw)
        except ValueError:
            return raw
    return raw


def _parse_extra_kv_args(args: list[str]) -> dict[str, str]:
    """Parse Click's leftover args of the form `--name value` or `--name=value`."""
    out: dict[str, str] = {}
    i = 0
    while i < len(args):
        a = args[i]
        if not a.startswith("--"):
            raise UserError(f"unexpected positional arg: {a}")
        if "=" in a:
            k, v = a[2:].split("=", 1)
            out[k] = v
            i += 1
        else:
            k = a[2:]
            if i + 1 >= len(args):
                raise UserError(f"missing value for --{k}")
            out[k] = args[i + 1]
            i += 2
    return out
