# Upstream pull requests (ROADMAP P0-5)

Review of the open pull requests on **bobbymarko/cli-anything-inkstitch**, as
of 2026-12-09. For Ruky's decision at the P0-6 gate.

## Summary

| PR | What it does | State | Recommendation |
|---|---|---|---|
| #19 | Editor: auto-adds square rungs to a hand-edited satin whose rails no longer pair up (prevents twisted zigzags) | Open, 1 commit, 274 lines | **Merge** (small, tested, one trivial doc conflict) |
| #27 | Satin lettering closer to EmbroideryStudio: corner wrap, one plan per glyph, small-text underlay | Draft, 40 commits, ~5100 lines, conflicts in 17 files | **Don't merge; mine for P1-10** — fixes our twisted "B" but makes "N" worse |
| #26 | Satin rail simplify keeps rung crossings (letters vanished from the preview) | Draft, stacked, conflicts in 17 files | **Skip the code, port its 2 regression tests** — the bug is already fixed on our main |
| #25 | `--end-style ease\|path\|engine` for slanted column ends | Draft "for a decision", built on an old branch | **Defer** to Phase 4 (P4-6, stitch angle flow); decision for Ruky |
| #6 | ODI: an intermediate design format; the Chroma `.rde` converter routed through it | Open, 2 commits, ~2300 lines, conflicts in the converter | **Defer** — Ruky will use Chroma, but the existing converter already covers `.rde`; ODI only helps for more formats |
| #57 | Lettering B bowl wrap | Draft, "DO NOT MERGE" | **Skip** — rejected by its own author on review |

The other 56 upstream PRs are closed; our `main` already contains upstream
`main` (ef46565, 2026-11-29), so everything upstream merged is already here.

## How this was checked

- Open list and descriptions from the GitHub PR pages; code from
  `refs/pull/N/head` (git), compared with our `main` (dfe9981).
- Each PR: does it merge cleanly (`git merge-tree`), are its commits or its key
  functions already on our main (`git cherry`, `git grep`).
- **#19**: merged into a scratch copy of our main, resolved the doc conflict,
  ran the full suite: 1037 passed, 0 failed (40 skips: the scratch copy has no
  `./inkstitch` engine source; same skips everywhere else are environment).
- **#26**: ran the PR's own two regression tests against our main (pass) and
  against the code just before its fix (both fail) — so the tests catch the bug
  and our main no longer has it.
- **#27**: set "Brooklyn NY" at 6 mm (our `small_lettering` reference text,
  DejaVu Sans Bold) with our main and with #27's branch, decoded both stitch
  plans and drew them: `docs/evidence/P0-5/`.

## Per PR

### #19 — pair a hand-edited satin's unequal rails with square rungs — **Merge**

- **Problem it fixes:** after editing a satin in the editor, its two rails can
  end up with different node counts; with no rungs the engine pairs nodes one to
  one and the zigzag slants or twists. The gate already flags this (`twist_risk`).
- **Change:** where the gate reports `twist_risk` after an editor edit, add a
  rung every 2.5 mm, square to the centre line, only where the rails are within
  20° of square and parallel. Rails are never resampled (outline unchanged).
- **Evidence (PR):** a 40 × 4 mm test column; a real 63/70-node band went from
  a gate error to clean.
- **Our check:** merges with one conflict — both sides edited the `gate` row of
  SPEC.md (text only; combine both). Full suite green after merge.
- **Risk:** low. Only touches satins the gate already calls broken, only after
  editor edits. Numbers (2.5 mm, 20°) should get the usual "starting point"
  comment when merged.
- **For P1-1:** merge with the SPEC.md row combined; before/after on a
  hand-edited satin as evidence.

### #27 — ES-style satin lettering — **Don't merge as a whole; use it in P1-10**

- **What it does:** narrow strokes wrap round corners
  (`CORNER_WRAP_MAX_STITCH_MM` 5.6 mm), each glyph planned once with five
  reading offsets and the best kept, centre-walk underlay under columns < 2 mm
  for small lettering, trims under V points and serif feet.
