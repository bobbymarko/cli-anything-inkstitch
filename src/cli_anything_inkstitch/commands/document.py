"""`document` command group."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import click

from cli_anything_inkstitch.commands._helpers import open_project
from cli_anything_inkstitch.errors import ProjectError, UserError
from cli_anything_inkstitch.output import emit
from cli_anything_inkstitch.project import ProjectFile, project_lock, require_absolute
from cli_anything_inkstitch.svg.document import (
    all_addressable_elements,
    load_svg,
    save_svg,
)
from cli_anything_inkstitch.svg.elements import classify, element_summary


@click.group("document")
def document():
    """Document and project management."""


@document.command("new")
@click.option("--project", "project_path", required=True, type=click.Path())
@click.pass_context
def new(ctx, project_path):
    """Create an empty project file (no SVG attached yet)."""
    path = require_absolute(project_path, "project")
    if Path(path).exists():
        raise UserError(f"project already exists: {path}")
    with project_lock(path):
        proj, _ = ProjectFile.load_or_create(path)
        proj.save()
    emit(ctx, {"project": path, "created": True}, human=f"created {path}")


@document.command("open")
@click.option("--project", "project_path", required=True, type=click.Path())
@click.option("--svg", "svg_path", required=True, type=click.Path())
@click.option("--force", is_flag=True, help="Overwrite an existing project's SVG pointer.")
@click.pass_context
def open_cmd(ctx, project_path, svg_path, force):
    """Attach an SVG to a project (creates the project if absent)."""
    project_path = require_absolute(project_path, "project")
    svg_path = require_absolute(svg_path, "svg")
    if not Path(svg_path).exists():
        raise UserError(f"SVG not found: {svg_path}")
    with project_lock(project_path):
        proj, created = ProjectFile.load_or_create(project_path)
        if proj.svg_path and proj.svg_path != svg_path and not force:
            raise UserError(
                f"project already attached to {proj.svg_path} (use --force to switch)"
            )
        # Load, stamp inkstitch_svg_version if missing, write back.
        tree = load_svg(svg_path)
        proj.svg_sha256 = save_svg(tree, svg_path)
        proj.svg_path = svg_path
        proj.save()
        # engine tools silently rescale geometry in non-px-unit documents
        # (svg/units.py has the measured details) — surface that immediately
        from cli_anything_inkstitch.svg.units import unit_scale_warning
        unit_warning = unit_scale_warning(tree.getroot())
    payload = {
        "project": project_path,
        "svg": svg_path,
        "created_project": created,
    }
    if unit_warning:
        payload["unit_warning"] = unit_warning
    emit(ctx, payload, human=f"opened {svg_path} in {project_path}")


@document.command("import-image")
@click.option("--project", "project_path", required=True, type=click.Path())
@click.option("--image", "image_path", required=True, type=click.Path(),
              help="Source raster (PNG/JPG/...): a logo or flat-color artwork.")
@click.option("--svg-out", "svg_out", type=click.Path(), default=None,
              help="Where to write the traced SVG (default: next to the "
                   "project, same stem).")
@click.option("--width-mm", type=float, default=None)
@click.option("--height-mm", type=float, default=None,
              help="Physical size; give one, the other follows the aspect.")
@click.option("--colors", type=click.IntRange(1, 32), default=6, show_default=True,
              help="Most colors to keep (background included); near-identical "
                   "ones are merged, so the result can have fewer.")
@click.option("--background", default="auto", show_default=True,
              help="'auto' (transparent pixels, else the dominant border "
                   "color), 'none' (stitch every color), or a #rrggbb to drop.")
@click.option("--overlap-mm", type=float, default=None,
              help="How far each color runs under the colors stitched after "
                   "it, so pull can't open a gap at the seam "
                   "[default: the shapes-to-satin tuck, 0.3].")
@click.option("--sew-first", default=None,
              help="Comma-separated #rrggbb colors that sew first, in this "
                   "order (nearest layer each); the rest follow, largest "
                   "first. A raster can't tell which shape is in front: put "
                   "the ones behind first (a sun behind a mountain), so the "
                   "front shape sews last and keeps a crisp edge.")
@click.option("--min-area-mm2", type=float, default=None,
              help="Regions smaller than this merge into their surroundings "
                   "(specks dropped, pinholes closed) [default: the engine's "
                   "Small Fill limit, 20 px^2 = 1.4 mm^2; 0 = off].")
@click.option("--min-width-mm", type=float, default=None,
              help="Regions thinner than this everywhere merge too "
                   "[default: the narrowest satin, 0.5; 0 = off].")
@click.option("--simplify-mm", type=float, default=None,
              help="Refit outlines within this distance to cut nodes "
                   "[default: 0.05, the editor's curve-fit tolerance; 0 = off].")
@click.option("--palette", default=None,
              help="Snap every layer to its nearest thread in this palette "
                   "(as `document apply-palette`) and record the palette.")
@click.option("--preview", "preview_path", type=click.Path(), default=None,
              help="Write a PNG: source | color-reduced | traced layers.")
@click.option("--force", is_flag=True,
              help="Overwrite an existing SVG / re-point an attached project.")
@click.pass_context
def import_image(ctx, project_path, image_path, svg_out, width_mm, height_mm,
                 colors, background, overlap_mm, sew_first, min_area_mm2, min_width_mm,
                 simplify_mm, palette, preview_path, force):
    """Trace a color raster into a px-unit SVG of fill shapes, one group per color.

    Pipeline (trace/image_import.py documents each stage): flatten alpha ->
    cluster to <= --colors flat colors (k-means in Lab) -> fold anti-alias
    slivers -> drop the background -> merge specks -> trace each color
    (blur + marching squares, refit to curves) -> one <g id="color_N"> per
    color, largest area first (or --sew-first).  Every
    shape is a plain fill; style them with `params` / `tools` afterwards.
    The payload's `fidelity` compares the traced layers with the
    color-reduced source pixel by pixel.
    """
    from cli_anything_inkstitch.trace import image_import as ii
    from cli_anything_inkstitch.trace.shape_prep import KNOCKOUT_TUCK_MM

    if (width_mm is None) == (height_mm is None):
        raise UserError("give exactly one of --width-mm / --height-mm "
                        "(the other follows the source aspect ratio)")
    project_path = require_absolute(project_path, "project")
    if not Path(image_path).exists():
        raise UserError(f"image not found: {image_path}")
    if svg_out is None:
        stem = Path(project_path).with_suffix("")
        if str(stem).endswith(".inkstitch-cli"):
            stem = Path(str(stem)[: -len(".inkstitch-cli")])
        svg_out = f"{stem}.svg"
    svg_out = require_absolute(str(Path(svg_out).resolve()), "svg-out")
    if Path(svg_out).exists() and not force:
        raise UserError(f"{svg_out} exists (use --force to overwrite)")
    if overlap_mm is None:
        overlap_mm = KNOCKOUT_TUCK_MM
    if overlap_mm < 0:
        raise UserError("--overlap-mm must be >= 0")
    knobs = {"speck_area_mm2": (min_area_mm2, ii.SPECK_AREA_MM2),
             "speck_width_mm": (min_width_mm, ii.SPECK_WIDTH_MM),
             "simplify_mm": (simplify_mm, ii.SIMPLIFY_MM)}
    knobs = {k: (d if v is None else v) for k, (v, d) in knobs.items()}
    if any(v < 0 for v in knobs.values()):
        raise UserError("--min-area-mm2 / --min-width-mm / --simplify-mm must be >= 0")
    try:
        tree, kd, result = ii.import_image(
            image_path, colors=colors, width_mm=width_mm, height_mm=height_mm,
            background=background, overlap_mm=overlap_mm,
            sew_first=[s for s in (sew_first or "").split(",") if s.strip()], **knobs)
    except (ValueError, RuntimeError) as exc:
        raise UserError(str(exc)) from exc
    painted = ii.rasterize_layers(tree, kd, result.size)
    fid = ii.fidelity(result, painted)
    snapped = None
    if palette:
        from cli_anything_inkstitch.embroidery.palettes import (
            list_palettes,
            read_palette,
        )
        from cli_anything_inkstitch.embroidery.thread_match import apply_palette
        from cli_anything_inkstitch.svg.document import set_inkstitch_metadata
        pal = read_palette(palette)
        if pal is None:
            raise UserError(f"unknown palette {palette!r}; known: "
                            + (", ".join(list_palettes()) or "none found"))
        snapped = {row["from"]: row for row in apply_palette(tree, pal)["colors"]}
        set_inkstitch_metadata(tree, "thread-palette", palette)

    with project_lock(project_path):
        proj, created = ProjectFile.load_or_create(project_path)
        if proj.svg_path and proj.svg_path != svg_out and not force:
            raise UserError(
                f"project already attached to {proj.svg_path} (use --force to switch)")
        proj.svg_sha256 = save_svg(tree, svg_out)
        proj.svg_path = svg_out
        proj.save()

    if preview_path:
        ii.preview_png(image_path, result, painted, preview_path)

    mm_per_src_px = (kd / ii.PX_PER_MM)
    layers = []
    for n, layer in enumerate(result.layers, start=1):
        g = tree.getroot().find(f".//{{{ii.SVG_NS}}}g[@id='color_{n}']")
        row = {
            "group": f"color_{n}",
            "color": layer.hex,
            "area_mm2": round(layer.pixels * mm_per_src_px ** 2, 1),
            "elements": [] if g is None else [
                p.get("id") for p in g.iter(f"{{{ii.SVG_NS}}}path")],
        }
        if snapped and layer.hex in snapped:
            m = snapped[layer.hex]
            row.update(color=m["to"], source_color=layer.hex,
                       thread={"name": m["thread"], "number": m["number"],
                               "delta_e94": m["delta_e94"]})
        layers.append(row)
    payload = {
        "project": project_path,
        "svg": svg_out,
        "created_project": created,
        "source_px": list(result.size),
        "background": ("transparent" if result.palette[-1] is None
                       else "#{:02x}{:02x}{:02x}".format(*result.background)
                       if result.background else None),
        "layers": layers,
        "fidelity": fid,
        "specks": _speck_summary(result.specks),
        "nodes": result.nodes,
    }
    if palette:
        from cli_anything_inkstitch.embroidery.thread_match import collisions
        payload["palette"] = palette
        payload["collisions"] = collisions(list(snapped.values()))
    if preview_path:
        payload["preview"] = str(preview_path)
    emit(ctx, payload, human=(
        f"traced {len(layers)} color(s), "
        f"{sum(len(x['elements']) for x in layers)} shape(s) -> {svg_out} "
        f"(agreement {fid['agreement']:.1%})"))


def _speck_summary(specks) -> dict:
    """Merged regions, totalled; the 10 largest listed (bbox in source px)."""
    def hx(c):
        return "transparent" if c is None else "#{:02x}{:02x}{:02x}".format(*c)
    by = Counter((hx(s["color"]), s["reason"]) for s in specks)
    top = sorted(specks, key=lambda s: -s["area_mm2"])[:10]
    return {
        "count": len(specks),
        "area_mm2": round(sum(s["area_mm2"] for s in specks), 2),
        "by_color": [{"color": c, "reason": r, "count": n}
                     for (c, r), n in sorted(by.items())],
        "largest": [{"color": hx(s["color"]), "into": hx(s["into"]),
                     "reason": s["reason"], "area_mm2": s["area_mm2"],
                     "bbox_px": s["bbox_px"]} for s in top],
    }


@document.command("save")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--svg-out", type=click.Path(), default=None,
              help="Optional alternate path to also write the SVG to.")
@click.pass_context
def save(ctx, project_path, svg_out):
    """Flush the project (and SVG, if --svg-out) to disk."""
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        if svg_out:
            out = require_absolute(svg_out, "svg-out")
            if tree is None:
                raise ProjectError("project has no SVG attached")
            sha = save_svg(tree, out)
            emit(ctx, {"saved": True, "project": proj.path, "svg_out": out, "sha256": sha},
                 human=f"saved to {out}")
            return
        emit(ctx, {"saved": True, "project": proj.path, "svg_sha256": proj.svg_sha256},
             human=f"saved {proj.path}")


@document.command("info")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.pass_context
def info(ctx, project_path):
    """Show document info: dimensions, hoop, units, palette, element histogram."""
    with open_project(ctx, project_path) as (proj, tree):
        result = {
            "project": proj.path,
            "svg": proj.svg_path,
            "session": proj.session,
        }
        if tree is not None:
            root = tree.getroot()
            result["root_attrib"] = {
                "width": root.get("width"),
                "height": root.get("height"),
                "viewBox": root.get("viewBox"),
            }
            elements = list(all_addressable_elements(tree))
            histogram = Counter(classify(e) for e in elements if e.get("id"))
            result["element_count"] = sum(1 for e in elements if e.get("id"))
            result["stitch_type_histogram"] = dict(histogram)
        emit(ctx, result)


@document.command("set-hoop")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--name", default=None)
@click.option("--width-mm", "width_mm", type=float, default=None)
@click.option("--height-mm", "height_mm", type=float, default=None)
@click.pass_context
def set_hoop(ctx, project_path, name, width_mm, height_mm):
    if not (name or (width_mm and height_mm)):
        raise UserError("provide --name or both --width-mm and --height-mm")
    with open_project(ctx, project_path, mutate=True) as (proj, _tree):
        before = dict(proj.session["hoop"])
        if name and not (width_mm or height_mm):
            preset = HOOP_PRESETS.get(name)
            if not preset:
                raise UserError(f"unknown hoop preset: {name} (known: {sorted(HOOP_PRESETS)})")
            proj.session["hoop"] = {"name": name, **preset}
        else:
            proj.session["hoop"] = {
                "name": name or f"{int(width_mm)}x{int(height_mm)}",
                "width_mm": float(width_mm),
                "height_mm": float(height_mm),
            }
        _record_session_change(proj, "document set-hoop",
                               {"hoop": before}, {"hoop": proj.session["hoop"]})
        emit(ctx, {"hoop": proj.session["hoop"]})


def _record_session_change(proj, command: str, before: dict, after: dict) -> None:
    """Record a session-key mutation in history so it participates in undo/redo."""
    from cli_anything_inkstitch.history import make_entry, metadata_diff
    from cli_anything_inkstitch.history import push as _push
    _push(proj.history, make_entry(command, metadata_diff(before, after), scope="project"))


HOOP_PRESETS = {
    "100x100": {"width_mm": 100.0, "height_mm": 100.0},
    "130x180": {"width_mm": 130.0, "height_mm": 180.0},
    "150x240": {"width_mm": 150.0, "height_mm": 240.0},
    "200x300": {"width_mm": 200.0, "height_mm": 300.0},
    "260x160": {"width_mm": 260.0, "height_mm": 160.0},
    "360x200": {"width_mm": 360.0, "height_mm": 200.0},
}


@document.command("set-units")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--units", type=click.Choice(["mm", "in"]), required=True)
@click.pass_context
def set_units(ctx, project_path, units):
    with open_project(ctx, project_path, mutate=True) as (proj, _tree):
        before = {"units": proj.session.get("units")}
        proj.session["units"] = units
        _record_session_change(proj, "document set-units", before, {"units": units})
        emit(ctx, {"units": units})


@document.command("set-machine-target")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--format", "fmt", required=True)
@click.pass_context
def set_machine_target(ctx, project_path, fmt):
    with open_project(ctx, project_path, mutate=True) as (proj, _tree):
        before = {"machine_target": proj.session.get("machine_target")}
        proj.session["machine_target"] = fmt
        _record_session_change(proj, "document set-machine-target",
                               before, {"machine_target": fmt})
        emit(ctx, {"machine_target": fmt})


@document.command("set-palette")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--palette", required=True,
              help="Thread palette name (e.g. 'Madeira Polyneon', 'Isacord').")
@click.pass_context
def set_palette(ctx, project_path, palette):
    """Record the thread palette so inkstitch resolves fills to thread names.

    Writes BOTH our session JSON (for our own bookkeeping) AND the SVG's
    `<metadata>/<inkstitch:thread-palette>` element. The latter is what
    inkstitch's exports actually read — the threadlist generation, PES/JEF
    output, and apply-palette extension all consult it. Without writing
    metadata, the palette name was a no-op for inkstitch.
    """
    from cli_anything_inkstitch.svg.document import set_inkstitch_metadata
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        before = {"thread_palette": proj.session.get("thread_palette")}
        proj.session["thread_palette"] = palette
        if tree is not None:
            set_inkstitch_metadata(tree, "thread-palette", palette)
        # undo/redo re-syncs the SVG metadata for this key — see session._set_session_keys
        _record_session_change(proj, "document set-palette",
                               before, {"thread_palette": palette})
        emit(ctx, {"thread_palette": palette,
                   "wrote_svg_metadata": tree is not None})


@document.command("apply-palette")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--palette", required=True,
              help="Thread palette name, as `document list-palettes` prints it "
                   "(e.g. 'Madeira Polyneon').")
@click.option("--ids", default=None,
              help="Comma-separated element ids (default: every stitched element).")
@click.option("--dry-run", is_flag=True, help="Report the snapping, change nothing.")
@click.pass_context
def apply_palette_cmd(ctx, project_path, palette, ids, dry_run):
    """Snap every stitched color to its nearest thread in a palette.

    The engine's own Apply Palette (lib/extensions/apply_palette.py) only
    runs from its GUI; this is the same operation headless: the same
    elements (fills and strokes, not clones, markers or hidden ones), the
    same nearest-thread rule (lib/threads/palette.py nearest_color, CIE94
    textiles, embroidery/thread_match.py), the fill/stroke style set to the
    thread's color and the palette name written to <metadata> where the
    engine's exports read it.  One undo step restores both.
    """
    from cli_anything_inkstitch.embroidery.palettes import list_palettes, read_palette
    from cli_anything_inkstitch.embroidery.thread_match import apply_palette, collisions
    from cli_anything_inkstitch.history import document_replace
    from cli_anything_inkstitch.svg.document import set_inkstitch_metadata

    pal = read_palette(palette)
    if pal is None:
        names = list_palettes()
        raise UserError(f"unknown palette {palette!r}; known: "
                        + (", ".join(names) if names else
                           "none (no Ink/Stitch palettes directory found)"))
    id_list = [s.strip() for s in ids.split(",") if s.strip()] if ids else None
    with open_project(ctx, project_path, mutate=not dry_run) as (proj, tree):
        if tree is None:
            raise ProjectError("project has no SVG attached")
        if id_list:
            from cli_anything_inkstitch.commands._helpers import require_ids
            require_ids(tree, id_list)
        from lxml import etree
        before_xml = etree.tostring(tree.getroot()).decode("utf-8")
        out = apply_palette(tree, pal, ids=id_list, dry_run=dry_run)
        if not dry_run:
            # lib/threads/catalog.py match_and_apply_palette reads this key
            # (via lib/metadata.py) to name the threads of every export
            set_inkstitch_metadata(tree, "thread-palette", palette)
            from cli_anything_inkstitch.commands._helpers import record
            record(proj.history, f"document apply-palette {palette}",
                   document_replace(before_xml,
                                    etree.tostring(tree.getroot()).decode("utf-8")))
    payload = {
        "palette": palette,
        "dry_run": dry_run,
        "colors": out["colors"],
        "changed": sum(1 for c in out["changes"] if c["from"] != c["to"]),
        "collisions": collisions(out["colors"]),
        "skipped": out["skipped"],
    }
    emit(ctx, payload, human=(
        f"{'would snap' if dry_run else 'snapped'} {len(out['colors'])} color(s) "
        f"to {palette}" + (f"; {len(payload['collisions'])} thread(s) now shared "
                           "by several colors" if payload["collisions"] else "")))


@document.command("list-palettes")
@click.pass_context
def list_palettes_cmd(ctx):
    """Thread palettes the engine ships (names for --palette)."""
    from cli_anything_inkstitch.embroidery.palettes import list_palettes, palettes_dir
    names = list_palettes()
    d = palettes_dir()
    emit(ctx, {"palettes": names, "dir": str(d) if d else None},
         human="\n".join(names) or "no Ink/Stitch palettes directory found")


@document.command("list-thread-colors")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.pass_context
def list_thread_colors(ctx, project_path):
    """List unique thread colors used in the design, with element counts.

    Useful for operator handoff: tells the machine operator which threads to
    load. Resolves color from each addressable element's fill (or stroke if
    no fill), normalizes to lowercase hex, returns deduplicated by color
    with the count of elements using each.

    Pair with `document set-palette` so subsequent exports resolve these
    hex colors to actual thread catalog names.
    """
    from collections import Counter

    from cli_anything_inkstitch.svg.colors import closest_named
    from cli_anything_inkstitch.svg.document import (
        all_addressable_elements,
        get_inkstitch_metadata,
    )

    def _resolved_thread_color(elem) -> str | None:
        s = element_summary(elem)
        # Inkstitch reads color from fill first, then falls back to black if
        # neither fill nor stroke is set (matches inkstitch's fill_color default).
        candidate = s["fill"] or s["stroke"] or "#000000"
        candidate = candidate.strip().lower()
        return candidate if candidate.startswith("#") else None

    with open_project(ctx, project_path) as (proj, tree):
        if tree is None:
            raise ProjectError("project has no SVG attached")
        counter: Counter = Counter()
        for elem in all_addressable_elements(tree):
            if not elem.get("id"):
                continue
            c = _resolved_thread_color(elem)
            if c is not None:
                counter[c] += 1
        rows = [
            {
                "hex": hex_color,
                "name": closest_named(hex_color),
                "element_count": count,
            }
            for hex_color, count in counter.most_common()
        ]
        emit(ctx, {
            "thread_palette": get_inkstitch_metadata(tree, "thread-palette"),
            "colors": rows,
            "unique_count": len(rows),
        })


@document.command("set-collapse-len")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--mm", "mm", type=float, required=True)
@click.pass_context
def set_collapse_len(ctx, project_path, mm):
    """Distance below which the engine stitches through a gap instead of jumping.

    This MUST reach the SVG's <metadata>: the engine reads it there
    (lib/extensions/density_map.py:41 self.metadata['collapse_len_mm'], and the
    same in element_info.py and batch_lettering.py), never from our project
    JSON. Recording it only in the session left every design running the 3.0 mm
    default however it was set — silently, because a gap under the default is
    stitched through rather than jumped, and stitched-through travel shows up
    in no jump count at all.
    """
    from cli_anything_inkstitch.svg.document import set_inkstitch_metadata
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        before = {"collapse_len_mm": proj.session.get("collapse_len_mm")}
        proj.session["collapse_len_mm"] = float(mm)
        set_inkstitch_metadata(tree, "collapse_len_mm", float(mm))
        _record_session_change(proj, "document set-collapse-len",
                               before, {"collapse_len_mm": float(mm)})
        emit(ctx, {"collapse_len_mm": float(mm)})


@document.command("set-min-stitch-len")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--mm", "mm", type=float, required=True)
@click.pass_context
def set_min_stitch_len(ctx, project_path, mm):
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        # Same contract as collapse_len: the engine reads this from metadata
        # (lib/extensions/density_map.py:42), not from our project JSON.
        from cli_anything_inkstitch.svg.document import set_inkstitch_metadata
        before = {"min_stitch_len_mm": proj.session.get("min_stitch_len_mm")}
        proj.session["min_stitch_len_mm"] = float(mm)
        set_inkstitch_metadata(tree, "min_stitch_len_mm", float(mm))
        _record_session_change(proj, "document set-min-stitch-len",
                               before, {"min_stitch_len_mm": float(mm)})
        emit(ctx, {"min_stitch_len_mm": float(mm)})


@document.command("set-binary")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--binary", "binary_path", required=True, type=click.Path(),
              help="Absolute path to the Ink/Stitch binary.")
@click.pass_context
def set_binary(ctx, project_path, binary_path):
    """Record the Ink/Stitch binary path in this project.

    Saves to session.inkstitch_binary so you don't need --inkstitch-binary
    on every export, validate run, or tools command.
    """
    p = Path(require_absolute(binary_path, "binary"))
    if not p.exists():
        raise UserError(f"binary not found: {p}")
    if not p.is_file():
        raise UserError(f"not a file: {p}")
    with open_project(ctx, project_path, mutate=True) as (proj, _tree):
        before = {"inkstitch_binary": proj.session.get("inkstitch_binary")}
        proj.session["inkstitch_binary"] = str(p)
        _record_session_change(proj, "document set-binary",
                               before, {"inkstitch_binary": str(p)})
        emit(ctx, {"inkstitch_binary": str(p)})


# --- design-intent context for AI reasoning -------------------------------
#
# These commands capture the *non-geometric* facts the LLM needs to make good
# digitization decisions: what fabric is this going on, what thread, what's
# the design for. Stored in session.context, surfaced in element list /
# element describe output so the LLM sees it on every contextual call.

# Well-known fields with nudged-toward-correct values. Anything else can go
# through --set KEY=VALUE.
_STRETCH_CHOICES = ("none", "low", "medium", "high")
_TENSION_CHOICES = ("light", "medium", "firm")
# P3-1 cap context. Plain labels for later cap checks and presets (P3-2..P3-5),
# not engine facts: Ink/Stitch has no notion of caps.
#   structured   stiff buckram front panel (most 6-panel baseball caps)
#   unstructured soft front, no buckram (dad caps)
#   trucker      structured foam front with mesh back
#   beanie       knit; embroidered on the cuff
CAP_STYLES = ("structured", "unstructured", "trucker", "beanie")
#   wide-angle   commercial ~270 degree cap driver: the frame rotates the cap
#                under the needle, so a design may wrap toward the sides
#   standard     ~180 degree cap frame: the front only
#   flat         hooped flat (sticky backing or a beanie/tubular hoop)
CAP_FRAMES = ("wide-angle", "standard", "flat")


def _ensure_context(proj: ProjectFile) -> dict:
    """Initialize session.context if a legacy project file lacks it."""
    if "context" not in proj.session:
        proj.session["context"] = {}
    return proj.session["context"]


@document.command("set-context")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--material", default=None,
              help="Fabric description (e.g. 'knit cotton t-shirt', 'denim').")
@click.option("--stretch", type=click.Choice(_STRETCH_CHOICES), default=None,
              help="How stretchy the substrate is. Drives push/pull comp choices.")
@click.option("--thread", default=None,
              help="Thread description (e.g. '40wt polyester', '60wt cotton').")
@click.option("--stabilizer", default=None,
              help="Backing description (e.g. 'medium cut-away', 'tear-away').")
@click.option("--hoop-tension", type=click.Choice(_TENSION_CHOICES), default=None,
              help="Hooping firmness.")
@click.option("--intent", default=None,
              help="Free-form description of what this design is for.")
@click.option("--cap-style", type=click.Choice(CAP_STYLES), default=None,
              help="The design goes on a cap: its front style. Read by the cap "
                   "checks and presets.")
@click.option("--cap-frame", type=click.Choice(CAP_FRAMES), default=None,
              help="How the cap is held: wide-angle (~270 degree cap driver), "
                   "standard (~180 degree cap frame) or flat (hooped flat).")
@click.option("--set", "kvs", multiple=True, metavar="KEY=VALUE",
              help="Set an arbitrary context key. Repeatable.")
@click.option("--unset", "unset_keys", multiple=True, metavar="KEY",
              help="Remove a context key. Repeatable.")
@click.option("--clear", is_flag=True, help="Drop all context.")
@click.pass_context
def set_context(ctx, project_path, material, stretch, thread, stabilizer,
                 hoop_tension, intent, cap_style, cap_frame, kvs, unset_keys, clear):
    """Capture material/intent context that informs param choices.

    The LLM consumes this on every `element list` and `element describe`
    call, so parameter choices ("more pull comp because it's stretchy",
    "tighter spacing because the design will be washed often") can be
    grounded in real conditions rather than assumed defaults.
    """
    with open_project(ctx, project_path, mutate=True) as (proj, _tree):
        ctx_obj = _ensure_context(proj)
        before = dict(ctx_obj)
        if clear:
            ctx_obj.clear()
        # Typed fields
        for key, val in (
            ("material", material), ("stretch", stretch),
            ("thread", thread), ("stabilizer", stabilizer),
            ("hoop_tension", hoop_tension), ("intent", intent),
            ("cap_style", cap_style), ("cap_frame", cap_frame),
        ):
            if val is not None:
                ctx_obj[key] = val
        # Free-form key=value
        for kv in kvs:
            if "=" not in kv:
                raise UserError(f"--set value must be KEY=VALUE, got: {kv!r}")
            k, v = kv.split("=", 1)
            k, v = k.strip(), v.strip()
            # the typed cap keys keep their choices whichever way they are set
            for key, choices in (("cap_style", CAP_STYLES), ("cap_frame", CAP_FRAMES)):
                if k == key and v not in choices:
                    raise UserError(f"{key} must be one of {', '.join(choices)}, got: {v!r}")
            ctx_obj[k] = v
        # Removals
        for k in unset_keys:
            ctx_obj.pop(k, None)
        if dict(ctx_obj) != before:
            _record_session_change(proj, "document set-context",
                                   {"context": before}, {"context": dict(ctx_obj)})
        emit(ctx, {"context": dict(ctx_obj)})


@document.command("get-context")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.pass_context
def get_context(ctx, project_path):
    """Print the project's design-intent context."""
    with open_project(ctx, project_path) as (proj, _tree):
        emit(ctx, {"context": dict(_ensure_context(proj))})


