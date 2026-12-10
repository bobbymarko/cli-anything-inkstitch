"""`preview` command group."""

from __future__ import annotations

import math
import re
from pathlib import Path

import click

from cli_anything_inkstitch.binary import require, run_extension_full
from cli_anything_inkstitch.engine_output import check_plan_svg
from cli_anything_inkstitch.commands._helpers import open_project, require_ids
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.project import require_absolute

_SVG_NS = "http://www.w3.org/2000/svg"
_INKSCAPE_NS = "http://www.inkscape.org/namespaces/inkscape"
_STROKE_RE = re.compile(r"stroke:\s*(#[0-9a-fA-F]{3,6})")
_NUM_RE = re.compile(r"[-+]?[0-9]*\.?[0-9]+")


def _parse_stitch_stats(root, spm: int) -> dict:
    """Parse the __inkstitch_stitch_plan__ layer from a preview SVG.

    Color blocks are <g id="__color_block_N__"> children of the plan layer.
    Each contains a nested <g> whose paths have style="stroke: #RRGGBB; ...".
    Stitch count = number of coordinate pairs across all paths (implicit lineto format).
    """
    plan_layer = root.find(f".//{{{_SVG_NS}}}g[@id='__inkstitch_stitch_plan__']")
    if plan_layer is None:
        return {"stitch_count": 0, "color_stops": [], "estimated_time_seconds": 0}

    total = 0
    color_stops: list[dict] = []
    block_index = 0

    for color_block in plan_layer.findall(f"{{{_SVG_NS}}}g"):
        block_id = color_block.get("id", "")
        if not block_id.startswith("__color_block_"):
            continue
        # Paths are direct children of the color block (no extra nesting).
        block_stitches = 0
        block_color = ""
        for path in color_block.findall(f".//{{{_SVG_NS}}}path"):
            d = path.get("d", "")
            nums = _NUM_RE.findall(d)
            block_stitches += len(nums) // 2
            if not block_color:
                style = path.get("style", "")
                m = _STROKE_RE.search(style)
                if m:
                    block_color = m.group(1).upper()
        total += block_stitches
        color_stops.append({
            "index": block_index,
            "rgb": block_color or "#000000",
            "stitches": block_stitches,
        })
        block_index += 1

    return {
        "stitch_count": total,
        "color_stops": color_stops,
        "estimated_time_seconds": round(60 * total / max(spm, 1)),
    }


@click.group("preview")
def preview():
    """Stitch-plan preview generation and stats."""


@preview.command("generate")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--out", required=True, type=click.Path())
@click.option("--id", "ids", multiple=True)
@click.option("--render-mode", type=click.Choice(["simple", "realistic-300", "realistic-600", "realistic-vector"]),
              default="simple")
@click.option("--needle-points", is_flag=True)
@click.option("--visual-commands", is_flag=True)
@click.option("--render-jumps", is_flag=True)
@click.option("--insensitive", is_flag=True)
@click.option("--raster", is_flag=True,
              help="Also rasterize the preview SVG to PNG via Inkscape "
                   "so it can be loaded as an image. PNG is written "
                   "alongside --out with .png extension.")
@click.option("--dpi", type=int, default=150, show_default=True,
              help="Rasterization DPI (only used with --raster).")
@click.pass_context
def generate(ctx, project_path, out, ids, render_mode, needle_points, visual_commands, render_jumps, insensitive, raster, dpi):
    out = require_absolute(out, "out")
    with open_project(ctx, project_path) as (proj, _tree):
        require_ids(_tree, ids)
        binary = require(ctx.obj.get("binary_override"), proj.session)
        args = {
            "render-mode": render_mode,
            "needle-points": str(needle_points).lower(),
            "visual-commands": str(visual_commands).lower(),
            "render-jumps": str(render_jumps).lower(),
            "insensitive": str(insensitive).lower(),
        }
        stdout, stderr = run_extension_full(binary, "stitch_plan_preview", proj.svg_path,
                                            args=args, ids=list(ids), capture_stdout=True)
        # an empty design echoes the input SVG with no plan in it (exit 0)
        check_plan_svg(stdout, stderr)
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_bytes(stdout)
        result = {"preview": out, "bytes": len(stdout)}
        if raster:
            from cli_anything_inkstitch.inkscape import rasterize
            png_path = str(Path(out).with_suffix(".png"))
            png_bytes = rasterize(out, png_path, dpi=dpi)
            result["raster"] = png_path
            result["raster_bytes"] = png_bytes
            result["raster_dpi"] = dpi
        emit(ctx, result)


