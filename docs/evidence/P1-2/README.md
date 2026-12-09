# P1-2 evidence — judge engine calls by their output, not their exit code

Ink/Stitch 3.3.0, Linux.

## Why exit 0 proves nothing

`inkstitch/inkstitch.py` (non-debug branch around `extension.run`): an uncaught
exception exits 1, but an `InkstitchException` or unreadable SVG is shown with
`inkex.errormsg` (stderr) and the process **exits 0**. `lib/extensions/base.py
no_elements_error` does the same when nothing in the document is stitchable.
`run_extension` threw stderr away on success, so these failures were invisible.

## Before / after (CLI driven, nothing stitchable = an SVG holding only `<text>`)

| command | before (exit 0 unless noted) | after |
|---|---|---|
| `export file --format dst`, empty design | **0-byte DST written**, `"bytes": 0` | exit 3 `EngineOutputError` "wrote no dst data. Ink/Stitch says: There are no objects in the entire document…", no file |
| `export file --format xyz`, empty design | 0-byte file | same as above |
| `export file --format xyz`, real design | exit 3 `BinaryError` (engine exits 1) | unchanged |
| `export zip --formats dst,pes`, empty design | **the input SVG (502 bytes) saved as `.zip`** | exit 3 "its output is not a zip archive. Ink/Stitch says: There are no objects…" |
| `export zip --formats " "`, real design | **empty zip** (22 bytes) | exit 3 "its zip archive is empty. Ink/Stitch says: No embroidery file formats selected." |
| `preview generate`, empty design | the input SVG back, no stitch plan | exit 3 "its output has no stitch plan…" |
| `preview stats`, empty design | `stitch_count: 0` | exit 3, same message |
| `validate run` / `fix`, engine returns nothing | `ok: true` (nothing was checked) | exit 3 "returned no document, so nothing was checked" |
| real 37 mm square: `export file`, `zip`, `preview` | ok | ok, unchanged bytes; `export file` now also reports `"stitches": 2281` decoded from the file (the P0-1 known answer) |

`tests/test_engine_output.py` pins every row (faked engine + real binary).
Against the pre-P1-2 code, all 10 command-level tests fail; the 9 that pass
test only the new check functions.

## Reference designs (`after/`)

All 26 rendered files byte-identical to `docs/evidence/baseline/` (only the
commit hash in `summary.md` differs). Only `summary.*` and `manifest.json` kept.

## Every place the CLI calls the engine

| call site | extension | how success is judged now |
|---|---|---|
| `commands/export.py file_cmd` | output | **new:** decode with pyembroidery, ≥1 stitch (`engine_output.check_machine_file`) |
| `commands/export.py zip_cmd` | zip | **new:** zip with a file per requested format (`check_zip`) |
| `commands/preview.py generate`, `stats` | stitch_plan_preview | **new:** plan layer present (`check_plan_svg`) |
| `commands/validate.py run`, `fix` | troubleshoot, cleanup | **new:** empty troubleshoot output is an error, not "clean"; layer parsed as before. `cleanup` empty → nothing applied (unchanged, truthful) |
| `commands/tools.py _run_tool` | auto_run, auto_satin, fill_to_satin, … | already content-judged: empty = "no changes" note, scale-drift guard, fill_to_satin "lost the selection" guard. Gap: the engine's stderr reason isn't passed on (follow-up) |
| `artifact/design_model.py stitch_plan_svg` → `extract_stitch_blocks` | stitch_plan_preview | already: raises `UserError` "no stitch plan layer" |
| `artifact/design_model.py _convert_via_engine` | fill_to_stroke, stroke_to_satin, … | already: empty → `UserError`; scale-drift guard |
| `artifact/design_model.py` knife (`cut_satin`) | cut_satin | already: fewer than 2 pieces → no cut |
| `artifact/design_model.py _cut_moves` | output (csv) | advisory trim flags; None on any failure, by design |
| `artifact/server.py` machine-file download | output | empty → HTTP 500 (no decode check; garbage-but-non-empty not observed) |
| `artifact/engine_gate.py`, `regress/measure.py` | output (csv) + plan | plan goes through `extract_stitch_blocks` (raises); empty CSV → zero stats beside a real plan |
| `artifact/gate.py` fill-method check `plan_hash` | stitch_plan_preview | **gap:** any failure → None → the check is skipped silently (AUDIT L3; follow-up) |
| `schema/probe.py _plan_hash` | stitch_plan_preview | failure → None = "unknown", by design |
