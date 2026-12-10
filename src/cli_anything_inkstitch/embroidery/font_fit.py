"""Which shipped fonts can sew a text inside a size box (P6-2).

A pre-digitized font only sews well between its min_scale and max_scale:
its satin spacing, underlay and pull compensation are physical mm, so
shrinking it past the range packs the columns and growing it past the range
opens them (font.json; the engine clamps to the range,
lib/extensions/batch_lettering.py setup_scale). A long name in a small box
can need a scale below the minimum. This module estimates, from font.json
alone (no SVG parsing, ~1 s for the 140 shipped fonts), the scale each font
would need, and suggests fonts that reach it inside their range.

Estimate, mirroring the engine's layout (lib/lettering/font.py):
* text case forced by "letter_case" (upper/lower), _get_word_glyphs;
* each character advances "horiz_adv_x"[char], else "horiz_adv_x_default",
  else the glyph's right edge (glyph.width + glyph.min_x, lib/lettering/
  glyph.py _process_bbox) read from the font SVG, only for the fonts and
  characters that need it; spaces "horiz_adv_x_space" (engine default 20);
* kerning_pairs keyed "a b", else legacy "ab", subtracted, _render_glyph;
* advances are px at scale 1 (96 px/in); the letter height is "size" mm.
Not modelled: each word's first glyph drops its left side bearing (min_x,
_render_line passes last_character=None) and the line ends at the last
glyph's ink, not its advance; both need every glyph's SVG bbox. Measured
against the engine's decoded files (21 fonts x 5 names at 100 %,
docs/evidence/P6-2/estimate_vs_engine.json): median 1.7 % wide, 92 of 105
within -3..+8 %, worst -6.2 % (Stebor "Jo Ann") and +14 % (two-letter
names). Good enough to rank fonts; suggest() keeps a WIDTH_MARGIN so a
narrow estimate doesn't offer a font that won't fit, and `font batch` then
renders and measures the top suggestion for real.

Missing glyphs are a range problem too: the engine sews the font's
default_glyph (often "�") in their place without an error.
"""

from __future__ import annotations

import json
from pathlib import Path

from cli_anything_inkstitch.embroidery.lettering import (
    _read_maybe_xz,
    shipped_fonts_dir,
)

PX_PER_MM = 96.0 / 25.4
# Kinds a lettering suggestion should not switch into unless the font asked
# about is one already: they sew as a different technique, not a different face.
# suggest() budgets width as if the estimate were this much narrow (worst
# measured: -6.2 %, docs/evidence/P6-2).
WIDTH_MARGIN = 1.07
TECHNIQUE_KEYWORDS = {"applique", "crossstitch", "running_stitch", "multicolor", "tartan",
                      "ripple", "monogram"}


def load_meta(font_dir: Path) -> dict | None:
    raw = _read_maybe_xz(Path(font_dir) / "font.json")
    if not raw:
        return None
    try:
        meta = json.loads(raw)
    except ValueError:
        return None
    meta["_dir"] = str(font_dir)
    meta["_id"] = Path(font_dir).name
    return meta


def catalog(binary: str | None) -> list[dict]:
    base = shipped_fonts_dir(binary)
    if not base:
        return []
    out = []
    for d in sorted(Path(base).iterdir()):
        if d.is_dir():
            m = load_meta(d)
            if m and m.get("size") and m.get("min_scale") and m.get("max_scale"):
                out.append(m)
    return out


def cased(meta: dict, text: str) -> str:
    case = (meta.get("letter_case") or "").lower()
    return text.upper() if case == "upper" else text.lower() if case == "lower" else text


def missing_glyphs(meta: dict, text: str) -> list[str]:
    have = set(meta.get("glyphs") or [])
    return sorted({c for c in cased(meta, text) if not c.isspace() and c not in have})


_UNIT_PX = {"": 1.0, "px": 1.0, "in": 96.0, "mm": PX_PER_MM, "cm": PX_PER_MM * 10,
            "pt": 96.0 / 72, "pc": 16.0}


def _user_unit_px(root) -> float:
    """px per user unit of an SVG root: width / viewBox width. The engine reads
    glyph paths through the document's correction transform (Glyph
    _process_group, get_correction_transform), so an mm-viewBox font
    (Bluenesia: 2 in wide, viewBox 50.8) measures in px only after this."""
    import re
    vb = (root.get("viewBox") or "").replace(",", " ").split()
    m = re.fullmatch(r"\s*([0-9.eE+-]+)\s*([a-z]*)\s*", root.get("width") or "")
    if len(vb) != 4 or not m or m.group(2) not in _UNIT_PX or not float(vb[2]):
        return 1.0
    return float(m.group(1)) * _UNIT_PX[m.group(2)] / float(vb[2])


