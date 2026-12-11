"""`brand` command group: brand profiles (P6-3). Logic in embroidery/brand.py."""

from __future__ import annotations

import click

from cli_anything_inkstitch.errors import ProjectError, UserError
from cli_anything_inkstitch.output import emit


@click.group()
def brand():
    """Brand profiles: a brand's threads, lettering fonts and defaults."""


def _load(name):
    from cli_anything_inkstitch.embroidery import brand as br
    try:
        return br.load(name)
    except FileNotFoundError:
        known = [b["name"] for b in br.list_brands()]
        raise UserError(f"unknown brand {name!r}; known: {', '.join(known) or 'none'}") from None
    except (ValueError, KeyError, TypeError) as exc:
        raise UserError(f"brand {name!r} is not valid: {exc}") from exc


@brand.command("create")
@click.option("--name", required=True)
@click.option("--thread", "threads", multiple=True, metavar="NAME=#RRGGBB[@NUMBER]",
              help="A brand thread. Repeatable, in sewing preference order.")
@click.option("--catalog-thread", "catalog_threads", multiple=True, metavar="PALETTE:NUMBER",
              help="A thread from a shipped palette by its number, e.g. "
                   "'Madeira Polyneon:1743'. Repeatable.")
@click.option("--font-primary", default=None, help="Lettering font (shipped name or directory).")
@click.option("--font-secondary", default=None)
@click.option("--max-width-mm", type=float, default=None, help="Default box for `font batch`.")
@click.option("--max-height-mm", type=float, default=None)
@click.option("--context", "kvs", multiple=True, metavar="KEY=VALUE",
              help="Project context `brand apply` sets (keys of `document set-context`, "
                   "e.g. cap_style=structured). Repeatable.")
@click.option("--force", is_flag=True, help="Replace an existing profile of that name.")
@click.pass_context
def brand_create(ctx, name, threads, catalog_threads, font_primary, font_secondary,
                 max_width_mm, max_height_mm, kvs, force):
    """Save a brand profile."""
    from cli_anything_inkstitch.embroidery import brand as br
    from cli_anything_inkstitch.embroidery.palettes import read_palette
    rows = []
    try:
        for spec in threads:
            rows.append(br.parse_thread(spec, len(rows) + 1))
        for spec in catalog_threads:
            pal_name, _, number = spec.rpartition(":")
            pal = read_palette(pal_name.strip())
            if pal is None:
                raise ValueError(f"unknown palette {pal_name!r} (see `document list-palettes`)")
            hit = next((t for t in pal["threads"] if t["number"] == number.strip()), None)
            if hit is None:
                raise ValueError(f"{pal_name} has no thread {number!r}")
            rows.append(br.make_thread(hit["name"], hit["hex"], hit["number"]))
        context = {}
        for kv in kvs:
            k, sep, v = kv.partition("=")
            if not sep:
                raise ValueError(f"--context {kv!r}: expected KEY=VALUE")
            context[k.strip()] = v.strip()
        if context.get("cap_style"):
            from cli_anything_inkstitch.commands.document import CAP_STYLES
            if context["cap_style"] not in CAP_STYLES:
                raise ValueError(f"cap_style must be one of {', '.join(CAP_STYLES)}")
        fonts = {"primary": font_primary, "secondary": font_secondary}
        _check_fonts(ctx, fonts)
        path = br.save({"name": name, "threads": rows, "fonts": fonts,
                        "box": {"max_width_mm": max_width_mm, "max_height_mm": max_height_mm},
                        "context": context}, force=force)
    except FileExistsError:
        raise UserError(f"brand {name!r} exists; --force replaces it") from None
    except ValueError as exc:
        raise UserError(str(exc)) from exc
    prof = br.load(str(path))
    emit(ctx, {"brand": prof, "path": str(path)},
         human=f"saved {prof['name']}: {len(prof['threads'])} thread(s) -> {path}")


def _check_fonts(ctx, fonts):
    """A font the engine can't find would letter in nothing at batch time:
    resolve it now when the binary is installed."""
    from cli_anything_inkstitch.binary import discover
    binary = ctx.obj.get("binary_override") or discover()
    if not binary:
        return
    from cli_anything_inkstitch.embroidery.lettering import resolve_font
    for role, ref in fonts.items():
        if ref:
            try:
                resolve_font(ref, binary)
            except FileNotFoundError:
                raise ValueError(f"{role} font {ref!r} not found (see `font fonts`)") from None


