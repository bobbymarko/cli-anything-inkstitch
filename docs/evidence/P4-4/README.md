# P4-4 — rung suggestions with a preview

`tools suggest-rungs --preview rungs.png` draws each fill with its proposed
rungs, whole shapes on one canvas, for approval before `fill-to-satin`.

The first preview, on wide_shape's 14 mm band `wide_fill`
(`wide_fill_rungs_before.png`), showed 45 rungs, many crossing each other and
running into the band's corners. Fixed so far:

* lengths are in mm (`--spacing-mm`); they were document units, so a
  mm-unit document got 3.78x sparser rungs and a coarser skeleton;
* the bend that places a rung is measured from the last rung, not summed over
  pixel steps (the jitter fired a rung at nearly every 1 mm: 48 on a 40 mm
  half ring, now 7 to 9);
* branch ends whose width falls under 0.75 of the branch median (a run into
  a corner) get no rungs;
* a rung that meets the outline more than 25 deg off square, or crosses an
  earlier rung, is dropped.

* one local half-width more is skipped past that trim, since the axis is
  still bending toward the end cap there;
* a rung whose ends land within min_spacing of another rung's ends on the
  outline is dropped (two rungs meeting on an edge fan the stitches).

`wide_fill_rungs_after.png`: 4 rungs, square to the band and apart.

`wide_fill_converted_old_vs_new_rungs.png`: the engine's `fill-to-satin` on
wide_fill, driven by the previous rungs (left, 5 rungs, two meeting on the
right edge) and the new ones (right), whole design, DST. The old set fans the
stitches in two places. The new satin turns with the band. Measured as the
total turning of the stitch direction along the satin: 104 deg old, 37 deg
new, against the band's own bend of about 40 deg
(tests/test_suggest_rungs.py::TestFatShapes, which fails on the old code).
The new satin's only gate finding is `width_max`: the band is 14 mm wide,
so P4-3 says split it (`params auto-split`).