@document.command("set-reference")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--image", "image_path", type=click.Path(),
              help="Reference artwork (PNG/JPG/SVG) overlaid in the editor "
                   "for tracing. View-state only — never enters the stitch "
                   "document, so the engine and exports never see it.")
@click.option("--opacity", type=float, default=None,
              help="0..1 (default 0.4 when first set).")
@click.option("--visible/--hidden", "visible", default=None)
@click.option("--x", "off_x", type=float, default=None,
              help="Offset in document units (default 0).")
@click.option("--y", "off_y", type=float, default=None)
@click.option("--scale", type=float, default=None,
              help="Scale factor (default 1.0 = fit the viewBox).")
@click.option("--clear", is_flag=True, help="Remove the reference.")
@click.pass_context
def set_reference(ctx, project_path, image_path, opacity, visible,
                  off_x, off_y, scale, clear):
    """Attach a reference image the editor overlays under the design.

    Deliberately stored in the project session (not the SVG): the engine
    reads the SVG, and a raster reference must never become a stitchable
    element, gate finding, or export artifact.
    """
    with open_project(ctx, project_path, mutate=True) as (proj, _tree):
        before = {"reference": proj.session.get("reference")}
        if clear:
            proj.session.pop("reference", None)
        else:
            ref = dict(proj.session.get("reference") or {})
            if image_path:
                p = Path(require_absolute(image_path, "image"))
                if not p.exists():
                    raise UserError(f"image not found: {p}")
                ref["path"] = str(p)
            if not ref.get("path"):
                raise UserError("no reference image set: pass --image")
            ref.setdefault("opacity", 0.4)
            ref.setdefault("visible", True)
            ref.setdefault("x", 0.0)
            ref.setdefault("y", 0.0)
            ref.setdefault("scale", 1.0)
            if opacity is not None:
                ref["opacity"] = max(0.0, min(1.0, opacity))
            if visible is not None:
                ref["visible"] = visible
            if off_x is not None:
                ref["x"] = off_x
            if off_y is not None:
                ref["y"] = off_y
            if scale is not None:
                ref["scale"] = scale
            proj.session["reference"] = ref
        _record_session_change(proj, "document set-reference", before,
                               {"reference": proj.session.get("reference")})
        emit(ctx, {"reference": proj.session.get("reference")})


