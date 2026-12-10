# P4-4 — rung suggestions (in progress)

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

`wide_fill_rungs_after.png`: 5 rungs. Still not right: two rungs meet at the
right edge and one is skewed. This band is wider than a satin should be
(P4-3 calls it a split satin or a fill), but the placement on fat shapes is
the open part of P4-4.
