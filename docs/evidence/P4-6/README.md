# P4-6 — stitch angle flow (part 1: slanted column ends)

Ruky's decision (2026-12-10, from upstream #25's three options): for cap
lettering, slanted column ends **follow the slant** — the stitches at a V's
top, a Y's arms or a K's leg keep the end cut's angle — instead of squaring
off.

`--end-style` on `text-to-satin` and `shapes-to-satin`
(trace/glyph_columns.py `ease_end` `hold_mm`, `ease_letter_ends`):

- `path` (default): rungs keep the cut's angle for 4 mm (at most a quarter of
  the column), then smoothstep to square over ~15 mm. Where holding would fan
  or cross the stitches (a narrow point), the end is eased from the tip
  instead, or left as planned.
- `ease`: the turn starts at the tip (shapes-to-satin's default before P4-6).
- `engine`: the planner's rungs (text-to-satin before P4-6).

Rails never move, so outlines and the letter checks are unchanged. In
text-to-satin only free ends are changed; junction ends stay as planned.

Measure: median angle between stitches and the end cut over the last 4 mm of
each free slanted end (stitches interpolated between rungs as the engine
does). Letters AKMNVWXYZ at 20 mm:

| font | ends | engine | ease | path |
|---|---|---|---|---|
| DejaVu Sans Bold | 16 | 11.7° | 11.3° | 8.6° |
| DejaVu Sans | 19 | 17.7° | 7.0° | 0.0° |
| DejaVu Serif Bold | 12 | 10.2° | 3.1° | 0.0° |

DejaVu Sans Bold's remaining ends are narrow points (a W's or V's bottom, a
K's leg, an X's foot) where holding the cut fans the stitches; they keep the
planner's rungs.

Pictures (whole text, engine plan, top layer only, engine row above path
row): `DejaVuSans_engine_vs_path.png`, `VWAKXY_engine_vs_path.png`. The V's
bottom tangle is in both rows: it is the V point's junction, not the end
style. `make_evidence.py FONT TEXT OUT.png` regenerates them.

Tests: tests/test_end_style.py (known answer on a slanted bar, the V's free
ends, engine differential).
