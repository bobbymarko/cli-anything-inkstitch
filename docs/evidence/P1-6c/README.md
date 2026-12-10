# P1-6c — engine warnings in the export payload (AUDIT H4)

## Problem

Ink/Stitch stitches through many problems without complaint. A one-rail "satin"
becomes an 18-stitch straight run, and a zero-area fill vanishes. Both export
with exit 0 and a stitch count that looks plausible. Only `validate run`
(the engine's `troubleshoot` extension) reported them, and export never ran it
unless `--require-gate` was given.

## Change

After writing the file, `export file` and `export zip` run `troubleshoot` over
the **same selection** (`--id`; none = whole design, as
`lib/extensions/base.py get_nodes`). They add the parsed validation layer to the
payload as `engine_check` (`engine_output.engine_check`). The check **never
blocks**:

* The file is written and the exit code is unchanged.
* If troubleshoot itself fails, the payload says
  `engine_check: {checked: false, reason}` and the export still succeeds.

Without `--json`, one `warning:` line goes to stderr when there is something to
report. `--no-engine-check` skips the extra engine run. On cap_logo, export took
about 2.9 s with the check vs about 1.9 s without (2 runs each).

## Before / after (`probe.py`)

`probe_before.txt` (old code) vs `probe_after.txt`:

| design | before | after (`engine_check`) |
|---|---|---|
| H4 probe: good fill + one-rail satin + zero-area fill | exit 0, 999 stitches, nothing else | 2 warnings: Too narrow satin @ (55, 10) mm, Border crosses itself @ (40, 30) mm |
| same, `--id good` | exit 0, 978 stitches | 0 issues (the check follows the selection) |
| reference cap_logo | exit 0, 4874 | 3 warnings: Rail is a closed path ×1, Satin has no rungs ×2 |
| reference round_patch | exit 0, 9104 | 1 warning: Rail is a closed path |
| reference small_lettering | exit 0, 1529 | **20 warnings**: Rung doesn't intersect rails ×2, Satin has no rungs ×16, Satin has exactly two rungs ×2 |
| reference tight_curves | exit 0, 1668 | 0 |
| reference wide_shape | exit 0, 2627 | 0 |

The reference-design warnings were invisible until now. Whether they are real
defects or harmless (Ink/Stitch synthesizes rungs for rung-less satins) is not
judged here; that is ROADMAP P1-22.

Known limit: troubleshoot reports a position and the element's label, not its
id. Our reference designs have no labels, so issues are located by `x_mm/y_mm`
only.

Stitch output did not change. The reference renders are byte-identical to the
baseline (`after/summary.md`).
