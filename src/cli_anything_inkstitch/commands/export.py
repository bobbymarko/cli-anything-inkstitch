"""`export` command group."""

from __future__ import annotations

from pathlib import Path

import click

from cli_anything_inkstitch.binary import require, run_extension_full
from cli_anything_inkstitch.commands._helpers import open_project, require_ids
from cli_anything_inkstitch.engine_output import check_machine_file, check_zip, engine_check
from cli_anything_inkstitch.errors import BinaryError, UserError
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
@click.option("--no-engine-check", "engine_check_on", flag_value=False, default=True,
              help="Skip the engine's own validation pass (troubleshoot) after "
                   "writing; saves one engine run.")
@click.pass_context
def file_cmd(ctx, project_path, fmt, out, ids, require_gate, engine_check_on):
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
        if engine_check_on:
            result["engine_check"] = _engine_check(ctx, binary, proj.svg_path, list(ids))
        emit(ctx, result)


@export.command("zip")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--formats", "fmts", required=True, help="Comma-separated formats.")
@click.option("--out", required=True, type=click.Path())
@click.option("--png-realistic", is_flag=True,
              help="Add the engine's realistic render (<name>_realistic.png). "
                   "Needs Inkscape on PATH: Ink/Stitch calls it to rasterize.")
@click.option("--svg", "include_svg", is_flag=True)
@click.option("--threadlist", is_flag=True)
@click.option("--png-simple", is_flag=True,
              help="Add the engine's simple line render (<name>_simple.png). "
                   "Needs Inkscape on PATH.")
# lib/extensions/zip.py Zip.__init__: --png-simple-line-width (mm, dest
# line_width, default 0.3; generate_output_files converts "<n>mm" to document
# units), --dpi-realistic / --dpi-simple (int, default 300 each, passed to
# generate_png). Defaults here are the engine's.
@click.option("--png-simple-line-width-mm", "png_simple_line_width_mm", type=float, default=0.3,
              help="Line width of the simple render, mm (engine default 0.3).")
@click.option("--dpi-realistic", "dpi_realistic", type=int, default=300,
              help="Resolution of the realistic render (engine default 300).")
@click.option("--dpi-simple", "dpi_simple", type=int, default=300,
              help="Resolution of the simple render (engine default 300).")
@click.option("--x-repeats", "x_repeats", type=int, default=1)
# lib/extensions/zip.py Zip.__init__ --y-repeats (int, default 1); without it
# _make_offsets lays out a single row and --y-spacing-mm does nothing (P1-25).
@click.option("--y-repeats", "y_repeats", type=int, default=1)
# Repeat spacing, mm. Defaults are the engine's own (lib/extensions/zip.py
# Zip.__init__ --x-spacing/--y-spacing default=100; _make_offsets multiplies by
# PIXELS_PER_MM). Tunable: the distance between repeated copies of the design.
@click.option("--x-spacing-mm", "x_spacing_mm", type=float, default=100.0,
              help="Horizontal distance between --x-repeats copies, mm (engine default 100).")
@click.option("--y-spacing-mm", "y_spacing_mm", type=float, default=100.0,
              help="Vertical repeat distance, mm (engine default 100).")
@click.option("--no-engine-check", "engine_check_on", flag_value=False, default=True,
              help="Skip the engine's own validation pass (troubleshoot) after "
                   "writing; saves one engine run.")
@click.pass_context
def zip_cmd(ctx, project_path, fmts, out, png_realistic, include_svg, threadlist,
            png_simple, png_simple_line_width_mm, dpi_realistic, dpi_simple, x_repeats, y_repeats,
            x_spacing_mm, y_spacing_mm, engine_check_on):
    out = require_absolute(out, "out")
    args = {f"format-{f.strip()}": "true" for f in fmts.split(",") if f.strip()}
    if png_realistic:
        # lib/extensions/zip.py Zip.__init__ reads --format-png-realistic (dest
        # png_realistic); generate_output_files writes <base>_realistic.png via
        # render_stitch_plan(realistic=True). `format-png` is pyembroidery's plain
        # PNG writer instead -- the wrong picture, and nothing said so (P1-16).
        args["format-png-realistic"] = "true"
    if png_simple:
        # Zip.__init__ --format-png-simple (dest png_simple) -> <base>_simple.png
        args["format-png-simple"] = "true"
    if png_realistic or png_simple:
        args["dpi-realistic"] = str(dpi_realistic)
        args["dpi-simple"] = str(dpi_simple)
    if png_simple:
        args["png-simple-line-width"] = str(png_simple_line_width_mm)
    if include_svg:
        args["format-svg"] = "true"
    if threadlist:
        args["format-threadlist"] = "true"
    args["x-repeats"] = str(x_repeats)
    args["y-repeats"] = str(y_repeats)
    args["x-spacing"] = str(x_spacing_mm)
    args["y-spacing"] = str(y_spacing_mm)
    with open_project(ctx, project_path) as (proj, _tree):
        binary = require(ctx.obj.get("binary_override"), proj.session)
        try:
            stdout, stderr = run_extension_full(binary, "zip", proj.svg_path, args=args,
                                                capture_stdout=True)
        except BinaryError as e:
            # png_simple.py generate_png shells out to `inkscape`; without it the
            # engine dies with inkex CommandNotFound at the end of a long
            # traceback that BinaryError's message truncates away.
            if (png_realistic or png_simple) and "CommandNotFound" in (e.stderr or ""):
                flag = "--png-realistic" if png_realistic else "--png-simple"
                raise UserError(f"{flag} needs Inkscape on PATH (Ink/Stitch calls it to "
                                f"render the PNG); install Inkscape or drop {flag}") from e
            raise
        # an empty design makes the engine echo the input SVG (exit 0); no
        # formats makes an empty zip -- check the archive holds what was asked
        requested = [k[len("format-"):] for k, v in args.items()
                     if k.startswith("format-") and v == "true"]
        files = check_zip(stdout, requested, stderr)
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_bytes(stdout)
        result = {"out": out, "formats": list(args.keys()), "bytes": len(stdout),
                  "files": files}
        if engine_check_on:
            result["engine_check"] = _engine_check(ctx, binary, proj.svg_path, [])
        emit(ctx, result)


def _engine_check(ctx, binary, svg_path, ids):
    """engine_output.engine_check, plus one stderr line when it found
    something: the file is already written (the check never blocks), so this
    is how a human running without --json hears about it (AUDIT H4). With
    --json the payload's engine_check carries it and stderr stays quiet."""
    check = engine_check(binary, svg_path, ids)
    if ctx.obj and ctx.obj.get("json"):
        return check
    if check.get("checked") and (check["errors"] or check["warnings"]):
        names = sorted({i["name"] for i in check["issues"]
                        if i["category"] in ("error", "warning")})
        click.echo(f"warning: file written, but Ink/Stitch reports {check['errors']} error(s), "
                   f"{check['warnings']} warning(s): {', '.join(names)} "
                   f"(see engine_check; `validate run` for detail)", err=True)
    elif not check.get("checked"):
        click.echo(f"warning: file written, but the engine check did not run: {check['reason']}",
                   err=True)
    return check
