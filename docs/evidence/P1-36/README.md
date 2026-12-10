# P1-36 — the recovery pass no longer cuts chords across thick marks

The recovery pass (`uncovered_ink_components` + `component_centerline`) judges
whole ink components against a fixed 9 px band around the strokes. On the
base_2x control, the 30 px eye ring is centerlined as a circle, but the band
covers under 40% of it, so the ring was "missed" and got a farthest-pair
"centerline": a V across the ring (`base_2x_sewn_before.png`).

Fix: a component whose ink is thicker than the band's half-width
(`RECOVER_MAX_HALF_PX` = 4 px, largest-ink-disk radius) is part of a thick
shape, not a thin dropped mark, and is not recovered. If such a shape really
has no stitches, `uncovered_ink` (P1-24) still reports it.

Results (`coverage_controls_after.txt`, from `../P1-24/coverage_controls.py`):
the 1x variants are unchanged (recovered marks 1 / 1 / 4, same reports);
base_2x recovers only the tick (2 marks before) and reports only the text.
Whole sewn design checked: `base_2x_sewn_after.png`.

Tests: `TestReverseCoverage::test_thick_mark_is_not_recovered_as_a_chord`
(synthetic ring, with a control) and the 2x command test now asserts a single
recovered mark. Both fail without the fix.
