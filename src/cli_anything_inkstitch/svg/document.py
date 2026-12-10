"""SVG document loader and atomic writer."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

from lxml import etree

from cli_anything_inkstitch.errors import ProjectError
from cli_anything_inkstitch.svg.attrs import SVG_NS, ensure_inkstitch_namespace


# The engine's current document version: lib/update.py INKSTITCH_SVG_VERSION
# (pinned to the source by tests/test_svg_version.py; CLAUDE.md rule 2). Was
# hand-written as 3 while the engine moved to 4, so every document this CLI
# opened was "outdated" to the engine (P1-30).
INKSTITCH_SVG_VERSION = 4
_INK_NS = "http://inkstitch.org/namespace"
# What an unversioned document that already carries Ink/Stitch params gets.
# The engine treats such a file as legacy (version 0) and asks the user before
# upgrading it (lib/update.py automatic_version_update -> RequestUpdate, a GUI
# dialog that fails headless). Stamping 3 keeps this CLI's earlier behaviour
# for those files: the engine still runs its 3 -> 4 upgrade (_update_to_four:
# auto_fill -> tatami_fill, legacy fill, fill stitch length 3).
LEGACY_UNVERSIONED_STAMP = 3


def parse_svg(path: str | Path):
    """Parse an SVG file and verify the root element, with no normalization.

    Shared primitive: project SVGs go through load_svg (which also stamps the
    inkstitch namespace + version marker); font SVGs use this directly because
    they manage their own version marker and formatting.
    """
    p = Path(path)
    if not p.exists():
        raise ProjectError(f"SVG not found: {path}")
    parser = etree.XMLParser(remove_blank_text=False, huge_tree=True)
    try:
        tree = etree.parse(str(p), parser)
    except etree.XMLSyntaxError as e:
        raise ProjectError(f"failed to parse SVG {path}: {e}") from e
    root = tree.getroot()
    if not root.tag.endswith("}svg") and root.tag != "svg":
        raise ProjectError(f"file is not an SVG document: {path}")
    return tree


def load_svg(path: str | Path):
    tree = parse_svg(path)
    # Pass the tree (not just root) so _setroot can replace the root with
    # one that has xmlns:inkstitch. Otherwise inkstitch:* attrs added later
    # serialize with per-element nsN: prefixes instead of `inkstitch:`.
    ensure_inkstitch_namespace(tree)
    _ensure_inkstitch_version(tree.getroot())
    return tree


def _ensure_inkstitch_version(root) -> None:
    """Stamp inkstitch_svg_version into <metadata> if absent.

    The compiled inkstitch binary shows a blocking GUI dialog on SVGs that lack
    this marker (the "Unversioned Ink/Stitch SVG file detected" prompt). We pre-stamp
    it so headless runs are never blocked.

    Uses localname matching: after lxml round-trips the SVG, child elements of
    <metadata> inherit the default SVG namespace, so a plain find("inkstitch_svg_version")
    misses them. Checking by localname avoids duplicate entries.
    """
    ns = root.nsmap.get(None) or "http://www.w3.org/2000/svg"
    metadata = root.find(f"{{{ns}}}metadata")
    if metadata is None:
        metadata = etree.SubElement(root, f"{{{ns}}}metadata")
        root.insert(0, metadata)
    # Keep at most one. The engine reads the FIRST match in document order
    # (lib/update.py: findone("//*[local-name()='inkstitch_svg_version']"))
    # but writes its own as inkstitch:inkstitch_svg_version (lib/metadata.py
    # InkStitchMetadata._find_item). A document this CLI stamped before
    # P1-30 can hold both: our stale plain "3" first, the engine's "4" after
    # it, so the engine re-ran its upgrade on every call. The engine-written
    # one is the current one: keep it.
    existing = [c for c in metadata.iter()
                if isinstance(c.tag, str) and etree.QName(c.tag).localname == "inkstitch_svg_version"]
    keep = next((c for c in existing if etree.QName(c.tag).namespace == _INK_NS),
                existing[0] if existing else None)
    for dup in existing:
        if dup is not keep:
            dup.getparent().remove(dup)
    if not existing:
        # written the way the engine writes it (lib/metadata.py _find_item:
        # inkex.addNS(name, "inkstitch"))
        el = etree.SubElement(metadata, f"{{{_INK_NS}}}inkstitch_svg_version")
        # lib/update.py update_inkstitch_document: an unversioned document
        # with no Ink/Stitch attribute at all is a new document and gets the
        # current version with no update. Stamping an older version made the
        # engine "upgrade" every new document on its first run: it reported
        # a change that wasn't one and wrote max_stitch_length_mm="3" onto
        # every fill (_update_to_four), so fills sewed at 3 mm, not the
        # engine's 4 mm default (P1-30).
        el.text = str(LEGACY_UNVERSIONED_STAMP if _has_inkstitch_params(root)
                      else INKSTITCH_SVG_VERSION)



def _has_inkstitch_params(root) -> bool:
    """The engine's own test for a non-new document (lib/update.py
    update_inkstitch_document search_string): an element in the Ink/Stitch
    namespace, an attribute in it, or a legacy embroider_* attribute."""
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        if etree.QName(el).namespace == _INK_NS and etree.QName(el).localname != "inkstitch_svg_version":
            return True
        for name in el.attrib:
            q = etree.QName(name)
            if q.namespace == _INK_NS or (q.namespace is None and name.startswith("embroider_")):
                return True
    return False


def write_svg_atomic(tree, path: str | Path, *, pretty: bool = False) -> str:
    """Write tree to path atomically (.tmp + rename). Returns the file's sha256."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tree.write(str(tmp), xml_declaration=True, encoding="utf-8", pretty_print=pretty)
    os.replace(tmp, p)
    return sha256_of(p)