@document.command("prep")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--illustrator-rings", "ring_action",
              type=click.Choice(["detect", "skip", "fill-black", "satin"]),
              default="detect", show_default=True,
              help="How to handle paths with no fill/stroke and 2+ subpaths "
                   "(Illustrator's stroke-to-outline-ring artifact). "
                   "detect = report only; skip = display:none; "
                   "fill-black = explicit fill='#000000'; "
                   "satin = inkstitch:satin_column='True'.")
@click.pass_context
def prep(ctx, project_path, ring_action):
    """Assign IDs, inline CSS class-based fills/strokes, and detect/handle
    Illustrator stroke-to-outline rings.

    Useful for Illustrator-exported SVGs where elements lack id attributes,
    fills are declared in a `<style>` block rather than inline, and strokes
    are pre-converted to filled outline rings.
    """
    from cli_anything_inkstitch.svg.prep import prep_svg
    from cli_anything_inkstitch.svg.units import unit_scale_warning
    with open_project(ctx, project_path, mutate=True) as (proj, tree):
        if tree is None:
            raise ProjectError("project has no SVG attached")
        stats = prep_svg(tree, ring_action=ring_action)
        if (w := unit_scale_warning(tree.getroot())):
            stats["unit_warning"] = w
        emit(ctx, stats)


@document.command("json")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.pass_context
def json_cmd(ctx, project_path):
    """Print raw project JSON."""
    with open_project(ctx, project_path) as (proj, _tree):
        # Always JSON regardless of --json
        click.echo(json.dumps(proj.data, indent=2, default=str))
