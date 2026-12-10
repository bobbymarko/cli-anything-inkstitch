# P1-32 evidence

- `cross_stitch_half.py` / `.txt`: `fill_method="cross_stitch_half"` (the removed bootstrap type) sews a plan identical to plain tatami. `cross_stitch` + `half_cross` differs.
- `ripple.py` / `ripple.json`: a closed ripple on a 10 mm radius circle across line_count, exponent and skip values. A closed ripple is one spiral with line_count turns. The control (defaults) gives 10 turns about 1 mm apart.
  - line_count: gap = radius / count (50 → 0.2 mm, 200 → 0.05 mm). Density depends on the shape's size, so there is no fixed usual range.
  - exponent: 0.3 leaves one 5 mm gap; 3 and above give negative gaps (adjacent lines cross). Usual range 0.5–2.0.
  - skip_start/skip_end: honoured while skip_start + skip_end < line_count. At or above it, both are dropped and every line is sewn (`lib/stitches/ripple_stitch.py _adjust_skip`). A negative skip sews like its absolute value.
