"""What to call a design in the editor (header, tab, Open designs list, download names).

Bob, 2026-12-05: "right now every project is art.svg". Agents keep each design in its own folder with a fixed
file name (art.svg), so the file name says nothing. Order: an explicit project title (p.json "title"), else the SVG's
name unless it is a generic one, else the folder it lives in.
"""
from __future__ import annotations

import re
import unicodedata
from pathlib import Path

GENERIC = {"art", "artwork", "design", "untitled", "output", "out", "preview", "main", "index", "drawing", "image",
           "temp", "tmp", "new", "file", "p", "project"}


def display_name(svg_path: str | None, project: dict | None = None) -> str:
    title = (project or {}).get("title")
    if isinstance(title, str) and title.strip():
        return title.strip()
    if not svg_path:
        return "Untitled"
    p = Path(svg_path)
    if p.stem.lower() not in GENERIC:
        return p.stem
    for parent in p.parents:
        if parent.name and parent.name.lower() not in GENERIC | {"inkstitch", "svg", "designs", "work"}:
            return parent.name
    return p.stem


def file_stem(svg_path: str | None, project: dict | None = None) -> str:
    """display_name made safe for a download file name: ASCII only, since it goes into a
    Content-Disposition header that http.server encodes as latin-1 (a title like "Łódź" crashed Export)."""
    ascii_name = unicodedata.normalize("NFKD", display_name(svg_path, project)).encode("ascii", "ignore").decode()
    s = re.sub(r"[^A-Za-z0-9.\- ]+", "_", ascii_name).strip(" ._")
    return s or "design"
