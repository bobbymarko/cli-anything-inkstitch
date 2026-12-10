# P1-15 — CI engine-source pin v3.2.2 → v3.3.0

`.github/workflows/ci.yml` checked out Ink/Stitch **v3.2.2** source for the
schema extractor (both the Linux matrix and the Windows job). Everything else
here uses 3.3.0: the binary, `./inkstitch`, the cached schema.

The fork's GitHub Actions are not enabled (P1-14), so CI was simulated locally:

* HOME and XDG dirs point at an empty directory, so `discover()` finds no
  binary and the caches are fresh, as on a CI runner;
* the engine source is beside the repo at the pinned tag;
* Python 3.13 here; CI runs 3.10–3.12, which was not tested.

| engine source | result |
|---|---|
| v3.3.0 (new pin) | **1106 passed, 0 failed**, 85 skipped (binary-backed), 2 xfailed |
| v3.2.2 (old pin) | **3 failed**, 1103 passed: `test_param_ranges.py` zigzag_angle bounds, fill_coverage default, tatami_fill range (facts that changed in 3.3.0) |

So the old pin would have made the first CI run red.
