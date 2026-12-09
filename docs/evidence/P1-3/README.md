# P1-3 evidence — fill pull compensation in Ink/Stitch 3.3

No CLI code changed (the mined schema and `params set` were already right), so
the reference designs are untouched and not re-rendered.

`measure_fill_comp.py` → `measurements.txt`: a 30 × 30 mm tatami square
(1 unit = 1 mm, underlay off, rows at angle 0 unless noted), stitched extent
from the engine's plan. The default's 30.00 × 30.00 is the known answer.

| setting | width × height (mm) | reading |
|---|---|---|
| default | 30.00 × 30.00 | control |
| `pull_compensation_mm 0.5` | 31.26 × 29.88 | rows lengthen at both ends, along the rows only |
| same, angle 90 | 29.88 × 31.26 | follows the stitch angle |
| `pull_compensation_mm "1 0"` | left end +1.13, right +0.13 | one value per end |
| `pull_compensation_mm -0.5` | 30.00 × 30.00, identical plan | clamped to 0 (`np.maximum`) |
| `pull_compensation_percent 10` | 36.26 × 29.88 | 10 % of the 30 mm row per end |
| `expand_mm -0.5` / `+0.5` | 29.00 / 31.00 both ways | whole outline, every side |
| contour fill + pull comp 0.5 | identical to contour fill without | ignored outside tatami |

The extra ~0.13 mm per row end (and the top row ~0.12 mm lower) comes from
`lib/stitches/tatami_fill.py adjust_shape_for_pull_compensation`: with any
non-zero value the shape is rebuilt from its rows, each buffered by
`row_spacing/2 + 0.01` = 0.135 mm at the default 0.25 mm spacing.

`fill_comp.png`: control, pull comp 0.5, expand −0.5 over the drawn square
(green). Pull comp overhangs left/right only; expand pulls in on all sides.

CLI: `params set --stitch-type auto_fill --pull-compensation-mm "0.3 0.1"
--pull-compensation-percent 5` writes both attributes as given (stored as
`tatami_fill`); on `contour_fill` the same flag is refused as an unknown param.
