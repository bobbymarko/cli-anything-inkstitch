# P1-33: ring seam "tail" — not a defect

Measured on the engine's stitch plan of the committed fixtures (radius of every needle drop of the ring's colour block, centre and rail radii known from `tools/reference_designs.py`):

| ring | rails (mm) | needle drops min / max radius (mm) | tie-in (first 6) | tie-off (last 8) |
|---|---|---|---|---|
| cap_logo `logo_border` | 22.0 / 25.0 | 21.988 / 25.000 | 22.38–23.5, on the centreline at 0° | 21.99–24.99, at 158°, inside the column |
| round_patch `patch_border` | 33.5 / 37.5 | 33.49 / 37.50 | 34.06–35.5, on the centreline at 0° | 36.0–37.5, along the last rung at 0° |

No stitch leaves the ring. The tail seen in `docs/evidence/P1-22/cap_logo_committed_vs_explicit_rungs.png` is the seam rung. The column starts and ends on the 0° rung (stitches 53 and 496 of cap_logo's ring both span it, 3.0 mm and 2.55 mm). 0° is the circle's rightmost point, so those stitches reach further right than the neighbouring zigzag peaks, which sit 0.5–1° off it. Drawn 2 px wide in a whole-design render, that reads as a tail. `cap_logo_seam_zoom.png` is the plan at 36 px/px around the seam: red circles are the rails, the green ring marks the first stitch, and nothing crosses the outer circle.

The lock stitches are not the CLAUDE.md rule 4 lock-tail defect: both locks stay inside the column. So no ring builder change. `tests/test_ring_seam.py` guards it.
