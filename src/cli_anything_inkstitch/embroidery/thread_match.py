"""Nearest thread in a palette, decided the way the engine decides it.

The engine picks a thread with ``ThreadPalette.nearest_color``
(lib/threads/palette.py): every thread and the wanted color go to CIE Lab
through colormath2's ``convert_color(sRGBColor(..., is_upscaled=True),
LabColor)``, and the thread with the smallest
``delta_e_cie1994(thread_lab, color_lab, K_L=2)`` wins (``compare_thread_colors``;
K_L=2 is the textiles weighting).  The same nearest_color names the thread
blocks of every export when a thread palette is set
(lib/threads/catalog.py apply_palette) and drives the engine's GUI-only
"Apply Palette" extension (lib/extensions/apply_palette.py).

The conversion below is colormath2's, step for step, vectorised:
sRGB companding, its sRGB->XYZ matrix (color_objects.sRGBColor
conversion_matrices["rgb_to_xyz"], negative results clamped to 0 as
apply_RGB_matrix does), the RGB space's native D65 illuminant
(RGB_to_XYZ: target_illuminant defaults to native_illuminant, so no
adaptation), and XYZ_to_Lab with its CIE_E threshold and 7.787 slope.
CIE94 is not symmetric (S_C, S_H use the FIRST color's chroma), so the
thread goes first, as in compare_thread_colors.  tests/test_thread_match.py
checks every thread of several palettes against colormath2 itself.
"""

from __future__ import annotations

# colormath2 color_objects.sRGBColor.conversion_matrices["rgb_to_xyz"]
_RGB_TO_XYZ = ((0.412424, 0.357579, 0.180464),
               (0.212656, 0.715158, 0.0721856),
               (0.0193324, 0.119193, 0.950444))
# colormath2 color_constants.ILLUMINANTS["2"]["d65"]
_D65 = (0.95047, 1.00000, 1.08883)
_CIE_E = 216.0 / 24389.0
# lib/threads/palette.py compare_thread_colors: delta_e_cie1994(..., K_L=2);
# colormath2 defaults for the rest
_K_L, _K_C, _K_H, _K_1, _K_2 = 2.0, 1.0, 1.0, 0.045, 0.015


def lab(rgb):
    """(..., 3) 0-255 sRGB -> (..., 3) Lab, colormath2's arithmetic."""
    import numpy as np
    v = np.asarray(rgb, dtype=np.float64) / 255.0
    lin = np.where(v <= 0.04045, v / 12.92, ((v + 0.055) / 1.055) ** 2.4)
    xyz = np.clip(lin @ np.array(_RGB_TO_XYZ).T, 0.0, None)
    t = xyz / np.array(_D65)
    f = np.where(t > _CIE_E, np.cbrt(t), 7.787 * t + 16.0 / 116.0)
    return np.stack([116.0 * f[..., 1] - 16.0,
                     500.0 * (f[..., 0] - f[..., 1]),
                     200.0 * (f[..., 1] - f[..., 2])], axis=-1)


def delta_e94(lab1, lab2):
    """CIE94 with lab1 as the reference (its chroma sets S_C, S_H)."""
    import numpy as np
    lab1 = np.asarray(lab1, dtype=np.float64)
    lab2 = np.asarray(lab2, dtype=np.float64)
    c1 = np.sqrt((lab1[..., 1:] ** 2).sum(-1))
    c2 = np.sqrt((lab2[..., 1:] ** 2).sum(-1))
    d = lab1 - lab2
    dl, dc = d[..., 0], c1 - c2
    dh = np.sqrt(np.clip(d[..., 1] ** 2 + d[..., 2] ** 2 - dc ** 2, 0.0, None))
    sc = 1 + _K_1 * c1
    sh = 1 + _K_2 * c1
    return np.sqrt((dl / _K_L) ** 2 + (dc / (_K_C * sc)) ** 2
                   + (dh / (_K_H * sh)) ** 2)


def hex_to_rgb(h: str) -> tuple:
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) != 6:
        raise ValueError(f"not a #rrggbb color: {h!r}")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def nearest_threads(colors, threads):
    """For each rgb in colors, (index into threads, delta E94).

    threads: [{"hex": "#rrggbb", ...}] as embroidery/palettes.py returns
    them.  Ties go to the earlier thread, as min() does in the engine.
    """
    import numpy as np
    if not threads:
        raise ValueError("palette has no threads")
    t_lab = lab([hex_to_rgb(t["hex"]) for t in threads])        # (T, 3)
    out = []
    for c in colors:
        de = delta_e94(t_lab, lab(c)[None, :])                 # thread first
        i = int(np.argmin(de))
        out.append((i, float(de[i])))
    return out


