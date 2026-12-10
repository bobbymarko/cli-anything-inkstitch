# P2-6 — Phase 2 gate: every tool on the five reference designs

`run_phase2_tools.py` runs, on a scratch copy of each
`tests/fixtures/reference/*.svg`: `validate lint`, `preview density`,
`tools cleanup --dry-run`, the editor gate, DST + PES export with
`validate decode` of both, `preview stitch-sim` of the DST
(`<design>_sim.png`), and `tools/evidence_compare.py` of the design against
itself. Results: `summary.json`.

| design | lint | density low / high | cleanup would remove | gate | stitch-sim |
|---|---|---|---|---|---|
| cap_logo | ok | 0 / 0 | nothing | ok (satin_long note) | 3 blocks, 3 trims |
| round_patch | ok | 0 / 0 | nothing | ok (satin_long note) | 2 blocks |
| small_lettering | ok (width_narrow warnings) | 0 / 0 | nothing | 3 `rail_self_cross` errors | 1 block, 17 trims |
| tight_curves | ok | 0 / 0 | nothing | ok | 2 blocks |
| wide_shape | wide_satin `width_max` + `stitch_long` (14 mm) | 0 / 0 | nothing | wide_satin `width_max`; wide_split `width_split` note | 3 blocks, 289 split stitches |

Every result is the expected one:

* wide_shape's plain 14 mm satin is the reference's deliberate "too wide"
  case; its 7 mm split twin passes (P2-8). DST decodes a 7.09 mm longest
  stitch but a 14.09 mm longest thread (the split); PES holds 14.09 mm whole.
* small_lettering's gate errors are on text-to-satin letter columns whose rail
  crosses itself: the junction-cutting defect P1-26 owns (its pass rule 2 is
  this design's crossings). Lint does not check rail crossings.
* evidence_compare against itself gives zero difference in every field for
  all five.

Looked at all five stitch-sim renders as whole designs: per-block colours,
the wide_shape satin drawn as thread, no stray travel.
