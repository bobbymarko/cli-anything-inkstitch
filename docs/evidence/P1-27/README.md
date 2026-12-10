# P1-27 — a glyph plans the same wherever it sits on the line

## Cause
Not a grid: the planner is numerically sensitive to translation. Feeding
`letter_strokes` the same DejaVu Sans Bold "B" outline shifted by 0, 0.5, 2.3,
3.155, -4.776 and 100 mm gave identical strokes, but a 5.1 mm shift gave
different ones (float rounding flips a discrete choice), and `plan_text` also
shifts every glyph vertically to centre the line's ink box.

## Fix
`plan_text` plans each glyph in its own font frame (the outline exactly as
`glyph_outline` returns it) and then moves the planned columns, outline and
the check's `bare_patches` positions into place (`_shifted`). The same glyph
now always gets the same planner input. The `merge_joins` path (script fonts,
joined letters planned as one shape) is unchanged.

## Results (`column_areas_by_position.py`, column areas in mm², 6 mm)
| text | before | after |
|---|---|---|
| B | 10.68 / 3.12 / 7.24 / 3.96 / 2.24 | same |
| Br | 11.72 / 4.22 / 2.24 / 3.98 / 2.42 | 10.68 / 3.12 / 7.24 / 3.96 / 2.24 |
| xB | 10.68 / 7.24 / 2.22 / 3.96 / 2.24 | same as B |
| xxB, iB | 11.72 / 4.22 / ... | same as B |

On `small_lettering`'s texts ("Brooklyn NY" 6 mm, "EST 2026" 4 mm), every
letter keeps its pass/fail. Only the "B" plan changes (stacked share 0.655 →
0.406; it still fails `flag_stacked` and falls back to fill, as before) and
the two "o"s by 0.01 mm². The committed fixtures are not rebuilt.

Test: `tests/test_glyph_columns.py::TestTranslationInvariance` (fails on the
old code at "Br").