@preview.command("rasterize")
@click.option("--svg", "svg_in", required=True, type=click.Path(),
              help="Path to an SVG file (e.g. a stitch-plan preview).")
@click.option("--out", required=True, type=click.Path(),
              help="Output PNG path.")
@click.option("--dpi", type=int, default=150, show_default=True)
@click.pass_context
def rasterize_cmd(ctx, svg_in, out, dpi):
    """Convert any SVG to PNG via Inkscape.

    Standalone rasterizer — useful for converting previously-generated
    preview SVGs, validation-layer SVGs, or any other SVG into something
    the LLM can visually consume.
    """
    from cli_anything_inkstitch.inkscape import rasterize
    svg_in = require_absolute(svg_in, "svg")
    out = require_absolute(out, "out")
    if not Path(svg_in).exists():
        raise UserError(f"SVG not found: {svg_in}")
    png_bytes = rasterize(svg_in, out, dpi=dpi)
    emit(ctx, {"raster": out, "raster_bytes": png_bytes, "raster_dpi": dpi})


@preview.command("stitch-sim")
@click.option("--dst", "dst_path", required=True, type=click.Path(exists=True),
              help="Embroidery file to simulate (DST, PES, JEF, etc.).")
@click.option("--out", required=True, type=click.Path(),
              help="Output PNG path.")
@click.option("--width", "img_width", type=int, default=1600, show_default=True,
              help="Output image width in pixels.")
@click.option("--height", "img_height", type=int, default=1400, show_default=True,
              help="Output image height in pixels.")
@click.option("--thread-color", "thread_color", default=None,
              help="Override thread color as hex (e.g. #e85454).  "
                   "Defaults to the color stored in the file.")
@click.option("--show-jumps/--hide-jumps", "show_jumps", default=True,
              show_default=True,
              help="Draw jump stitches as dashed gray lines.")
@click.option("--background", "bg_color", default="#f5f5f5", show_default=True,
              help="Background hex color.")
