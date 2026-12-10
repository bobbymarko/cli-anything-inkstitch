# P1-9 — shipped fonts on Linux/Windows

## Problem

`embroidery/lettering.py shipped_fonts_dir` only looked for the macOS layout
(`…/Resources/fonts/src`). On the Linux release that meant:

* `font fonts` listed **0** fonts;
* `font compose --font small_font` could not resolve a shipped font;
* two `tests/test_lettering.py::TestShippedFonts` tests skipped.

## Engine reader

The engine looks in `lib/lettering/paths.py`, using
`get_bundled_dir("fonts") + "src"` from `lib/utils/paths.py`. In the frozen
binary, `get_bundled_dir` is:

* `_MEIPASS/..` on Linux and Windows. The executable sits in `<extension>/bin`,
  so the fonts are in `<extension>/fonts/src`.
* `_MEIPASS/../Resources` on macOS.

Our lookup now checks the Linux/Windows candidate first, then the macOS walk it
had before (kept for backward compatibility).

## Result (`before_after.txt`)

| | before | after |
|---|---|---|
| `font fonts` (Linux, Ink/Stitch 3.3.0) | 0 | 140 |
| `TestShippedFonts` | 2 skipped | 2 passed |
| `font compose --font small_font --text "Ruky Caps" --height-mm 8` | font not found | 15 elements, 68 mm wide, exports 1109 stitches, `engine_check` 0/0 |

`small_font_ruky_caps_plan.png` is the whole rendered stitch plan of that
compose.

The Windows layout was not run here (no Windows machine). It follows the same
`get_bundled_dir` branch as Linux and is covered by a layout unit test
(`TestShippedFontsLayout`).
