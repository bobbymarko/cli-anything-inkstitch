# P1-35 — digitize-lineart step 5 no longer moves the design off its ink

## Cause
Step 5 snapped the centerlines' bbox onto the ink's bbox. The engine's
`fill_to_stroke` output was already in place: measured before step 5, the
strokes' left/top edge sat at 10.5 source px on the 1x test image, exactly
the middle of the 6 px square outline (crop margin 8 px + 2.5). Snapping it
to 8 moved the whole design up-left by half the outer line's width: 3 px at
1x, ~7 px at 2x. At 2x that is past `ink_fraction`'s 3 px radius, so the eye
outline, the arc and two other real strokes scored as spurs and were deleted
(`base_2x_overlay_before.png`, red), and the sewn file lost half the ellipse
(`base_2x_sewn_before.png`).

## Fix
`lineart.stroke_offset` measures the offset by registering the strokes onto
the ink's distance field (`register_strokes`, the same method P1-24's
coverage pass uses), and step 5 applies only that. On all four control
images it measures (0, 0), so no shift is applied.

## Results (`coverage_controls_after.txt`, from `../P1-24/coverage_controls.py`)
| variant | before | after |
|---|---|---|
| base | 0 spurs; text reported; registration needed (3, 3) | 0 spurs; text reported; registration (0, 0) |
| no_text | nothing reported | nothing reported |
| text_free | text reported | text reported |
| base_2x | 4 real strokes deleted as spurs; eye outline 55.6% unstitched | 0 spurs; eye outline 0.0% unstitched; only the text reported |

Looked at the whole sewn design (`preview stitch-sim` of the exported DST):
`base_sewn_after.png`, `base_2x_sewn_after.png`. Every shape is sewn; the
text is the only loss, and the payload reports it.

Still wrong in `base_2x_sewn_after.png` (it was there before too): the
recovery pass stitches a chord across the thick eye ring. Logged as P1-36.

## Tests
- `TestDigitizeLineartEndToEnd`: the square's centerline must sit at
  10.5 ± 1 source px (old code: 8.0, fails).
- `TestUncoveredInkOnTheCommand::test_dropped_text_is_reported_and_nothing_else[2]`:
  the 2x image deletes no strokes and reports only the text (old code fails).
- `TestUncoveredInk::test_stroke_offset_measures_a_known_shift`.