@click.pass_context
def stitch_sim(ctx, dst_path, out, img_width, img_height,
               thread_color, show_jumps, bg_color):
    """Render the actual needle path of an embroidery file as a PNG.

    Unlike 'preview generate' (which renders filled stitch areas via Inkscape),
    this command draws every individual stitch segment so you can see exactly
    where the needle travels, where jumps occur, and how fill sections connect.

    Jump stitches are drawn as thin dashed gray lines.  Regular stitches are
    drawn in the thread color.  Useful for catching fill-order problems, messy
    travel stitches, and unintended needle paths before a physical test-sew.

    Example:

        preview stitch-sim --dst design.dst --out sim.png
    """
    from PIL import Image, ImageDraw

    from cli_anything_inkstitch.embroidery.needle_path import (
        read_pattern, split_limit_mm, thread_blocks,
    )

    dst_path = require_absolute(dst_path, "dst")
    out = require_absolute(out, "out")

    pattern = read_pattern(dst_path)
    if pattern is None:
        raise UserError(f"could not read embroidery file: {dst_path}")
    fmt = Path(dst_path).suffix.lstrip(".").lower()
    # Follow the thread, one colour per block (P2-7): a long stitch the format
    # stores as jump + stitch (DST > 12.1 mm on an axis) is drawn as the
    # stitch it is, not as travel. See embroidery/needle_path.py.
    blocks = thread_blocks(pattern, fmt)

    pts = [q for b in blocks for seg in b["segments"]
           if show_jumps or seg[2] != "jump" for q in seg[:2]]
    if not pts:
        raise UserError("embroidery file contains no stitches")
    xs = [q[0] for q in pts]
    ys = [q[1] for q in pts]
    x_min, x_max = min(xs), max(xs)
    y_min, y_max = min(ys), max(ys)
    design_w = x_max - x_min or 1
    design_h = y_max - y_min or 1

    PADDING = 0.06   # 6% padding on each side
    pad_x = design_w * PADDING
    pad_y = design_h * PADDING
    scale = min(img_width / (design_w + 2 * pad_x), img_height / (design_h + 2 * pad_y))
    off_x = (img_width - (design_w + 2 * pad_x) * scale) / 2 + pad_x * scale
    off_y = (img_height - (design_h + 2 * pad_y) * scale) / 2 + pad_y * scale

    def to_px(q):
        return (off_x + (q[0] - x_min) * scale, off_y + (q[1] - y_min) * scale)

    def _hex_to_rgb(h: str):
        h = h.lstrip("#")
        return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))

    jump_rgb = (180, 180, 180)
    travel_rgb = (90, 90, 90)
    bg_rgb = _hex_to_rgb(bg_color)

    img = Image.new("RGB", (img_width, img_height), bg_rgb)
    draw = ImageDraw.Draw(img)
    # scale is px per mm; a thread is ~0.37 mm wide (lib/svg/rendering.py)
    STITCH_W = max(1, int(scale * 0.08))
    JUMP_W = max(1, STITCH_W - 1)

    def dashed(p0, p1, rgb):
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        seg_len = max(scale * 0.3, 4)
        steps = max(1, int(math.hypot(dx, dy) / (seg_len * 2)))
        for i in range(steps):
            t0, t1 = i / steps, (i + 0.5) / steps
            draw.line([(p0[0] + dx * t0, p0[1] + dy * t0),
                       (p0[0] + dx * t1, p0[1] + dy * t1)], fill=rgb, width=JUMP_W)

    counts = {"stitch": 0, "split": 0, "travel": 0, "jump": 0}
    for b in blocks:
        rgb = _hex_to_rgb(thread_color or b["color"])
        for a, c, kind in b["segments"]:
            counts[kind] += 1
            if kind in ("stitch", "split"):
                draw.line([to_px(a), to_px(c)], fill=rgb, width=STITCH_W)
            elif show_jumps:
                dashed(to_px(a), to_px(c), travel_rgb if kind == "travel" else jump_rgb)

    Path(out).parent.mkdir(parents=True, exist_ok=True)
    img.save(out)

    import pyembroidery
    cmds = [c & pyembroidery.COMMAND_MASK for _, _, c in pattern.stitches]
    emit(ctx, {
        "sim_png":   out,
        "stitches":  cmds.count(pyembroidery.STITCH),
        "jumps":     cmds.count(pyembroidery.JUMP),
        "trims":     cmds.count(pyembroidery.TRIM),
        "color_blocks": len(blocks),
        "colors":    [thread_color or b["color"] for b in blocks],
        # needle drops reached through jumps that the format split from one
        # long move (drawn as thread), and untrimmed travel (dashed dark grey)
        "split_stitches": counts["split"],
        "untrimmed_travel": counts["travel"],
        "split_limit_mm": (None if math.isinf(split_limit_mm(fmt))
                           else split_limit_mm(fmt)),
        "size_bytes": Path(out).stat().st_size,
    })


@preview.command("density")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--cell-mm", type=float, default=1.0, show_default=True,
              help="Coverage cell size (rounded to whole raster pixels).")
@click.option("--warn", type=float, default=20.0, show_default=True,
              help="Needle penetrations/mm² that mark a high-density region "
                   "(same default as tools density-map).")
@click.option("--error", "error_", type=float, default=35.0, show_default=True)
@click.option("--out", "out_path", type=click.Path(), default=None,
              help="Heat map PNG (default: <svg dir>/density.png).")
