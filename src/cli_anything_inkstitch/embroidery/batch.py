"""Batch lettering: one machine file per name, each fitted to a size box (P6-1).

The lettering itself is the engine's: Ink/Stitch's Batch Lettering extension
(lib/extensions/batch_lettering.py BatchLettering) renders every text with
lib/lettering font.render_text and writes one file per text into a zip. It
takes ONE scale for the whole batch and clamps it to the font's
min_scale/max_scale (setup_scale), so it can't fit "BO" and "ALEXANDER" to
the same box. This module drives it twice:

1. measure: every name at one scale, decode each machine file's extents;
2. render: each name at the largest whole-percent scale that keeps the sewn
   design inside the box (names sharing a scale go in one engine call), and
   check the decoded extents again (pull compensation is physical mm, so
   size is only nearly proportional to scale: step down 1 % while over).

A name that only fits below the font's min_scale is sewn at min_scale and
reported as not fitting (the engine would clamp it anyway: satin params are
physical mm, so shrinking past the font's range packs the columns).

Engine contract (lib/extensions/batch_lettering.py __init__ / effect):
--text (texts joined by the separator; a literal "\\n" in the argument is a
newline), --separator (empty = newline), --font (font.json "name"),
--scale (int percent), --text-align left|center|right|block|letterspacing,
--trim off|line|word|glyph, --file-formats (comma list of pystitch
extensions or svg). Output: a zip on stdout, one file per non-empty text,
named f"{i:03d}-{alnum name[:8]}.{ext}" with i the text's index in --text
(generate_output_file), so files map back to names by that prefix.
"""

from __future__ import annotations

import csv
import io
import json
import math
import re
import tempfile
import zipfile
from pathlib import Path

from cli_anything_inkstitch.embroidery.lettering import _read_maybe_xz

# A blank px-unit document: the engine stitches everything in the SVG it is
# given, so the template must hold nothing but the lettering it adds.
BLANK_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" '
             'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
             'width="400mm" height="200mm" viewBox="0 0 1511.811 755.906">'
             '<g inkscape:groupmode="layer" id="layer1" inkscape:label="Layer 1"/></svg>')

ALIGNS = ("left", "center", "right", "block", "letterspacing")
TRIMS = ("off", "line", "word", "glyph")
FIT_SLACK_MM = 0.05          # decoded extents are 0.1 mm units: don't step down for rounding
MAX_STEPS = 5                # 1 % steps down after a render that came out over the box


def font_meta(font_dir: Path) -> dict:
    """name, size and scale range from a font directory's font.json."""
    raw = _read_maybe_xz(Path(font_dir) / "font.json")
    if not raw:
        raise ValueError(f"{font_dir} has no font.json")
    meta = json.loads(raw)
    return {"dir": str(font_dir), "name": meta.get("name") or Path(font_dir).name,
            "size": meta.get("size"),
            "min_scale": float(meta.get("min_scale") or 0.0) or None,
            "max_scale": float(meta.get("max_scale") or 0.0) or None}


def read_names(path: str | Path, column: str | None = None) -> list[str]:
    """Names from a text file (one per line) or a CSV (a header row; the
    named column, else the first). Blank entries are dropped."""
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig")
    if p.suffix.lower() == ".csv":
        rows = list(csv.reader(io.StringIO(text)))
        if not rows:
            return []
        header, body = rows[0], rows[1:]
        if column is None:
            idx = 0
        elif column in header:
            idx = header.index(column)
        else:
            raise ValueError(f"column {column!r} not in {header}")
        names = [r[idx] if idx < len(r) else "" for r in body]
    else:
        if column is not None:
            raise ValueError("--column only applies to a .csv file")
        names = text.splitlines()
    return [n.strip() for n in names if n.strip()]


def slug(name: str, limit: int = 32) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_")
    return s[:limit] or "name"


def clamp_pct(pct: float, meta: dict) -> int:
    lo = math.ceil(meta["min_scale"] * 100 - 1e-9) if meta.get("min_scale") else 1
    hi = math.floor(meta["max_scale"] * 100 + 1e-9) if meta.get("max_scale") else 10000
    return int(min(max(pct, lo), hi))


