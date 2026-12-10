# P5-2 — snap traced colors to a thread palette

`python docs/evidence/P5-2/make_evidence.py` regenerates this (needs
colormath2, the engine's color library, and the engine's palette files).

The engine already has the rule: `ThreadPalette.nearest_color`
(lib/threads/palette.py) — CIE Lab through colormath2, then the thread with
the smallest `delta_e_cie1994(thread, color, K_L=2)` (textiles weighting;
the thread goes first, and CIE94 is not symmetric). The same rule names
threads in every export when `<metadata>` carries a `thread-palette`
(lib/threads/catalog.py apply_palette), and recolors elements in the
engine's Apply Palette extension — which only runs from its GUI.

`embroidery/thread_match.py` is that rule, vectorised. Against colormath2
itself, over every palette the engine ships (75) with 10 random colors
each: **750 of 750 picked the same thread**, ΔE equal to 6e-14.

`document apply-palette --palette NAME` is the extension, headless: same
elements (fill and stroke of each node; not clones, guide lines, hidden
ones; gradients reported as skipped), fill/stroke set to the thread's
color, palette name written to `<metadata>`. `document import-image
--palette NAME` does it at import. Engine test: the plan's color blocks are
the source colors before and the thread colors after.

The P5-1 badge (`badge_swatches.png`: source | thread, with ΔE94):

| palette | yellow #f2c230 | navy #203b68 | red #c62a28 |
|---|---|---|---|
| Madeira Polyneon | 1980, ΔE 2.1 | 1843, ΔE 3.5 | 1878, ΔE 0.5 |
| Isacord Polyester | 0703, ΔE 2.2 | 3644, ΔE 6.3 | 1720, ΔE 2.4 |
| Brother Embroidery | 208, ΔE 4.6 | 415, ΔE 5.2 | 800, ΔE 5.1 |

Two source colors that land on the same thread are reported as
`collisions` (they would sew as one color); none here.

Found on the way: `palettes_dir()` never found the installed palettes on
Linux. The engine's get_bundled_dir (lib/utils/paths.py) puts them beside
`bin/`, and our probe only looked inside it or in a macOS bundle. The same
gap was in `svg/commands.py _bundled_symbol`, so visual commands used our
stand-in symbol instead of the engine's. Both now probe that layout too.
