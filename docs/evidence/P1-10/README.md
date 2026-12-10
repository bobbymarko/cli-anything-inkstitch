# P1-10 — text-to-satin twists "B" and "r"

The first part of this file is the diagnosis (before Ruky's decision). Ruky chose options 2 + 3 on 2026-12-10; what was built is in **Fix** at the end. Option 1 is P1-26.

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


---

# Fix: options 2 + 3 (2026-12-10)

## What the twisted "B" really is

Sewn one column at a time with underlay off (`B_6mm_columns_sewn.png`), the "B" turns out not to be one twisted column. **Two columns are laid over the same part of the bowl**, and their stitches cross at an angle. The rung-level checks can't see this: each column on its own has no crossed rungs and no folded spans (checked: 0 inverted spans in every column of "Brooklyn NY" / "EST 2026").

## The detector: `trace/glyph_columns.py stacked_columns` / `flag_stacked`

For each pair of a letter's columns, it measures how much of the **smaller** column the larger one covers (each column's area is the union of its rung-to-rung quads). Crossings are skipped: if the smaller column comes out on both sides of the larger one (two leftover pieces), it is a bar through a stem, which is sewn that way on purpose. `plan_text` (and the `--merge-joins` path) fails a letter when a column is **more than 35% on top of another, with an overlap of at least 0.5 mm²**. text-to-satin then uses its existing `--fallback`: tatami fill by default. The payload gives the reason in the letter's `error`, plus `stacked_share`. Without `--json`, a `warning:` line names the letter and points to `font compose`.

## How the thresholds were chosen (`survey/`)

`survey/survey.py` planned A–Z a–z 0–9. The first pass covered 4 fonts at 6 mm; the second covered 7 fonts at 6 and 4 mm. That is 1,116 glyph plans in 10 fonts: DejaVu Sans Bold, DejaVu Serif, Liberation Sans Bold, Liberation Serif, Inter Bold, Inter Regular, FreeSans, Nimbus Sans Bold, Caladea, C059 Bold. Results: `survey/stack_*.json`. Re-running the script reproduces them (DejaVu Sans Bold: 124 of 124 identical).

Inspected by eye (`survey/flagged_*.png`, `survey/near_threshold.png`; plan columns over the outline):

* Everything above 0.40 with a real overlap was a stacked-column defect. Examples: the "B" bowl; both "Q" tails running along the ring; "G" and "R" junctions; Caladea "y" (a column laid diagonally across two others); C059 "U", "n", "u", "R", "J"; doubled serifs in Liberation Serif "B" and "P".
* A DejaVu "f" hook into its bar, an ordinary junction, scores 0.27. **0.35** sits between.
* Serif fonts tuck a small serif column under the stem. That is the usual hand-digitized junction, overlapping 0.1–0.4 mm². The defects overlapped 0.5–7 mm². Without an area gate, a 0.01 mm² sliver in Caladea "W" scored 1.0. Hence the gate: **0.5 mm²**, about one junction square of a 0.7 mm column.
* With both rules, **23 distinct glyphs** are flagged (26 plans; DejaVu Sans Bold was in both passes). I looked at 22 of them; all 22 were real planning defects. C059 Bold "P" was not inspected. C059 "H" and "I" are borderline: a serif column stacked on the full stem.
* **Known misses:** Nimbus Sans Bold "B" (0.31) is a real stacked waist that scores under the line. The "r" sliver from the diagnosis is not caught either: its overlap is 0.1 mm² and its share 0.05. The C059 fonts are planned badly throughout; most of that font fails at cap sizes.
* The same glyph plans differently depending on its position on the line: DejaVu "B" scores 0.41 alone, 0.50 in "Br", 0.83 after an "x". Every one fails, but the margin when "B" is alone is small. Logged as P1-27.

Controls in `tests/test_stacked_columns.py`:
* synthetic columns: a column laid on another (flagged); a bar through a stem (not flagged); a 0.4 mm² tuck (not flagged); a 0.14 share junction (not flagged);
* DejaVu Sans Bold H I l o E N k n at 6 mm still pass.

## A defect hiding in an existing test

`tests/test_glyph_columns.py` planned DejaVu "E" at 20 mm and asserted the plan was OK. It is not. The stem column fans out across the middle arm, under the arm's own column (`survey/E_20mm_vs_6mm_plan.png`). Sewn, the stem's stitches run straight across the arm's (`survey/E_20mm_sewn_underlay_off.png`). At 15 and 30 mm the same "E" plans cleanly. The structure test now uses 30 mm. The routing test keeps 20 mm with `--fallback satin`, so it still exercises the same columns. A new test pins the 20 mm "E" as flagged.

## Reference designs

`small_lettering.svg` was rebuilt with the new code (`reference_designs.py build small_lettering`): "B" now falls back to fill, and every other letter is unchanged. `after/` was rendered from that rebuilt fixture. **The rebuilt fixture is not committed.** `tests/test_reference_designs.py::test_baseline_was_taken_from_the_current_fixtures` requires the baseline to be re-recorded in the same change, and that would replace the "before" the P1-7 gate compares against. Rebuilding the fixtures belongs to the gate (Ruky's call). `after/` vs `baseline/`, plan numbers:

| | before | after |
|---|---|---|
| small_lettering stitches | 1529 | 1527 |
| jumps / trims | 18 / 16 | 18 / 16 |
| longest stitch | 3.43 mm | 3.00 mm |
| other four designs | — | CSV byte-identical |

`small_lettering_before_after.png` (top: before, bottom: after) shows the whole design. The tangled "B" is now a tatami fill with both counters open, and nothing else moved. The "r" zigzag is still there (see the misses above).

## Option 3

The skills now point small cap lettering to the shipped Ink/Stitch fonts first: `skills/embroidery-digitization/SKILL.md` ("Small lettering" Q&A) and the `text-to-satin` row of the CLI skill. text-to-satin's warning says the same. No new code was needed: `font fonts` / `font compose` already exist and work on Linux since P1-9.
