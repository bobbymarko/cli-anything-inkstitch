# P1-24 — digitize-lineart reports ink it did not stitch

## Cause
`uncovered_ink_components` (trace/lineart.py) judges whole ink components
against a fixed 9 px mask. In `docs/evidence/P1-8/test_image.png` the
"Ruky" text touches the triangle, so R, k and y belong to the triangle's
component (81% covered) and were never judged on their own. The "u" is its
own component but stray centerline fragments "covered" 50% of it (limit
0.4). Nothing was reported, and the payload's only verdict was `gate_ok: true`
(the gate checks stitchability of what was made, not what was left out).

## Fix
`lineart.uncovered_ink` judges each ink pixel:
- covered when a stroke passes within the mark's local half-thickness
  (`local_half_thickness`) + `UNCOVERED_SLACK_PX`, after `register_strokes`
  finds the offset that puts the strokes on the ink's medial axis;
- leftovers within `UNCOVERED_GROUP_GAP_MM` form one patch;
- a patch is reported when it is at least `UNCOVERED_MIN_MM2` **and** reaches
  past stitched ink by more than `UNCOVERED_MIN_DEPTH_RATIO` (2) x its
  half-thickness, i.e. more than a full line width.

`tools digitize-lineart` payload gains `uncovered_ink: [{bbox_mm, area_mm2}]`
and `coverage_ok`; human mode prints a warning; the overlay PNG paints
uncovered ink magenta. Reported, not blocking: `gate_ok` keeps its meaning.

## Controls (`coverage_controls.py` → `coverage_controls.txt`)
The test image is drawn from code (`variants.py`), so each shape's pixels
are known exactly by drawing it alone; the control crop is asserted to
reproduce the command's raster byte for byte.

| variant | reported | expected |
|---|---|---|
| base (P1-8 image, 80 mm) | 3 patches, all on the text | the dropped letters |
| no_text | nothing (`coverage_ok: true`) | nothing |
| text_free (text clear of shapes) | 1 patch on the text | the text |
| base_2x (drawn at 2x) | 3 text patches + 47.6 mm² on the eye outline | see below |

**base_2x is a true positive, not a false one** (the earlier WIP note called
it a false positive). At 2x, step 5's bbox alignment shifts every centerline
~7 px up-left, past `ink_fraction`'s 3 px radius, so the eye outline and arc
are deleted as spurs (red in `base_2x_overlay.png`) and the recovery pass
only partly redraws them (blue). The exported DST (`base_2x_sewn.png`,
`preview stitch-sim`) has no right half of the eye outline. The step-5 defect
is logged as its own task (P1-35).

`base_overlay.png` / `base_sewn.png`: the 1x run. Everything but the text is
sewn; the payload names the text.

## Corner nubs (`corner_nub_overlay_4x.png`)
The first version (area test only) reported a 1.02 mm² patch at the
square/diagonal corner of the existing end-to-end test drawing: the
diagonal's butt end pokes past the square and the centerline rounds the
corner. At 100 mm the same nub is 4.08 mm², so no area threshold separates
it. Its reach past stitched ink is 2 px at half-thickness 2; every dropped
letter piece reaches 7-11 px at half-thickness 1-2 (base) and 24-54 px at
2-3 (base_2x), the lost ellipse 189 px. Ratio 2 sits in that gap.

## Tests
`tests/test_lineart.py::TestUncoveredInk` (synthetic rasters: merged mark
reported where the old pass reports nothing, registration, resolution
independence, nub vs missing run, half-thickness) and
`TestUncoveredInkOnTheCommand` (real vtracer + engine: base reports only the
text, no_text reports nothing). The existing end-to-end test now also asserts
`uncovered_ink == []` on a fully stitched drawing.
