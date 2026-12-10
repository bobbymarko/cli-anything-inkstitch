# P1-17 — `tools *` passes on the engine's reason for doing nothing

## Engine side

An Ink/Stitch extension with nothing to work on calls `inkex.errormsg(...)`, writes nothing to stdout and exits 0. Example: `lib/extensions/auto_satin.py:55`, `"Please select at least one satin column."`. `commands/tools.py run_tool_core` called `binary.run_extension`, which returns only stdout, so the reason was lost and the payload said `"no changes — selection may not match tool requirements"`.

## Change

`run_tool_core` calls `run_extension_full`. The stderr, joined into one line by `engine_output.engine_message`, goes into the payload as `engine_message` and into the no-change `note`. It is kept apart from `extra_payload`, whose truthiness means "pre-processing changed the document". With an empty stderr, the payload is exactly as before.

Tests that faked `tools_mod.run_extension` were moved to `run_extension_full` through `tests/engine_fakes.py stdout_only` (checkpoints, satin_simplify, suggest_rungs, tools_guard, tools_history, unknown_ids).

## Verified

* Engine run directly on a fill with `--id=sq`: exit 0, stdout empty, stderr `Please select at least one satin column.`
* `tests/test_tools_engine_message.py`: 3 faked tests, plus 2 against the real engine (a fill gets the message; a satin does not). On the old code, 4 of the 5 fail.
* Full suite: see AGENT_LOG. Reference renders are byte-identical to the baseline (this path does not touch them).

## Found on the way (P1-30)

On a freshly opened document, the same `auto-satin` reported `changed: true, bytes: 609`. The engine returned the document because it upgraded the `inkstitch_svg_version` metadata that `document open` writes (3 → 4), not because auto_satin did anything. A second run reports `changed: false`. `engine_message` now shows the reason in both cases. Also, a document with no version metadata at all makes the engine try to open an update dialog and exit 1 ("Unable to access the X Display").
