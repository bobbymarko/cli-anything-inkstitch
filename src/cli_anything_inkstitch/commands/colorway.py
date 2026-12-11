"""`colorway` command group (P6-5): thread schemes per design, export each.

Logic in embroidery/colorways.py (slots, recolor) and embroidery/brand.py
(colorways stored in brand profiles, their engine palettes).
"""

from __future__ import annotations

import io
import os
import tempfile
import zipfile
from pathlib import Path

import click

from cli_anything_inkstitch.errors import ProjectError, UserError
from cli_anything_inkstitch.output import emit


@click.group()
def colorway():
    """Colorways: one design sewn in several thread schemes."""


def _load_brand(name):
    from cli_anything_inkstitch.commands.brand import _load
    return _load(name)


def _get(prof, name):
    from cli_anything_inkstitch.embroidery import brand as br
    try:
        return br.get_colorway(prof, name)
    except KeyError as exc:
        raise UserError(str(exc.args[0])) from None


@colorway.command("add")
@click.option("--brand", "brand_name", required=True)
@click.option("--name", required=True, help="Colorway name, e.g. 'Navy on white'.")
@click.option("--thread", "threads", multiple=True, required=True,
              metavar="REF",
              help="Thread for the next slot, in sewing order: a brand thread's name or "
                   "number, PALETTE:NUMBER from a shipped palette, or NAME=#RRGGBB[@NUMBER]. "
                   "Repeatable; slot 1 is the first color the design sews.")
@click.option("--force", is_flag=True, help="Replace a colorway of that name.")
@click.pass_context
def colorway_add(ctx, brand_name, name, threads, force):
    """Save a colorway in a brand profile."""
    from cli_anything_inkstitch.embroidery import brand as br
    prof = _load_brand(brand_name)
    try:
        rows = [br.resolve_thread_ref(prof, ref, i + 1) for i, ref in enumerate(threads)]
        prof = br.set_colorway(prof, name, rows, force=force)
    except FileExistsError:
        raise UserError(f"colorway {name!r} exists in {prof['name']}; --force replaces it") \
            from None
    except ValueError as exc:
        raise UserError(str(exc)) from exc
    path = br.write_profile(prof)
    cw = br.get_colorway(prof, name)
    emit(ctx, {"brand": prof["name"], "colorway": cw, "path": str(path)},
         human=f"{prof['name']}: colorway {cw['name']} = "
               + ", ".join(t["name"] for t in cw["threads"]))


@colorway.command("remove")
@click.option("--brand", "brand_name", required=True)
@click.option("--name", required=True)
@click.pass_context
def colorway_remove(ctx, brand_name, name):
    """Delete a colorway from a brand profile."""
    from cli_anything_inkstitch.embroidery import brand as br
    prof = _load_brand(brand_name)
    _get(prof, name)
    prof = br.drop_colorway(prof, name)
    br.write_profile(prof)
    emit(ctx, {"brand": prof["name"], "removed": name,
               "colorways": [cw["name"] for cw in prof.get("colorways", [])]},
         human=f"removed {name} from {prof['name']}")


@colorway.command("list")
@click.option("--brand", "brand_name", required=True)
@click.pass_context
def colorway_list(ctx, brand_name):
    """A brand's colorways."""
    prof = _load_brand(brand_name)
    rows = prof.get("colorways", [])
    emit(ctx, {"brand": prof["name"], "colorways": rows},
         human="\n".join(f"{cw['name']}: " + ", ".join(
             f"{i + 1}={t['name']}" for i, t in enumerate(cw["threads"])) for cw in rows)
         or f"{prof['name']} has no colorways")


@colorway.command("slots")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.pass_context
def colorway_slots(ctx, project_path):
    """The design's color slots: distinct stitched colors in sewing order."""
    from cli_anything_inkstitch.commands._helpers import open_project
    from cli_anything_inkstitch.embroidery.colorways import design_slots
    with open_project(ctx, project_path) as (_proj, tree):
        if tree is None:
            raise ProjectError("project has no SVG attached")
        slots = design_slots(tree)
    emit(ctx, {"slots": slots},
         human="\n".join(f"{s['slot']}: {s['color']} ({len(s['ids'])} element(s))"
                         for s in slots) or "no stitched colors")


def _plan(tree, prof, cw):
    from cli_anything_inkstitch.embroidery import colorways as cws
    slots = cws.design_slots(tree)
    if not slots:
        raise UserError("the design has no stitched colors")
    try:
        warnings = cws.check_fit(slots, cw)
    except ValueError as exc:
        raise UserError(str(exc)) from exc
    return slots, warnings