def glyph_right_edges(meta: dict) -> dict[str, float]:
    """{glyph: right edge px} from the font's ltr SVG, the engine's advance when
    font.json gives none (glyph.width + glyph.min_x). Command connectors are
    skipped as the engine skips them (_process_bbox, CONNECTION_END). A glyph
    under a transform is left out: this reader ignores transforms. Cached on
    the meta dict."""
    if "_right_edges" in meta:
        return meta["_right_edges"]
    from lxml import etree

    from cli_anything_inkstitch.font_format.svg_build import _path_x_range
    out: dict[str, float] = {}
    raw = None
    for name in ("ltr.svg", "→.svg"):
        raw = _read_maybe_xz(Path(meta.get("_dir", "")) / name)
        if raw:
            break
    if raw:
        ink = "{http://www.inkscape.org/namespaces/inkscape}"
        root = etree.fromstring(raw, parser=etree.XMLParser(huge_tree=True))
        doc = _user_unit_px(root)
        for g in root.iter("{http://www.w3.org/2000/svg}g"):
            label = g.get(ink + "label") or ""
            if not label.startswith("GlyphLayer-"):
                continue
            if any(n.get("transform") for n in g.iter() if isinstance(n.tag, str)):
                continue
            rights = [_path_x_range(n.get("d"))[1]
                      for n in g.iter("{http://www.w3.org/2000/svg}path")
                      if n.get("d") and not n.get(ink + "connection-end")]
            if rights:
                out[label[len("GlyphLayer-"):]] = max(rights) * doc
    meta["_right_edges"] = out
    return out


def estimate_mm(meta: dict, text: str, scale: float = 1.0) -> tuple[float, float]:
    """(width, height) in mm of one line of text at this scale."""
    adv = meta.get("horiz_adv_x") or {}
    kern = meta.get("kerning_pairs") or {}
    upe = float(meta.get("units_per_em") or 100.0)
    default = meta.get("horiz_adv_x_default")
    default = float(default) if default is not None else None
    space = float(meta.get("horiz_adv_x_space") or 20)
    w, prev = 0.0, None
    for ch in cased(meta, text):
        if ch.isspace():
            w += space
            prev = None
            continue
        if prev is not None:
            k = kern.get(f"{prev} {ch}")
            w -= float(k if k is not None else kern.get(prev + ch, 0.0))
        a = adv.get(ch, default)
        if a is None:
            a = glyph_right_edges(meta).get(ch, upe / 2)
        w += float(a)
        prev = ch
    return w / PX_PER_MM * scale, float(meta["size"]) * scale


def needed_scale(meta: dict, text: str, max_w: float | None, max_h: float | None) -> float:
    w, h = estimate_mm(meta, text)
    return min(max_w / w if max_w and w else float("inf"),
               max_h / h if max_h and h else float("inf"))


def check(meta: dict, text: str, max_w: float | None, max_h: float | None) -> dict:
    """{scale (clamped), needed, limited_by: box|font_min|font_max, missing}."""
    need = needed_scale(meta, text, max_w, max_h)
    lo, hi = float(meta["min_scale"]), float(meta["max_scale"])
    scale = min(max(need, lo), hi)
    limited = "font_min" if need < lo else "font_max" if need > hi else "box"
    return {"needed_scale": round(need, 3), "scale": round(scale, 3), "limited_by": limited,
            "missing": missing_glyphs(meta, text)}


def suggest(fonts: list[dict], text: str, max_w: float | None, max_h: float | None,
            like: dict | None = None, count: int = 3) -> list[dict]:
    """Fonts that sew `text` inside the box within their own scale range, with
    every glyph. Ranked: same style keywords as `like` first, then the tallest
    letters they would sew at (easier to read)."""
    want = set(like.get("keywords") or []) if like else set()
    out = []
    for m in fonts:
        if like is not None and m["_id"] == like.get("_id"):
            continue
        kw = set(m.get("keywords") or [])
        if (kw & TECHNIQUE_KEYWORDS) - want:
            continue
        c = check(m, text, max_w / WIDTH_MARGIN if max_w else max_w, max_h)
        if c["missing"] or c["limited_by"] == "font_min":
            continue
        w, h = estimate_mm(m, text, c["scale"])
        style = len(kw & want) / len(kw | want) if (kw | want) else 0.0
        out.append({"font": m["_id"], "name": m.get("name"), "keywords": sorted(kw),
                    "est_scale_pct": int(c["scale"] * 100), "est_width_mm": round(w, 1),
                    "est_height_mm": round(h, 1), "style_match": round(style, 2)})
    out.sort(key=lambda r: (-r["style_match"], -r["est_height_mm"]))
    return out[:count]