def run_engine(binary: str, texts: list[str], font_name: str, scale_pct: int,
               formats: list[str], align: str, trim: str) -> dict[int, dict[str, bytes]]:
    """One Batch Lettering call. Returns {index in texts: {ext: file bytes}}."""
    from cli_anything_inkstitch.binary import run_extension_full
    from cli_anything_inkstitch.engine_output import check_zip
    if any("\n" in t for t in texts):
        raise ValueError("a name can't contain a line break")
    with tempfile.TemporaryDirectory() as tmp:
        svg = Path(tmp) / "blank.svg"
        svg.write_text(BLANK_SVG, encoding="utf-8")
        args = {"text": "\\n".join(texts), "separator": "", "font": font_name,
                "scale": int(scale_pct), "text-align": align, "trim": trim,
                "file-formats": ",".join(formats)}
        out, err = run_extension_full(binary, "batch_lettering", str(svg), args=args,
                                      capture_stdout=True, timeout=600)
    names = check_zip(out, formats, err, extension="batch_lettering")
    zf = zipfile.ZipFile(io.BytesIO(out))
    files: dict[int, dict[str, bytes]] = {}
    for n in names:
        m = re.match(r"(\d{3})-.*\.([A-Za-z0-9]+)$", n) or re.match(r"(\d{3})\.([A-Za-z0-9]+)$", n)
        if not m:
            continue
        files.setdefault(int(m.group(1)), {})[m.group(2).lower()] = zf.read(n)
    missing = [i for i in range(len(texts)) if i not in files]
    if missing:
        from cli_anything_inkstitch.engine_output import EngineOutputError
        raise EngineOutputError("batch_lettering",
                                f"no file for {', '.join(repr(texts[i]) for i in missing)}", err)
    return files


def extents_mm(data: bytes, ext: str) -> dict:
    """Decoded size and stitch count of one machine file."""
    from cli_anything_inkstitch.engine_output import decode_machine_file
    with tempfile.NamedTemporaryFile(suffix="." + ext, delete=False) as f:
        f.write(data)
        path = f.name
    try:
        d = decode_machine_file(path, ext)
    finally:
        Path(path).unlink(missing_ok=True)
    bb = d.get("bounding_box") or {}
    return {"width_mm": bb.get("width_mm", 0.0), "height_mm": bb.get("height_mm", 0.0),
            "stitches": d.get("stitches", 0)}


def fits(ext: dict, max_w: float | None, max_h: float | None) -> bool:
    return ((max_w is None or ext["width_mm"] <= max_w + FIT_SLACK_MM)
            and (max_h is None or ext["height_mm"] <= max_h + FIT_SLACK_MM))


def batch(binary: str, names: list[str], meta: dict, *, max_w: float | None,
          max_h: float | None, formats: list[str], align: str = "center",
          trim: str = "off") -> list[dict]:
    """Fit and render every name. Returns one row per name:
    {name, scale_pct, fits, width_mm, height_mm, stitches, files: {ext: bytes}, warning?}."""
    if max_w is None and max_h is None:
        raise ValueError("give a maximum width or height")
    probe_fmt = "dst"
    want = list(dict.fromkeys([*formats, probe_fmt]))
    s0 = clamp_pct(100, meta)
    measured = run_engine(binary, names, meta["name"], s0, [probe_fmt], align, trim)
    target: dict[int, int] = {}
    over_min: dict[int, float] = {}
    for i in range(len(names)):
        e = extents_mm(measured[i][probe_fmt], probe_fmt)
        k = min((max_w / e["width_mm"]) if max_w and e["width_mm"] else math.inf,
                (max_h / e["height_mm"]) if max_h and e["height_mm"] else math.inf)
        pct = math.floor(s0 * k + 1e-9)
        target[i] = clamp_pct(pct, meta)
        if target[i] > pct:
            over_min[i] = pct
    rows: dict[int, dict] = {}
    pending = dict(target)
    for _step in range(MAX_STEPS + 1):
        if not pending:
            break
        by_scale: dict[int, list[int]] = {}
        for i, pct in pending.items():
            by_scale.setdefault(pct, []).append(i)
        nxt = {}
        for pct, idx in sorted(by_scale.items()):
            files = run_engine(binary, [names[i] for i in idx], meta["name"], pct, want, align, trim)
            for j, i in enumerate(idx):
                e = extents_mm(files[j][probe_fmt], probe_fmt)
                ok = fits(e, max_w, max_h)
                rows[i] = {"name": names[i], "scale_pct": pct, "fits": ok, **e,
                           "files": {k: v for k, v in files[j].items() if k in formats}}
                lo = clamp_pct(0, meta)
                if not ok and i not in over_min and pct - 1 >= lo:
                    nxt[i] = pct - 1            # pull comp made it a hair big: one step down
        pending = nxt
    for i, pct in over_min.items():
        rows[i]["fits"] = False
        rows[i]["warning"] = (
            f"fits only at {max(pct, 0)} %, below the font's minimum "
            f"{clamp_pct(0, meta)} %: sewn at the minimum, "
            f"{rows[i]['width_mm']:.1f} × {rows[i]['height_mm']:.1f} mm")
    for i, r in rows.items():
        if not r["fits"] and "warning" not in r:
            r["warning"] = (f"{r['width_mm']:.1f} × {r['height_mm']:.1f} mm is over the box "
                            f"after {MAX_STEPS} steps down")
    return [rows[i] for i in range(len(names))]