@colorway.command("apply")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--brand", "brand_name", required=True)
@click.option("--colorway", "cw_name", required=True)
@click.option("--dry-run", is_flag=True)
@click.pass_context
def colorway_apply(ctx, project_path, brand_name, cw_name, dry_run):
    """Recolor the design itself in one colorway (one undo step).

    Use `colorway export` to write every colorway without touching the design.
    """
    from lxml import etree

    from cli_anything_inkstitch.commands._helpers import open_project, record
    from cli_anything_inkstitch.embroidery import brand as br
    from cli_anything_inkstitch.embroidery import colorways as cws
    from cli_anything_inkstitch.history import document_replace
    from cli_anything_inkstitch.svg.document import set_inkstitch_metadata

    prof = _load_brand(brand_name)
    cw = _get(prof, cw_name)
    with open_project(ctx, project_path, mutate=not dry_run) as (proj, tree):
        if tree is None:
            raise ProjectError("project has no SVG attached")
        slots, warnings = _plan(tree, prof, cw)
        before_xml = etree.tostring(tree.getroot()).decode("utf-8")
        rows = cws.recolor(tree, slots, cw, dry_run=dry_run)
        gpl = None
        if not dry_run:
            gpl = br.install_colorway_palette(prof, cw, ctx.obj.get("binary_override"))
            # lib/threads/catalog.py match_and_apply_palette reads this key
            set_inkstitch_metadata(tree, "thread-palette", br.colorway_palette_name(prof, cw))
            record(proj.history, f"colorway apply {prof['name']} / {cw['name']}",
                   document_replace(before_xml, etree.tostring(tree.getroot()).decode("utf-8")))
    emit(ctx, {"brand": prof["name"], "colorway": cw["name"], "dry_run": dry_run,
               "slots": rows, "merged_slots": cws.merged_slots(rows),
               "palette_file": str(gpl) if gpl else None, "warnings": warnings},
         human="\n".join([f"{'would apply' if dry_run else 'applied'} {cw['name']}:"]
                         + [f"  {r['slot']}: {r['from']} -> {r['thread']} {r['number']}"
                            for r in rows] + [f"warning: {w}" for w in warnings]))


@colorway.command("export")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--brand", "brand_name", required=True)
@click.option("--colorway", "cw_names", multiple=True,
              help="Colorway to export (repeatable; default: all of the brand's).")
@click.option("--formats", "fmts", required=True, help="Comma-separated, e.g. dst,pes.")
@click.option("--out-dir", required=True, type=click.Path(),
              help="Files go here as <design>_<colorway>.<format>.")
@click.option("--threadlist", is_flag=True, help="Also write <design>_<colorway>_threadlist.txt.")
@click.pass_context
def colorway_export(ctx, project_path, brand_name, cw_names, fmts, out_dir, threadlist):
    """Write the design once per colorway. The project is not changed.

    Each colorway is a recolored copy of the SVG exported by the engine's
    zip extension (one engine run per colorway), with thread-palette set to
    the colorway's own palette so formats that carry thread names (PES,
    threadlist) name its threads.
    """
    from lxml import etree

    from cli_anything_inkstitch.binary import require, run_extension_full
    from cli_anything_inkstitch.commands._helpers import open_project
    from cli_anything_inkstitch.embroidery import brand as br
    from cli_anything_inkstitch.embroidery import colorways as cws
    from cli_anything_inkstitch.engine_output import check_zip, decode_machine_file
    from cli_anything_inkstitch.project import require_absolute
    from cli_anything_inkstitch.svg.document import set_inkstitch_metadata

    out_dir = require_absolute(out_dir, "out-dir")
    formats = [f.strip().lower() for f in fmts.split(",") if f.strip()]
    if not formats:
        raise UserError("--formats is empty")
    prof = _load_brand(brand_name)
    chosen = [_get(prof, n) for n in cw_names] or list(prof.get("colorways") or [])
    if not chosen:
        raise UserError(f"brand {prof['name']!r} has no colorways (see `colorway add`)")
    # lib/extensions/zip.py Zip.__init__: --format-<ext> per format,
    # --format-threadlist for the thread list (same args `export zip` uses)
    args = {f"format-{f}": "true" for f in formats}
    if threadlist:
        args["format-threadlist"] = "true"
    args.update({"x-repeats": "1", "y-repeats": "1"})
    results = []
    with open_project(ctx, project_path) as (proj, tree):
        if tree is None:
            raise ProjectError("project has no SVG attached")
        binary = require(ctx.obj.get("binary_override"), proj.session)
        src = Path(proj.svg_path)
        stem = src.stem
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        for cw in chosen:
            slots, warnings = _plan(tree, prof, cw)
            copy = etree.ElementTree(etree.fromstring(etree.tostring(tree.getroot())))
            rows = cws.recolor(copy, slots, cw)
            br.install_colorway_palette(prof, cw, ctx.obj.get("binary_override"))
            set_inkstitch_metadata(copy, "thread-palette", br.colorway_palette_name(prof, cw))
            cslug = br.slug(cw["name"])
            # beside the original, so relative references resolve the same
            fd, tmp = tempfile.mkstemp(prefix=f".{stem}.colorway-", suffix=".svg",
                                       dir=str(src.parent))
            os.close(fd)
            try:
                copy.write(tmp, xml_declaration=True, encoding="utf-8")
                stdout, stderr = run_extension_full(binary, "zip", tmp, args=args,
                                                    capture_stdout=True)
            finally:
                os.unlink(tmp)
            requested = formats + (["threadlist"] if threadlist else [])
            check_zip(stdout, requested, stderr)
            z = zipfile.ZipFile(io.BytesIO(stdout))
            files = []
            for member in z.namelist():
                if member.endswith("_threadlist.txt"):
                    dest = Path(out_dir) / f"{stem}_{cslug}_threadlist.txt"
                else:
                    ext = member.rsplit(".", 1)[-1].lower()
                    if ext not in formats:
                        continue
                    dest = Path(out_dir) / f"{stem}_{cslug}.{ext}"
                dest.write_bytes(z.read(member))
                row = {"path": str(dest)}
                try:
                    d = decode_machine_file(str(dest))
                    row["stitches"] = d.get("stitches")
                    row["color_changes"] = d.get("color_changes")
                except ValueError:
                    pass
                files.append(row)
            results.append({"colorway": cw["name"], "slots": rows,
                            "merged_slots": cws.merged_slots(rows),
                            "files": files, "warnings": warnings})
    emit(ctx, {"brand": prof["name"], "out_dir": out_dir, "colorways": results},
         human="\n".join(f"{r['colorway']}: " + ", ".join(Path(f["path"]).name for f in r["files"])
                         for r in results))
