# P1-7 — Phase 1 gate: reference designs vs baseline

Run 2026-12-10 at branch `claude/eshu-ruky-cli-setup-9c4pes` (after P1-1 … P1-6, P1-8 … P1-16, P1-10), with Ink/Stitch 3.3.0. Baseline: `docs/evidence/baseline/` (P0-3).

Files byte-identical to the baseline were deleted after comparing; each folder keeps its `stats.json` and summary.

## A. The committed fixtures, exported by today's code

`python tools/reference_designs.py render --out docs/evidence/P1-7/committed_fixtures`

**All 5 designs are byte-identical to the baseline**: CSV (stitch plan), DST and plan SVG. The only difference in `summary.md` is the commit hash. Phase 1 changed nothing in how an existing design is exported.

## B. The fixtures rebuilt by today's tools

`python tools/reference_designs.py build`, then render to `rebuilt_fixtures/`. The rebuilt SVGs were then restored to the committed ones; see "Decision" below.

| design | rebuilt fixture | stitch plan vs baseline |
|---|---|---|
| cap_logo | identical | identical |
| round_patch | identical | identical |
| small_lettering | **changed**: "B" falls back to tatami fill (P1-10) | 1529 → 1527 stitches, jumps/trims 18/16 (same), longest stitch 3.43 → 3.00 mm |
| tight_curves | identical | identical |
| wide_shape | identical | identical |

Looked at the whole design (`../P1-10/small_lettering_before_after.png`): only the "B" changed, from a tangled double layer to a clean fill with open counters. The "r" zigzag is still there (P1-26).

The rebuilt SVG is kept as `small_lettering.rebuilt.svg`.

## C. The engine's own warnings (`engine_check`, P1-6c)

`engine_check_counts.py <svg>…`: export each design and count the troubleshoot warnings.

| design | committed | rebuilt |
|---|---|---|
| cap_logo | 3: closed rail 1, satin has no rungs 2 | same |
| round_patch | 1: closed rail | same |
| small_lettering | 20: no rungs 16, exactly two rungs 2, rung doesn't intersect rails 2 | 17: no rungs 14, two rungs 2, rung misses rails 1 |
| tight_curves | 0 | same |
| wide_shape | 0 | same |

These warnings were already in the baseline; the engine reported them silently before P1-6c. They are P1-22.

## What Phase 1 changed that this gate cannot see

The reference designs don't exercise the CLI's error paths. The behaviour that changed is pinned by each task's tests instead:
* unknown ids refused (P1-6a);
* engine clamps refused (P1-6b);
* engine warnings reported (P1-6c);
* vtracer 1.0 (P1-8); fonts on Linux (P1-9); JSON usage errors (P1-11); relative paths (P1-13);
* the realistic PNG (P1-16).

Full suite at the last code change: 1209 passed, 11 skipped, 2 xfailed.

## Decision for Ruky

Should the fixtures be rebuilt (small_lettering changes) and the baseline re-recorded, so later tasks compare against Phase 1's output? If yes, move the current baseline to `docs/evidence/baseline-P0-3/` rather than overwrite it, then re-record. This must happen in its own commit (`tests/test_reference_designs.py::test_baseline_was_taken_from_the_current_fixtures`). It is P1-29.