@click.pass_context
def density_cmd(ctx, project_path, cell_mm, warn, error_, out_path):
    """Low / ok / high heat map over the design, from the engine's plan.

    Low = art the thread does not cover enough to hide the fabric
    (embroidery/coverage.py: coverage under what 0.6 mm row spacing gives,
    with the engine's 0.37 mm render thread). High = needle-penetration
    hotspots (embroidery/density.py, as tools density-map). Running stitches
    have no area and are not judged. Requires the Ink/Stitch binary.
    """
    from lxml import etree

    from cli_anything_inkstitch.artifact.design_model import (
        _uu_per_mm, extract_stitch_blocks, stitch_plan_svg)
    from cli_anything_inkstitch.commands._helpers import get_project_path
    from cli_anything_inkstitch.embroidery import coverage as cov
    from cli_anything_inkstitch.embroidery.density import density_grid, hotspots
    from cli_anything_inkstitch.project import ProjectFile

    proj_file = get_project_path(ctx, project_path)
    proj = ProjectFile.load(proj_file)
    root = etree.parse(proj.svg_path).getroot()
    uu = _uu_per_mm(root)
    blocks = extract_stitch_blocks(stitch_plan_svg(proj_file))["blocks"]
    paths = [p["points"] if isinstance(p, dict) else p for b in blocks for p in b["paths"]]
    points = [q for p in paths for q in p]
    if not points:
        raise UserError("the stitch plan has no stitches")
    area = cov.art_area(root)
    grid = cov.coverage_grid(paths, area, uu, cell_mm) if area is not None else None
    dgrid = density_grid(points, cell_mm=0.5, uu_per_mm=uu)
    spots = hotspots(dgrid, warn=warn, error=error_)
    payload = {
        "thread_width_mm": round(cov.THREAD_WIDTH_MM, 3),
        "low_coverage_below": round(cov.LOW_COVERAGE, 3),
        "peak_per_mm2": round(dgrid.peak(), 1),
        "high": spots,
        "total_stitches": len(points),
    }
    if grid is None:
        payload["coverage"] = None
        payload["note"] = "no filled or satin area to judge coverage on"
    else:
        payload["cell_mm"] = round(grid.cell_mm, 3)
        payload["coverage"] = cov.judged_summary(grid)
        payload["low"] = cov.low_regions(grid)
        high_cells = set()
        for r in range(dgrid.rows):
            for c in range(dgrid.cols):
                if dgrid.density(r, c) >= warn:
                    x = dgrid.x0_mm + (c + 0.5) * dgrid.cell_mm
                    y = dgrid.y0_mm + (r + 0.5) * dgrid.cell_mm
                    high_cells.add((int((y - grid.y0) / grid.cell_mm),
                                    int((x - grid.x0) / grid.cell_mm)))
        # only cells that are part of a reported hotspot region are painted
        if not spots:
            high_cells = set()
        out_path = out_path or str(Path(proj.svg_path).parent / "density.png")
        payload["heatmap"] = cov.render_coverage(grid, out_path, high_cells=high_cells)
    emit(ctx, payload)


@preview.command("stats")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--id", "ids", multiple=True)
@click.option("--spm", "spm", type=int, default=800,
              help="Stitches per minute (for runtime estimate).")
@click.pass_context
def stats(ctx, project_path, ids, spm):
    """Run stitch_plan_preview and parse counts out of the generated SVG."""
    with open_project(ctx, project_path) as (proj, _tree):
        require_ids(_tree, ids)
        binary = require(ctx.obj.get("binary_override"), proj.session)
        stdout, stderr = run_extension_full(binary, "stitch_plan_preview", proj.svg_path,
                                            args={"render-mode": "simple"},
                                            ids=list(ids), capture_stdout=True)
        # no plan layer = the engine stitched nothing (it exits 0); don't
        # report that as a 0-stitch design
        root = check_plan_svg(stdout, stderr)
        emit(ctx, _parse_stitch_stats(root, spm))
