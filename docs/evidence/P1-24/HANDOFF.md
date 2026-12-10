# P1-24 handoff (work in progress, claimed on branch claude/eshu-ruky-cli-setup-9c4pes)

## Cause found
`uncovered_ink_components` (trace/lineart.py) judges whole ink components.
In `docs/evidence/P1-8/test_image.png`, "Ruky" overlaps the triangle, so
R/k/y are part of the triangle's component (81% covered). The "u" is its own
component but 50% "covered" (> max_cover 0.4) by stray centerline fragments
from the merged blob. Nothing was reported, and `gate_ok: true`.

## Built so far (uncommitted design, now committed as WIP)
- `lineart.uncovered_ink(img, strokes_src, px_per_mm, registered_polys_src=...)`:
  - Judges each ink pixel: covered when a stroke passes within the ink's
    local half-thickness (`local_half_thickness`) + `UNCOVERED_SLACK_PX` (1.5).
  - Groups leftovers within `UNCOVERED_GROUP_GAP_MM` (0.6) and reports
    patches ≥ `UNCOVERED_MIN_MM2` (1.0).
  - `register_strokes` first finds the offset that puts strokes on the ink's
    medial axis.
- `tools digitize-lineart`:
  - Payload gains `uncovered_ink: [{bbox_mm, area_mm2}]`.
  - Human-mode stderr warning.
  - Overlay draws uncovered ink magenta.
- Controls: `variants.py` (base / no_text / text_free / base_2x) and
  `coverage_controls.py` → `coverage_controls.txt`. The text pixels are known
  exactly (drawn alone); the crop is asserted byte-identical to the command's
  raster.

## Current results (coverage_controls.txt)
- base: 3 text patches reported, nothing else. ✔
- no_text: nothing. ✔
- text_free: 1 patch on the text. ✔
- **base_2x: still a false positive of 47.6 mm² on the eye ellipse
  (bbox 40–74 × 2–29 mm), plus 1.09 mm² on the square, and 10.5% of non-text
  ink uncovered.** Registration offset (7, 7) is one global shift. Likely the
  strokes are not offset uniformly (per-shape or scale error from step-5
  alignment), so a single translation can't register them all. Investigate:
  per-element registration, or fix step 5 itself.

## Found along the way (log as new ROADMAP tasks, don't fix in P1-24)
- Step 5 of digitize-lineart aligns strokes by matching their bbox to the
  ink bbox. Centerlines sit half a line width inside the ink, so the whole
  design lands shifted up-left by ~half a line width (3 px at 4.5 px/mm).
  Recovered marks are placed from true raster coordinates, so they end up
  ~0.5 mm off relative to the rest of the design: a real stitch-output defect.

## Still to do
1. Resolve base_2x (above). Re-run `coverage_controls.py`; all four
   variants must be clean apart from the text.
2. Tests in tests/test_lineart.py:
   - unit tests on synthetic rasters for `uncovered_ink`, `register_strokes`,
     `local_half_thickness`;
   - the command reports text on the base image (vtracer-dependent: skip if
     absent) and nothing for no_text.
3. Decide whether `uncovered_ink` should affect `gate_ok` (currently report
   only); document in SPEC (digitize-lineart payload) and the CLI skill.
4. Evidence README with before/after overlays; ROADMAP `[x]`; AGENT_LOG entry;
   new ROADMAP tasks (step-5 alignment); full suite (check pytest's exit code).
