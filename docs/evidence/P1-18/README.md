# P1-18 — gate's fill-method check reports "not checked" (AUDIT L3)

`artifact/gate.py check_ignored_fill_methods` renders each fill twice: with its `fill_method`, then as plain auto fill. Identical stitch plans mean the installed engine ignores the method (error `ignored_fill_method`). Before this change, a render that failed (exception, or no output) returned `None`, and the element was skipped **with no finding**. The gate therefore passed a check that never ran.

Now:
* `plan_hash` returns `(hash, '')` or `(None, reason)`. The reason is the exception text or the engine's stderr (`engine_output.engine_message`), via `run_extension_full`.
* A failed render adds a **warning** `fill_method_not_checked` with `reason`, `fill_method` and `binary_version`. It is a warning, not an error: a failed render says nothing against the element. But the gate no longer reads as a pass on that point.

Tests, `tests/test_gate_fill_method_not_checked.py` (6; 4 fail on the old code):
* engine crash; empty render with the engine's words; empty render with none;
* a warning does not block;
* a binary path that does not exist, run unmocked to the real `subprocess` failure → `BinaryError` in the reason;
* real engine: a working render gives no such warning.

`tests/test_artifact_gate.py` is unchanged and still passes. Full suite: 1220 passed, 11 skipped. No stitch output is involved: the gate only reads. The reference renders were not re-run for this task; P1-17's run, one commit earlier, was byte-identical.

Not changed: with **no** binary discovered at all, the check still returns nothing. Its docstring documents that (measurement needs the engine; the static checks ran). The editor gates after every edit, and a per-fill warning there would be noise. Logged as P1-31 for a decision.
