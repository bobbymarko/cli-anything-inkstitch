# P1-10 — text-to-satin twists "B" and "r": diagnosis (fix needs Ruky's decision)

## Where the defect comes from

`Br` at 6 mm, DejaVu Sans Bold, rendered with each later stage switched off
(`Br_variants_route_curves_onepass.png`): default, `--no-route`,
`--no-keep-curves`, `--no-one-pass`, and all three off. All five variants show
the same fan at B's waist and the same stray zigzag on the r. **Routing
(auto_satin), the bezier refit and one-pass ordering are ruled out.**

Each column as planned by `trace/glyph_columns.py plan_text` was compared with
what the command writes. They match. **The defect is in planning**
(`planned_columns_Br.png`, grey = glyph outline):

* **B1, upper bowl right side.** Its inner rail does not follow the counter's
  curve. It runs from the top right diagonally to the middle of the letter,
  (74.5, 21.8) → (67.2, 32.3), so the column overlaps B0 and the rungs fan
  through about 90°.
* **B4, lower bowl.** The rungs near the waist splay across the junction.
* **r.** The arm's column (r1) starts with its rail running down the stem's
  right edge, inside the stem. That thin overlapping sliver is the stray
  zigzag.

## Why the planner's own check passed them

For B the check said `plan_ok: True` and `crossed_pairs: 0`.

* `_crossed` / `_crossed_pairs` count only **consecutive** rungs that cross.
  A fold built up over several rungs, or a rail cutting through another
  column, is not counted.
* The overlap allowance is generous. B was allowed **48 mm²** and measured
  2.43 mm².

## A measurement of the real defect (`top_layer_crossings.py`)

The metric: engine stitches that cross a non-adjacent stitch of the same
column. Each satin is rendered alone (`preview generate --id`) from a copy with
every underlay off (`strip_underlay.py`; readers in
`lib/elements/satin_column.py` `contour_underlay`, `center_walk_underlay`,
`zigzag_underlay`).

Controls:

* With underlay left on, the healthy `wide_satin` scored 1067. The top layer
  crosses its own underlay, so the first version of the metric was wrong.
* With underlay off: `wide_satin` 0, `wide_split` 0, `tight_curves` snake 4 of
  809.

Reference `small_lettering` (`small_lettering_top_layer_crossings.txt`):

| letter / column | crossings | segments |
|---|---|---|
| B middle bar (fixture build) | **21** | 15 |
| "6" | **32** | 71 |
| "o", "o" (rings) | 12 each | 89 |
| "0" | 8 | 71 |
| all other columns | 0–2 | |

B1's fan and the r's sliver score 0 here, because they are overlap faults, not
crossings. Fixing the check needs both measures.

## What Ink/Stitch already provides

P1-9 made the 140 shipped fonts usable on Linux. **17 of them** can be set at
cap sizes (≤ 6.5 mm by size × minimum scale), including `small_font` (from
3.6 mm), `glacial_tiny` (2.8 mm) and `caffeine_tiny` (4.0 mm).

The same text in `small_font` (6 mm + 4 mm, `font compose`): **32 of 33
columns score 0 crossings**; one column scores 20 of 69 (likely the "6").
Export gives 1533 stitches with `engine_check` 0/0. See
`text_to_satin_vs_shipped_small_font.png` for the whole design, both ways.
Composed fonts still need `tools auto-satin` to route the travel between
letters, as compose's own note says.

## Options (Ruky to choose)

1. **Redesign the junction cutting in the planner** (`trace/glyph_columns.py`
   + `planner/`, ~6 k lines of tuned code), so bowls keep their inner rail on
   the outline and arms stop at the stem's edge. Large and risky. The
   reference design is the regression check.
2. **Make the planner's check catch these** (non-adjacent crossings, the top
   layer measured as above, a tighter overlap allowance). Letters that fail
   then fall back to the documented tatami fill. Small and safe, but small
   fill lettering looks worse than satin.
3. **Prefer Ink/Stitch's shipped lettering fonts for cap text**: point
   SKILL/docs at `font compose`, and keep text-to-satin for fonts Ink/Stitch
   doesn't ship. No new planner code. Limited to the 17 small-capable fonts.

Recommendation: **2 + 3**. Catch the bad letters now so nothing twisted ships
silently, and steer cap lettering to the hand-digitized fonts. Option 1 can be
its own task if TTF fonts at cap size matter to you.
