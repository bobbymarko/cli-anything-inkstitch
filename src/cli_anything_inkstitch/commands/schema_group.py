"""`schema` command group — introspect param schema."""

from __future__ import annotations

import click

from cli_anything_inkstitch.binary import installed_version
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.schema.cache import load_schema, schema_warning


def _binary_version(ctx) -> str | None:
    return installed_version(ctx.obj.get("binary_override") if ctx.obj else None)


@click.group("schema")
def schema_group():
    """Introspect the inkstitch param schema."""


@schema_group.command("list-stitch-types")
@click.option("--refresh-schema", is_flag=True)
@click.pass_context
def list_stitch_types(ctx, refresh_schema):
    bv = _binary_version(ctx)
    schema = load_schema(refresh=refresh_schema, prefer_version=bv)
    types = []
    for name, st in schema["stitch_types"].items():
        types.append({
            "name": name,
            "defining_attribute": st.get("defining_attribute"),
            "geometry_requirements": st.get("geometry_requirements", []),
            "param_count": len(st.get("params", {})),
        })
    payload = {"stitch_types": types}
    if (w := schema_warning(schema, bv)):
        payload["schema_warning"] = w
    emit(ctx, payload)


@schema_group.command("get-stitch-type")
@click.option("--type", "stitch_type", required=True)
@click.option("--refresh-schema", is_flag=True)
@click.pass_context
def get_stitch_type(ctx, stitch_type, refresh_schema):
    bv = _binary_version(ctx)
    schema = load_schema(refresh=refresh_schema, prefer_version=bv)
    st = schema["stitch_types"].get(stitch_type)
    if not st:
        raise UserError(f"unknown stitch type: {stitch_type}")
    payload = {"stitch_type": stitch_type, **st}
    if (w := schema_warning(schema, bv)):
        payload["schema_warning"] = w
    emit(ctx, payload)


@schema_group.command("get-extension")
@click.option("--extension", "ext_name", required=True)
@click.option("--refresh-schema", is_flag=True,
              help="Re-extract the schema from inkstitch source before loading.")
@click.pass_context
def get_extension(ctx, ext_name, refresh_schema):
    schema = load_schema(refresh=refresh_schema)
    ext = schema.get("extensions", {}).get(ext_name)
    if not ext:
        # bootstrap schema doesn't enumerate extensions; tell the user honestly
        raise UserError(
            f"extension schema for '{ext_name}' not in cache. "
            "v0.1 bootstrap schema does not enumerate inkstitch extensions; "
            "the install-time extractor (SPEC §3) will populate this."
        )
    emit(ctx, {"extension": ext_name, **ext})


@schema_group.command("list-commands")
@click.option("--refresh-schema", is_flag=True,
              help="Re-extract the schema from inkstitch source before loading.")
@click.pass_context
def list_commands(ctx, refresh_schema):
    schema = load_schema(refresh=refresh_schema)
    emit(ctx, {"commands": schema["commands"]})


@schema_group.command("extract")
@click.option("--source", "source", default=None,
              help="Path to inkstitch source root (defaults to sibling clone or known install paths).")
@click.option("--no-write", is_flag=True, help="Print the schema instead of writing to cache.")
@click.option("--write-clamp-table", is_flag=True,
              help="Also regenerate the packaged engine tables that the bootstrap "
                   "fallback uses: clamps (schema/engine_clamps.json) and param "
                   "types/defaults (schema/engine_params.json), and which element classes raise "
                   "each troubleshoot message (schema/engine_warnings.json).")
@click.pass_context
def extract_cmd(ctx, source, no_write, write_clamp_table):
    """Mine the full param schema from inkstitch source via AST."""
    from pathlib import Path
    from cli_anything_inkstitch.schema.extract import (
        extract_schema, find_inkstitch_source, write_cache, write_clamp_table as _write_clamps,
        write_param_table as _write_params, write_warning_owner_table as _write_warnings,
    )
    root = Path(source) if source else find_inkstitch_source()
    if root is None:
        raise UserError(
            "inkstitch source not found. Pass --source PATH or clone inkstitch as a sibling directory."
        )
    schema = extract_schema(root)
    clamp_path = _write_clamps(schema) if write_clamp_table else None
    param_path = _write_params(schema) if write_clamp_table else None
    warn_path = _write_warnings(root) if write_clamp_table else None
    if no_write:
        emit(ctx, schema)
        return
    path = write_cache(schema)
    emit(ctx, {
        "wrote": str(path),
        "inkstitch_version": schema["inkstitch_version"],
        "stitch_type_count": len(schema["stitch_types"]),
        "param_count": schema["source"]["param_count"],
        "source_root": schema["source"].get("root"),
        **({"wrote_clamp_table": str(clamp_path)} if clamp_path else {}),
        **({"wrote_param_table": str(param_path)} if param_path else {}),
        **({"wrote_warning_table": str(warn_path)} if warn_path else {}),
    })


@schema_group.command("list-machine-formats")
@click.pass_context
def list_machine_formats(ctx):
    """Live introspect via pyembroidery."""
    try:
        from pyembroidery import EmbPattern  # noqa: F401
        from pyembroidery.PyEmbroidery import supported_formats  # type: ignore
        formats = []
        for f in supported_formats():
            formats.append({
                "extension": f.get("extension"),
                "extensions": list(f.get("extensions", ())),
                "description": f.get("description", ""),
                "writer": "writer" in f,
                "reader": "reader" in f,
            })
        emit(ctx, {"machine_formats": formats})
    except Exception as e:  # noqa: BLE001
        emit(ctx, {"machine_formats": [], "error": str(e)})