- **Evidence (PR):** measured against private EmbroideryStudio Avenir Black
  files; planner score improved (7.6 mm: 83.98 → 43.41), stitch counts closer
  to ES; open problems listed (K at 13 mm, wide V feet at 30 mm, A apex, N).
- **Our check (6 mm "Brooklyn NY"):** mixed.
  - **B — much better:** the lower bowl wraps instead of criss-crossing (the
    defect in our baseline, ROADMAP P1-10). One small crossing left at the
    lower-right junction.
  - **N — worse:** stitches fan into wedges that pile up at the top-left and
    along the diagonal (needle build-up on a cap).
  - **Y:** about the same.
  - Stitch count 963 vs 989.
- **Why not merge:** draft, stacked on six other PRs (#20, #21 and #24 were
  later ported to upstream main as #58, #60, #55; #19 is still open), conflicts in 17 files including `commands/tools.py`, and the
  author lists unfinished letters. Merging would be a large, risky port with a
  regression on N.
- **Recommendation:** P1-10 (twisted B) should port the corner-wrap /
  one-plan-per-glyph idea, measured on our `small_lettering` reference, and
  check every letter, not just B.

### #26 — simplify keeps every rung crossing — **Skip the code, port the tests**

- **Bug it fixed:** in Lora Regular at 10 mm, single H, G and F gave an *empty*
  engine preview (whole letter vanished): rail simplification dropped a 0.1 mm
  kink and the engine lost the rung.
- **Our check:** the PR's two regression tests pass on our main and fail on the
  code before the fix, so the bug is already fixed on our main by later work.
- **Recommendation:** don't merge (stacked draft, 17 conflicting files). Port
  `test_rung_at_a_small_kink_still_crosses_both_rails` and
  `test_simplified_kinked_satin_still_renders` (with their small `_crossings`
  helper) so this can't come back — a small P1-1 sub-task.

### #25 — `--end-style ease|path|engine` — **Defer (decision for Ruky)**

- **What it does:** how a satin column ends when its end is slanted (V points,
  Y and K arms): `ease` turns stitches square near the end, `path` keeps the
  drawn angle, `engine` leaves it to Ink/Stitch. Defaults unchanged.
- **Evidence (PR):** median stitch angle off square in the last 4 mm — V point
  ease 23° / path 3° / engine 19°; Y arm 26° / 6° / 17°.
- **Why defer:** opened "for the owner's decision", based on an old branch
  (#21, later ported as upstream #60), conflicts in 5 files. Its subject is
  stitch-angle flow, which is ROADMAP P4-6.
- **Decision for Ruky:** for cap lettering, do you prefer column ends that
  follow the letter's slant (`path`) or that square off (`ease`)? Answer can
  wait until P4-6.

### #6 — ODI intermediate format — **Skip for now**

- **What it does:** a JSON "object-level design" format with provenance and a
  validator, an ODI → Ink/Stitch SVG writer, and the Chroma `.rde` converter
  rewritten as `.rde → ODI → SVG` (claimed byte-identical on a 500-design
  synthetic corpus).
- **Why skip:** a large architecture change with no direct benefit for caps
  and patches unless you import Chroma `.rde` designs; our converter has had
  many fixes since (179 commits on main, e.g. mirrored fill angles), so the PR
  would have to be re-done, not merged.
- **Ruky (2026-12-09):** will use Chroma in the future. So: keep the existing
  `.rde` converter (`tools/rde_to_inkstitch.py`) maintained and its tests green;
  #6 stays deferred (it adds a format layer, not better `.rde` conversion) —
  revisit if other brands' native files need importing.

### #57 — lettering B bowl wrap — **Skip**

- Marked "DO NOT MERGE"; its author's own review: "at stitch-line zoom the B's
  upper bowl collapses … the bowl-seam problem needs a different approach".

## Proposed P1-1 sub-tasks (if approved at P0-6)

- **P1-1a** Merge #19 (combine the SPEC.md `gate` row; evidence on a hand-edited satin).
- **P1-1b** Port #26's two regression tests (+ `_crossings` helper) into `tests/test_satin_simplify.py`.
- #27 → feeds P1-10, not P1-1. #25 → P4-6. #6, #57 → no action.
