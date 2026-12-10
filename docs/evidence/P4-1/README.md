# P4-1 — satin spacing from column width (`params auto-spacing`)

Rule (`embroidery/spacing.py`): one zigzag spacing per satin, from its median
width (a split satin by its split length). Narrow (< 1.5 mm) opens to 0.45 mm,
standard keeps the engine's 0.4 mm (left unset), wide (>= 7 mm) closes to
0.36 mm. Thread weight and a percentage shift it. Direction and percentages
from Hatch and Wilcom help; neither publishes its table, so the bands are
starting points for the sew-out.

Measured, `tools/evidence_compare.py`, DST, whole design:

* `small_lettering_compare.png`: all 31 columns are narrow (0.76–1.47 mm),
  1527 → 1432 stitches, trims 17 = 17, longest thread 3.01 = 3.01 mm. Same
  letters, same shapes.
* `wide_shape_compare.png`: the two 14 mm satins (the split one sews 7 mm,
  still the wide band) go to 0.36 mm, 2627 → 2706 stitches. The DST's
  `longest_stitch_mm` goes 7.09 → 11.87 only because pyembroidery cuts each
  14 mm stitch into jump + stitch pieces at other places; the engine plan's
  longest stitch is the same on both sides (14 mm).
* cap_logo, round_patch, tight_curves: every column is 1.6–4 mm, standard,
  nothing written.

The engine sews what is written: `tests/test_auto_spacing.py::TestEngineReadsIt`
measures the penetration pitch on a rail, first on hand-set 0.4 and 0.6 mm
(known answers), then before and after the command (0.4 → 0.45 narrow,
0.4 → 0.36 wide, within 3 %).

Found on the way: `validate lint` called the engine's half-stitch lock a
`stitch_short` run on small_lettering after the change. The lock goes out and
back at half a reference stitch clamped to 0.5–1.5 mm
(`lib/stitch_plan/lock_stitch.py half_stitch`, `get_direction_and_length`), so
a 0.56 mm last stitch made four 0.28 mm steps. Lint now skips that
out-and-back shape (`lint._half_stitch_lock`).
