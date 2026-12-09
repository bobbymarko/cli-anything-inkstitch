"""`export` command group."""

from __future__ import annotations

from pathlib import Path

import click

from cli_anything_inkstitch.binary import require, run_extension_full
from cli_anything_inkstitch.commands._helpers import open_project, require_ids
from cli_anything_inkstitch.engine_output import check_machine_file, check_zip
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.project import require_absolute


@click.group("export")
def export():
    """Export to machine embroidery formats."""


@export.command("formats")
@click.pass_context
def formats(ctx):
    """List supported export formats (introspected from pyembroidery)."""
    try:
        from pyembroidery.PyEmbroidery import supported_formats
        rows = []
        for f in supported_formats():
            rows.append({
                "extension": f.get("extension"),
                "description": f.get("description", ""),
                "writer": "writer" in f,
                "reader": "reader" in f,
            })
        emit(ctx, {"formats": rows})
    except Exception as e:  # noqa: BLE001
        emit(ctx, {"formats": [], "error": str(e)})


@export.command("file")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--format", "fmt", required=True)
@click.option("--out", required=True, type=click.Path())
@click.option("--id", "ids", multiple=True)
@click.option("--require-gate", is_flag=True,
              help="Run the engine-stitch gate first and refuse to export if it "
                   "reports errors (e.g. a satin column sewn in two passes).")
@click.pass_context
def file_cmd(ctx, project_path, fmt, out, ids, require_gate):
    out = require_absolute(out, "out")
    if require_gate:
        from cli_anything_inkstitch.artifact.gate import require_gate as _require
        from cli_anything_inkstitch.commands._helpers import get_project_path
        _require(get_project_path(ctx, project_path),
                 engine_binary=ctx.obj.get("binary_override"))
    with open_project(ctx, project_path) as (proj, _tree):
        require_ids(_tree, ids)
        binary = require(ctx.obj.get("binary_override"), proj.session)
        stdout, stderr = run_extension_full(binary, "output", proj.svg_path,
                                            args={"format": fmt}, ids=list(ids),
                                            capture_stdout=True)
        # exit 0 proves nothing: an empty design exits 0 with no output
        # (engine_output.py). Check before writing, so no bad file is left behind.
        stitches = check_machine_file(stdout, fmt, stderr)
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_bytes(stdout)
        result = {"out": out, "format": fmt, "bytes": len(stdout)}
        if stitches is not None:
            result["stitches"] = stitches     # decoded from the file just written
        emit(ctx, result)


@export.command("zip")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--formats", "fmts", required=True, help="Comma-separated formats.")
@click.option("--out", required=True, type=click.Path())
@click.option("--png-realistic", is_flag=True)
@click.option("--svg", "include_svg", is_flag=True)
@click.option("--threadlist", is_flag=True)
@click.option("--x-repeats", "x_repeats", type=int, default=1)
@click.option("--y-spacing-mm", "y_spacing_mm", type=float, default=0.0)
@click.pass_context
def zip_cmd(ctx, project_path, fmts, out, png_realistic, include_svg, threadlist, x_repeats, y_spacing_mm):
    out = require_absolute(out, "out")
    args = {f"format-{f.strip()}": "true" for f in fmts.split(",") if f.strip()}
    if png_realistic:
        args["format-png"] = "true"
    if include_svg:
        args["format-svg"] = "true"
    if threadlist:
        args["format-threadlist"] = "true"
    args["x-repeats"] = str(x_repeats)
    args["y-spacing"] = str(y_spacing_mm)
    with open_project(ctx, project_path) as (proj, _tree):
        binary = require(ctx.obj.get("binary_override"), proj.session)
        stdout, stderr = run_extension_full(binary, "zip", proj.svg_path, args=args,
                                            capture_stdout=True)
        # an empty design makes the engine echo the input SVG (exit 0); no
        # formats makes an empty zip -- check the archive holds what was asked
        requested = [k[len("format-"):] for k, v in args.items()
                     if k.startswith("format-") and v == "true"]
        files = check_zip(stdout, requested, stderr)
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_bytes(stdout)
        emit(ctx, {"out": out, "formats": list(args.keys()), "bytes": len(stdout),
                   "files": files})