@brand.command("list")
@click.pass_context
def brand_list(ctx):
    """Saved brand profiles."""
    from cli_anything_inkstitch.embroidery import brand as br
    rows = br.list_brands()
    emit(ctx, {"brands": rows, "dir": str(br.brands_dir())},
         human="\n".join(f"{r['name']} ({r['threads']} threads)" for r in rows) or "no brands")


@brand.command("show")
@click.argument("name")
@click.pass_context
def brand_show(ctx, name):
    """Print one brand profile."""
    prof = _load(name)
    emit(ctx, {"brand": prof},
         human="\n".join([prof["name"]] + [f"  {t['hex']} {t['name']} {t['number']}"
                                            for t in prof["threads"]]
                         + [f"  font {k}: {v}" for k, v in prof["fonts"].items()]
                         + [f"  colorway {cw['name']}: " + ", ".join(t["name"] for t in cw["threads"])
                            for cw in prof.get("colorways", [])]))


@brand.command("apply")
@click.option("--project", "project_path", type=click.Path(), default=None)
@click.option("--brand", "brand_name", required=True)
@click.option("--ids", default=None, help="Comma-separated element ids (default: all).")
@click.option("--dry-run", is_flag=True)
@click.pass_context
def brand_apply(ctx, project_path, brand_name, ids, dry_run):
    """Recolor a design in the brand's threads and set the brand's context.

    The brand's threads are installed as an Ink/Stitch thread palette
    (embroidery/brand.py install_palette) and every stitched color snaps to
    the nearest one, as `document apply-palette` does; the palette name goes
    into <metadata> so exports name the brand threads. The brand's context
    keys are merged into the project context. Undo: one step for the colors
    and metadata, one more for the context when it changed.
    """
    from lxml import etree

    from cli_anything_inkstitch.commands._helpers import open_project, record
    from cli_anything_inkstitch.embroidery import brand as br
    from cli_anything_inkstitch.embroidery.thread_match import apply_palette, collisions
    from cli_anything_inkstitch.history import document_replace
    from cli_anything_inkstitch.svg.document import set_inkstitch_metadata

    prof = _load(brand_name)
    if not prof["threads"]:
        raise UserError(f"brand {prof['name']!r} has no threads")
    pal = {"name": br.palette_name(prof), "threads": prof["threads"]}
    gpl = None if dry_run else br.install_palette(prof, ctx.obj.get("binary_override"))
    id_list = [s.strip() for s in ids.split(",") if s.strip()] if ids else None
    with open_project(ctx, project_path, mutate=not dry_run) as (proj, tree):
        if tree is None:
            raise ProjectError("project has no SVG attached")
        if id_list:
            from cli_anything_inkstitch.commands._helpers import require_ids
            require_ids(tree, id_list)
        before_xml = etree.tostring(tree.getroot()).decode("utf-8")
        out = apply_palette(tree, pal, ids=id_list, dry_run=dry_run)
        ctx_before = dict(proj.session.get("context") or {})
        ctx_after = {**ctx_before, **prof["context"]}
        if not dry_run:
            # lib/threads/catalog.py match_and_apply_palette reads this key
            set_inkstitch_metadata(tree, "thread-palette", pal["name"])
            proj.session["context"] = ctx_after
            record(proj.history, f"brand apply {prof['name']}",
                   document_replace(before_xml, etree.tostring(tree.getroot()).decode("utf-8")))
            if ctx_after != ctx_before:
                # session keys undo separately (session.py handles metadata_diff
                # entries on their own, not inside a multi patch)
                from cli_anything_inkstitch.commands.document import (
                    _record_session_change,
                )
                _record_session_change(proj, f"brand apply {prof['name']} (context)",
                                       {"context": ctx_before}, {"context": ctx_after})
    payload = {"brand": prof["name"], "palette": pal["name"],
               "palette_file": str(gpl) if gpl else None, "dry_run": dry_run,
               "colors": out["colors"],
               "changed": sum(1 for c in out["changes"] if c["from"] != c["to"]),
               "collisions": collisions(out["colors"]), "skipped": out["skipped"],
               "context": ctx_after}
    emit(ctx, payload, human=(
        f"{'would recolor' if dry_run else 'recolored'} {len(out['colors'])} color(s) in "
        f"{prof['name']} threads" + (f"; {len(payload['collisions'])} thread(s) now shared by "
                                     "several colors" if payload["collisions"] else "")))
