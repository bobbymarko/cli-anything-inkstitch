# P1-20 — engine clamps ship with the package

**Problem.** With no `./inkstitch` source the CLI runs on the bootstrap
schema, which knew none of the clamps P1-6b mines. `params set` wrote values
the engine silently replaces.

**Fix.** `schema extract --write-clamp-table` writes the mined clamps (122 for
v3.3.0, each citing its reader in `lib/`) to
`src/cli_anything_inkstitch/schema/engine_clamps.json`. `bootstrap_schema()`
merges them into the params it lists. Params it does not list (fill
`pull_compensation_mm`, `zigzag_angle`, …) were already refused as
"unknown param", so 30 clamps apply and the other 92 have no way in.

## Before / after (`bootstrap_row_spacing.sh`, isolated cache = bootstrap schema)

Before:
```
exit=0
row_spacing_mm="0.05"
```
(full output: `"changed": {"row_spacing_mm": "0.05"}`, value written into the SVG)

After:
```
error: row_spacing_mm: 0.05 is below the engine's minimum 0.1 — Ink/Stitch would silently stitch it as 0.1 (lib/elements/fill_stitch.py:378 FillStitch.row_spacing)
exit=1
(not written)
```

## Checks
- `tests/test_clamp_table.py` (12 tests): shipped table == fresh extraction of
  `./inkstitch` (skips without source); bootstrap refuses 0.05 and -1, accepts
  0.1; `validate static` flags a hand-edited 0.05; unknown clamped params stay
  refused; missing table degrades to the old behaviour.
- That a mined bound really is the engine's clamp is already proven against the
  binary in `tests/test_param_ranges.py::TestClampIsReal`.
- `pip wheel .` → the wheel contains `cli_anything_inkstitch/schema/engine_clamps.json`.
- No stitch-output change (validation only), so no reference re-render.