def save_svg(tree, path: str | Path) -> str:
    """Write tree to path atomically. Returns the new sha256 of the saved file."""
    return write_svg_atomic(tree, path, pretty=False)


def sha256_of(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def find_by_id(tree, svg_id: str):
    root = tree.getroot()
    matches = root.xpath(f"//*[@id=$id]", id=svg_id)
    if not matches:
        return None
    return matches[0]


def all_addressable_elements(tree):
    """Iterate elements that could be embroidery targets.

    Two classes of lookalikes are excluded to match what the engine
    actually stitches (FINDINGS-stitch-geometry.md Bugs 2+3):
    * contents of defs/symbol/marker/... — the engine's own
      <symbol id="inkstitch_trim"> icon glyphs are styled paths that read
      exactly like design fills but are template data the engine never
      traverses (they showed up as `auto_fill: 2` in a zero-fill design);
    * command-connector paths (inkscape:connection-start/-end — engine
      reader inkstitch/lib/commands.py is_command): stroked, fill-less,
      classified running_stitch, addressable via params set… and never
      stitched. Command plumbing belongs to the `commands` group, not
      element enumeration.
    """
    from cli_anything_inkstitch.svg.attrs import (
        in_nonrendered_container,
        is_command_connector,
    )
    root = tree.getroot()
    tags = {"path", "rect", "circle", "ellipse", "line", "polygon", "polyline", "use", "image", "text"}
    for elem in root.iter():
        if not isinstance(elem.tag, str):
            continue
        local = etree.QName(elem.tag).localname
        if local in tags and not is_command_connector(elem) \
                and not in_nonrendered_container(elem):
            yield elem


def get_label(elem) -> str | None:
    """Resolve a human label: inkscape:label, then <title>, then None."""
    for k, v in elem.attrib.items():
        if isinstance(k, str) and k.endswith("}label"):
            return v
    for child in elem:
        if etree.QName(child.tag).localname == "title" and child.text:
            return child.text.strip()
    return None


# --- inkstitch metadata helpers -------------------------------------------
#
# Inkstitch stores per-document settings (thread palette, default min stitch
# length, etc.) as JSON-encoded children of <svg>/<metadata>. The tag uses
# the inkstitch namespace, e.g.
#   <inkstitch:thread-palette>"Madeira Polyneon"</inkstitch:thread-palette>
# Mirrors the format produced by inkstitch/lib/metadata.py InkStitchMetadata.

import json as _json  # noqa: E402

from cli_anything_inkstitch.svg.attrs import INKSTITCH_NS  # noqa: E402


def _metadata_node(root):
    """Find or create the <metadata> child of the SVG root."""
    ns = root.nsmap.get(None) or SVG_NS
    md = root.find(f"{{{ns}}}metadata")
    if md is None:
        md = etree.SubElement(root, f"{{{ns}}}metadata")
        root.insert(0, md)
    return md


def set_inkstitch_metadata(tree, name: str, value) -> None:
    """Set an inkstitch metadata value (JSON-encoded child of <metadata>).

    Idempotent: if the key already exists, its text is replaced rather than
    a duplicate added. Pass `value=None` to remove the key.
    """
    root = tree.getroot()
    md = _metadata_node(root)
    tag = f"{{{INKSTITCH_NS}}}{name}"
    item = md.find(tag)
    if value is None:
        if item is not None:
            md.remove(item)
        return
    if item is None:
        item = etree.SubElement(md, tag)
    item.text = _json.dumps(value)


def get_inkstitch_metadata(tree, name: str):
    """Read an inkstitch metadata value. Returns None if absent or unparseable."""
    md = tree.getroot().find(f"{{{tree.getroot().nsmap.get(None) or SVG_NS}}}metadata")
    if md is None:
        return None
    item = md.find(f"{{{INKSTITCH_NS}}}{name}")
    if item is None or item.text is None:
        return None
    try:
        return _json.loads(item.text)
    except (ValueError, TypeError):
        return None