# ---- the engine's Apply Palette, headless -------------------------------------

def _set_style(elem, prop: str, value: str) -> None:
    parts = [p for p in (elem.get("style") or "").split(";") if p.strip()]
    kept = [p for p in parts if p.split(":", 1)[0].strip() != prop]
    elem.set("style", ";".join(kept + [f"{prop}:{value}"]))


def _style(elem, prop: str):
    for part in (elem.get("style") or "").split(";"):
        if ":" in part:
            k, v = part.split(":", 1)
            if k.strip() == prop:
                return v.strip()
    return elem.get(prop)


def palette_targets(tree, ids=None):
    """[(elem, prop)] the engine's apply_palette would recolor.

    Mirrors lib/extensions/apply_palette.py over the elements
    node_to_elements makes (lib/elements/utils/nodes.py): a node with a
    fill paint (fill-opacity not 0) is a FillStitch -> its fill; a node with
    a stroke paint is a Stroke or SatinColumn -> its stroke; a node with
    both yields both.  Skipped as the engine skips them: display:none,
    clones (<use>: they take their source's color), marker objects
    (guide lines, has_marker), command connectors (all_addressable_elements
    already drops those and non-rendered containers).
    """
    from cli_anything_inkstitch.svg.document import all_addressable_elements
    from cli_anything_inkstitch.svg.elements import has_fill, has_stroke
    from cli_anything_inkstitch.trace.shape_prep import hidden
    want = set(ids) if ids else None
    out = []
    for elem in all_addressable_elements(tree):
        if want is not None and elem.get("id") not in want:
            continue
        tag = elem.tag.rsplit("}", 1)[-1]
        if tag in ("use", "image", "text") or hidden(elem):
            continue
        if any((_style(elem, m) or "none") != "none"
               for m in ("marker-start", "marker-mid", "marker-end")):
            continue        # lib/marker.py has_marker -> MarkerObject
        if has_fill(elem):
            out.append((elem, "fill"))
        if has_stroke(elem):
            out.append((elem, "stroke"))
    return out


def apply_palette(tree, palette: dict, ids=None, dry_run: bool = False):
    """Snap every stitched color to its nearest thread, as the engine would.

    palette: embroidery/palettes.read_palette() result.  Returns
    {"changes": [...], "colors": [...], "skipped": [...]}: one change per
    element property, one row per distinct source color (with the thread it
    became and delta E94), and properties left alone (gradients and other
    non-hex paints the engine handles differently or not at all).
    """
    from cli_anything_inkstitch.trace.shape_prep import normalize_color
    threads = palette["threads"]
    targets = palette_targets(tree, ids)
    sources, skipped = [], []
    for elem, prop in targets:
        c = normalize_color(_style(elem, prop))
        if c is None:
            skipped.append({"id": elem.get("id"), "property": prop,
                            "value": _style(elem, prop)})
        elif c not in sources:
            sources.append(c)
    match = dict(zip(sources, nearest_threads(
        [hex_to_rgb(c) for c in sources], threads))) if sources else {}
    changes = []
    for elem, prop in targets:
        c = normalize_color(_style(elem, prop))
        if c is None:
            continue
        i, _de = match[c]
        new = threads[i]["hex"]
        changes.append({"id": elem.get("id"), "property": prop,
                        "from": c, "to": new})
        if not dry_run and new != c:
            _set_style(elem, prop, new)
    colors = []
    for c in sources:
        i, de = match[c]
        t = threads[i]
        colors.append({"from": c, "to": t["hex"], "thread": t["name"],
                       "number": t["number"], "delta_e94": round(de, 2)})
    return {"changes": changes, "colors": colors, "skipped": skipped}


def collisions(colors) -> list:
    """Distinct source colors that landed on the same thread."""
    by_thread = {}
    for row in colors:
        by_thread.setdefault((row["thread"], row["number"]), []).append(row["from"])
    return [{"thread": t, "number": n, "from": fs}
            for (t, n), fs in by_thread.items() if len(fs) > 1]
