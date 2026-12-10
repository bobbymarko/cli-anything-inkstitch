# P1-6b — range-check param values against the engine's own clamps (AUDIT H3)

## What the engine actually enforces

`@param` (`lib/elements/element.py Param`) declares **no min or max**. The
engine's real limits are clamps in the property that reads each value, e.g.
`lib/elements/fill_stitch.py FillStitch.row_spacing`:

    return max(self.get_float_param("row_spacing_mm", 0.25), 0.1 * PIXELS_PER_MM)

A value past a clamp is not an error to the engine. It is stitched as the bound,
silently. `schema/extract.py _engine_clamps` now mines these from the AST
(max/min/np.maximum, nested, through a local name, per-value comprehensions;
px-scaled getters converted back to mm). It found **36 clamps** in v3.3.0. Full
table: `measurements.txt`.

Every schema `min`/`max` before this task was hand-written in
`schema/bootstrap.py` (`assemble_schema` carried them forward). Some were wrong:

* `row_spacing_mm` usual min 0.05 is **below** the engine floor of 0.1.
* Fill `pull_compensation_mm` was allowed down to -10, but the engine clamps
  anything below 0 to 0 (`FillStitch.pull_compensation_px`).
* Cross-stitch `fill_coverage` was limited to 0.1–1.0, which refused the
  engine's own default of 50 (an int percent).
* The ranges were keyed by `auto_fill`, the name used before v3.3.0. The
  renamed `tatami_fill` got **no range at all**, so `row_spacing_mm -1` went
  straight through.

## Proof that the mined bounds are the engine's behaviour (`measure_clamps.py`)

30×30 mm tatami square, rendered by the v3.3.0 binary:

| attr | value | stitches | same plan as bound? |
|---|---|---|---|
| row_spacing_mm | -1 / 0 / 0.05 | 4561 | yes (= 0.1) |
| row_spacing_mm | 0.25 (control) | 1972 | no |
| pull_compensation_mm | -0.5 | 1972, 30.0 mm wide | yes (= 0) |
| pull_compensation_mm | 0.5 (control) | 2021, 31.25 mm wide | no |
| max_stitch_length_mm | -3 | 24389 | yes (= 0.1) |
| max_stitch_length_mm | 4 (control) | 1532 | no |

The binary-backed tests `tests/test_param_ranges.py::TestClampIsReal` pin the
first two.

## Before / after (`probe.sh`, `probe_before_after.txt`)

| input | before | after |
|---|---|---|
| tatami `--row-spacing-mm -1` | written (engine stitches 0.1) | refused, cites `fill_stitch.py:378 FillStitch.row_spacing` |
| tatami `--row-spacing-mm 0.05` | written (engine stitches 0.1) | refused |
| tatami `--pull-compensation-mm -0.5` | written (engine stitches 0) | refused |
| zigzag `--zigzag-angle 120` | written (engine stitches 89) | refused |
| tatami `--row-spacing-mm 6` | written, nothing said | written + `range_warnings` |
| cross `--fill-coverage 50` | written (extracted schema) | written |
| `validate static`, hand-edited row_spacing -1 & pull comp -0.5 | `ok: true`, no issues | 2 × `invalid_param_value` errors, `ok: false` |

## Policy

* **Past an engine clamp → refuse.** Applies to `params set`, `apply-preset`,
  artifact edits, and tools that write params. `validate static` reports it as
  an error. Writing the value would change nothing the engine does.
* **Outside the hand-picked usual `min`/`max` → write it, and warn.** These
  ranges are starting points, not engine facts. A usual range that excludes the
  engine's own default is dropped.
* **Bootstrap fallback** (no engine source available): no clamps are known, so
  only the warnings apply. The schema already reports `schema_warning` in this
  state.

No stitch output changed. The reference renders are byte-identical to the
baseline (see `after/summary.md`).
