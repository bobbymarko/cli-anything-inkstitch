# Roadmap & Checklist

Read `WHITEPAPER.md` sections 1–4 before your first task.

## How to use this file (multi-agent rules)

1. **Pick one task.** Choose the first unchecked task whose `Needs` are all checked. Work phases in order; never start a phase until the previous phase's ✅ gate task is done.
2. **Claim it.** Change `[ ]` to `[~]` and add `— claimed by <agent/session>, branch <name>`. Commit that change alone first so other agents see the claim.
3. **Stay in your lane.** Only touch the files your task needs. If you discover other work, add it as a new unchecked task at the end of the right phase instead of doing it.
4. **Finish it.** Meet the Definition of Done (WHITEPAPER §5), change `[~]` to `[x]`, and write an `AGENT_LOG.md` entry.
5. **Stuck?** Change `[~]` back to `[ ]`, log what you tried in `AGENT_LOG.md`, and mark the task `⚠ blocked: <reason>`.
6. **Needs Ruky** tasks require a human decision — stop and ask before proceeding.

Status key: `[ ]` open · `[~]` in progress · `[x]` done · `⚠` blocked

---

## Phase 0 — Foundation (understand before changing)

- [x] **P0-1** Set up the dev environment, install Ink/Stitch, run the full test suite. Record versions and any failures in `AGENT_LOG.md`. *Needs: —* — done by claude session_01TBisgkDngJeUEA18NxKjV6, branch claude/inkstitch-cli-setup-99ou31
- [x] **P0-2** Create the reference test designs (WHITEPAPER §6) in `tests/fixtures/reference/` and a script that renders previews + exports DST for all of them. *Needs: P0-1* — done by claude session_01TBisgkDngJeUEA18NxKjV6, branch claude/inkstitch-cli-setup-99ou31 (`tools/reference_designs.py`)
- [x] **P0-3** Save baseline outputs (previews, stitch counts, color changes, trims, jumps) to `docs/evidence/baseline/`. *Needs: P0-2* — done by claude session_01TBisgkDngJeUEA18NxKjV6, branch claude/inkstitch-cli-setup-99ou31
- [x] **P0-4** Write `docs/AUDIT.md`: how the pipeline works, bugs, crashes, CLI usability issues, code-quality issues, ranked by impact. No code changes. *Needs: P0-1* — done by claude session_01TBisgkDngJeUEA18NxKjV6, branch claude/inkstitch-cli-setup-99ou31
- [x] **P0-5** Review the open pull requests on upstream bobbymarko/cli-anything-inkstitch; summarize each with a merge/skip recommendation in `docs/UPSTREAM_PRS.md`. *Needs: P0-1* — done by claude session_01TBisgkDngJeUEA18NxKjV6, branch claude/inkstitch-cli-setup-99ou31
- [x] **P0-6** ✅ **Gate (Needs Ruky):** Ruky reviews AUDIT.md and UPSTREAM_PRS.md and approves which PRs to merge and any reprioritization. *Needs: P0-3, P0-4, P0-5* — decided by Ruky 2026-12-09: upstream PRs as recommended (P1-1a/b); P1-6 top 3 = AUDIT H1/H3/H4; P1-13 approved; #6 deferred (Chroma will be used: keep the `.rde` converter maintained); #25 end style waits for P4-6. See AGENT_LOG P0-6.

## Phase 1 — Correctness fixes

- [x] **P1-1** Merge the upstream PRs Ruky approved, one PR per task entry (add sub-tasks P1-1a, P1-1b… as needed). *Needs: P0-6* — done when P1-1a and P1-1b are done
  - [x] **P1-1a** Merge upstream #19 (editor: square pairing rungs for hand-edited satins). One conflict: combine both versions of the SPEC.md `gate` row. Add starting-point comments to its 2.5 mm / 20° numbers; before/after evidence on a hand-edited satin. See UPSTREAM_PRS.md. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes
  - [x] **P1-1b** Port upstream #26's two regression tests (`test_rung_at_a_small_kink_still_crosses_both_rails`, `test_simplified_kinked_satin_still_renders`, with its `_crossings` helper) into `tests/test_satin_simplify.py`; not its code — the bug is already fixed on main. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes
- [x] **P1-2** Audit every place the CLI calls Ink/Stitch; judge success from output content, not exit codes. Add tests for silent failures. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes
- [x] **P1-3** Verify fill pull compensation params (`pull_compensation_mm`, `pull_compensation_percent`) in the installed Ink/Stitch; expose them in the schema and replace any negative-`expand_mm` workarounds. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes
- [x] **P1-4** Measure density on the reference designs and resolve the conflicting density guidance in the digitization skill. *Needs: P0-3* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes
- [x] **P1-5** Verify trims and color changes survive export to DST, PES, and JEF by decoding each file. Fix or document any loss. *Needs: P0-3* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes
- [x] **P1-6** Fix the top 3 bugs from AUDIT.md (one sub-task each). *Needs: P0-6* — done (P1-6a, P1-6b, P1-6c all done)
  - [x] **P1-6a** AUDIT H1: reject unknown `--id` values (export, preview generate/stats, anywhere ids reach the engine) with a UserError, as `params set` does. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes
  - [x] **P1-6b** AUDIT H3: range-check param values at `params set` and in `validate static` (SPEC §2.9 already promises it); use engine-side minimums where the engine clamps, citing the reader (e.g. `lib/elements/fill_stitch.py row_spacing`). Warn on legal-but-unusual values. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes (evidence: docs/evidence/P1-6b/)
  - [x] **P1-6c** AUDIT H4: surface engine warnings at export (troubleshoot pass or the existing gate) in the export payload, without blocking. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes (evidence: docs/evidence/P1-6c/)
- [x] **P1-7** ✅ **Gate:** Re-run reference designs; compare to baseline; record results. *Needs: P1-1 … P1-6* Note (P1-10): the committed fixtures predate tool changes. `small_lettering.svg` rebuilt with the current text-to-satin sews its "B" as a fill (`docs/evidence/P1-10/after/`). Decide at the gate whether to rebuild fixtures and re-record the baseline. — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes (Ruky: ok, 2026-12-10). Committed fixtures export byte-identical to the baseline; rebuilt, only small_lettering changes (the P1-10 "B"). Evidence: docs/evidence/P1-7/
- [x] **P1-8** `vtracer>=0.6` has no upper bound; vtracer 1.0.0 (current PyPI) removed `convert_image_to_svg_py`, so `trace/lineart.py` crashes on a fresh install (`tests/test_lineart.py::TestDigitizeLineartEndToEnd` fails). Either cap the pin `<1.0` or port to the 1.0 API (`convert_file`/`convert_bytes`) — dependency change, ask Ruky which. Found in P0-1. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes (Ruky: update the code, not pin; evidence: docs/evidence/P1-8/)
- [x] **P1-9** `embroidery/lettering.py shipped_fonts_dir` only looks for the macOS layout (`Resources/fonts/src`); the Linux (and likely Windows) release ships fonts at `inkstitch/fonts/src`, so `font fonts` lists 0 of 140 shipped fonts and `font compose --font small_font` can't resolve them. Two `tests/test_lettering.py::TestShippedFonts` tests skip on Linux for this reason. Found in P0-1. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes (evidence: docs/evidence/P1-9/)
- [x] **P1-10** `tools text-to-satin` (DejaVu Sans Bold, 6 mm) sews a twisted, criss-crossing column in the lower bowl of "B" and a stray zigzag at the top of "r" — see `small_lettering` reference render. Diagnose and fix; the reference design is the regression check. Found in P0-2. *Needs: P0-6* Ruky chose 2 + 3 now (2026-12-10); option 1 becomes its own task. — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes (options 2 + 3; evidence: docs/evidence/P1-10/; option 1 is P1-26)
- [x] **P1-11** `--json` mode: Click usage errors (missing file for a `click.Path(exists=True)` option, missing required option) print plain usage text and exit 2, which SPEC reserves for project/SVG errors. Wrap them in the JSON error shape with exit 1 (AUDIT M4). *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes (evidence: docs/evidence/P1-11/)
- [x] **P1-12** README install notes: the Ink/Stitch Linux binary needs `libwayland-server0` (AUDIT M7, P0-1 log). *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes
- [x] **P1-13** Accept relative paths (resolve against the working directory) instead of refusing them — backward compatible; update SPEC §2.1 and the CLI skill (AUDIT M5). Approved by Ruky at P0-6. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes
- [x] **P1-14** **(Needs Ruky)** Enable GitHub Actions on the fork so `ci.yml` runs on PRs; no runs are recorded today (AUDIT M6). Agents can't change this setting. Ruky: on GitHub open the repo → **Actions** tab → "I understand my workflows, go ahead and enable them". Best done after P1-8 and P1-15 so the first run is green. *Needs: P1-8, P1-15* — done by Ruky 2026-12-10 (enabled on the Actions tab; first run will show on the next PR to main)
- [x] **P1-15** CI checks out Ink/Stitch source **v3.2.2** for the schema extractor (`.github/workflows/ci.yml`), but the installed binary everywhere else is 3.3.0 — bump the pin to v3.3.0 so CI tests the schema we use. Found at P0-6. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes (evidence: docs/evidence/P1-15/)
- [x] **P1-16** `export zip --png-realistic` sends `--format-png=true`, which is pyembroidery's plain PNG writer, not the engine's realistic render (`--format-png-realistic`, `lib/extensions/zip.py`); the zip silently holds the wrong picture. Also `--y-spacing-mm` defaults to 0 where the engine defaults to 100, and there is no `--x-spacing`. Fix the mapping (cite the reader) with a test that the archive holds `*_realistic.png`. Found in P1-2. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes (evidence: docs/evidence/P1-16/)
- [x] **P1-17** `tools *`: when an engine tool changes nothing, the payload says only "no changes — selection may not match tool requirements"; the engine's own reason (stderr, e.g. auto_satin "Please select at least one satin column.") is dropped. Pass it on via `binary.run_extension_full` (several tests fake `tools_mod.run_extension` and need moving). Found in P1-2. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes (evidence: docs/evidence/P1-17/)
- [x] **P1-18** `artifact/gate.py` fill-method check (`plan_hash`): any engine failure returns None and the check is skipped with no finding, so it can pass without having run (AUDIT L3). Report it as "not checked". Found in P1-2. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes (evidence: docs/evidence/P1-18/)
- [ ] **P1-19** Flaky test: `tests/test_satin_simplify.py::TestStitchPlanEquivalence::test_dense_and_simplified_rails_stitch_the_same` failed once in a full-suite run (P1-6a) and passed in the next full run and 3/3 runs alone. Failure detail wasn't captured; reproduce under full-suite load (e.g. `pytest tests/ -p no:randomly` repeated, or `--count`), find the shared state, fix. Found in P1-6a. *Needs: P0-6* ⚠ blocked: not reproducible (2026-12-10). 13 full-suite runs this session, 3 of them back to back for this task, plus 32 runs of the class across 4 parallel workers: 0 failures. The test is nowhere near its limit (both sides 60 stitches, ratio 1.0, limit ±5%), so a failure means a different plan or an engine crash, not noise. Leading guess: memory pressure at the time (the suite was OOM-killed in the foreground in that period). If it fails again, keep the pytest output: the assertion prints both totals.
- [x] **P1-20** Bootstrap-schema fallback knows no engine clamps (P1-6b), so with no `./inkstitch` source the CLI accepts values the engine silently clamps (fill `row_spacing_mm` < 0.1, negative fill pull comp, `zigzag_angle` past ±89). Option: ship the mined clamp table with the package (generated by `schema extract`, checked by a test against the source) so a binary-only install still refuses them. Found in P1-6b. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes (evidence: docs/evidence/P1-20/)
- [x] **P1-21** Hand-picked usual ranges (`schema/bootstrap.py` `min`/`max`, now warn-only) cover only 13 params and were never reviewed against measurements: e.g. `max_stitch_length_mm` usual min 0.1 mm yields 24 389 stitches on a 30 mm square with no warning. Review each against the digitization skill's starting numbers and record the reasoning beside it. Found in P1-6b. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes (evidence: docs/evidence/P1-21/)
- [x] **P1-22** The export `engine_check` (P1-6c) reports engine warnings on 3 of the 5 reference designs: small_lettering 20 (2× "Rung doesn't intersect rails", 16× "Satin has no rungs", 2× "Satin has exactly two rungs"), cap_logo 3, round_patch 1 ("Rail is a closed path"). Decide per warning whether it is a real defect (fix the builder in `tools/reference_designs.py`, re-baseline) or harmless (document why). Evidence: `docs/evidence/P1-6c/probe_after.txt`. Found in P1-6c. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes (all harmless; evidence: docs/evidence/P1-22/)
- [x] **P1-23** Engine warnings carry a position and the element's `inkscape:label`, not its id (`lib/extensions/troubleshoot.py insert_pointer`), so `validate run` / export `engine_check` can't say which element is affected in unlabelled designs. Option: run troubleshoot per element or map the pointer through the element's geometry — prove the mapping against a known answer (CLAUDE.md 4a). Found in P1-6c. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes (evidence: docs/evidence/P1-23/)
- [x] **P1-24** `tools digitize-lineart` silently drops small text: on `docs/evidence/P1-8/test_image.png` at `--width-mm 80`, the R, k and y of a ~6 mm "Ruky" got no centerline, yet the payload says `gate_ok: true` (same with vtracer 0.6 and 1.0; `text_zoom_both_versions.png`). Check whether the reverse-coverage pass (`uncovered_ink_components`) runs on the command path and why it missed these; the payload should report uncovered ink. Verify any coverage number against a known-answer control first (CLAUDE.md 4a). Found in P1-8. *Needs: P0-6* — done by claude session_01TBisgpV3oh4rCq2wWo73Z4 and a follow-up session, branch claude/eshu-ruky-cli-setup-9c4pes (payload `uncovered_ink` + `coverage_ok`; evidence: docs/evidence/P1-24/)
- [ ] **P1-25** `export zip` exposes only part of the engine's zip options: no `--y-repeats` (so `--y-spacing-mm` has no effect), no `--png-simple` (`--format-png-simple`, `--png-simple-line-width`), and no `--dpi-realistic`/`--dpi-simple` (engine default 300). Map them, citing `lib/extensions/zip.py Zip.__init__`, with a differential test like `tests/test_export_zip_png.py::TestRealEngine::test_x_spacing_moves_the_repeat`. Found in P1-16.
- [ ] **P1-26** **Redesign junction cutting in the satin lettering planner** (P1-10 option 1; Ruky approved it as its own task, 2026-12-10). Do it in a fresh session. `trace/glyph_columns.py` + `planner/` cut a letter into columns at its junctions. At cap sizes this stacks columns (DejaVu Sans Bold "B", "Q", "G"; most of C059 Bold) and fans a stem across an arm (DejaVu "E" at 20 mm). P1-10 only *detects* these (`flag_stacked`) and falls back to fill. **Pass rules**, all required: (1) on the P1-10 survey (A–Z a–z 0–9, 4 and 6 mm, the 10 fonts in `docs/evidence/P1-10/survey/`), the number of letters that fail any check, `flag_stacked` included, goes **down**, and every letter that passed before still passes; (2) the top-layer self-crossing count (`docs/evidence/P1-10/top_layer_crossings.py`, underlay off) is **0** for every satin column of `small_lettering`'s "Brooklyn NY" / "EST 2026". Rings ("o", "0", "6") count too: check whether their current 8–32 crossings are seam artefacts first, against a control (CLAUDE.md 4a); (3) no letter's top-layer crossings get worse at 10, 20 and 30 mm (DejaVu Sans Bold, Liberation Sans Bold, Inter Bold); (4) `flag_stacked` and `STACKED_SHARE_MAX` stay as they are: the fix must pass the detector, not loosen it; (5) look at the whole of `small_lettering` (rendered plan) before and after, and at the 6 mm survey sheet. *Needs: P1-10*
- [ ] **P1-27** `plan_text` plans the same glyph differently depending on where it sits on the line. DejaVu Sans Bold "B" at 6 mm: alone, its columns are 10.68/3.12/7.24/3.96/2.24 mm²; first in "Br", 11.72/4.22/2.24/3.98/2.42; after an "x", different again (stacked share 0.41 / 0.50 / 0.83). Likely a grid or tolerance in absolute coordinates inside `planner/`. Find it, make planning translation-invariant, and test that "B" plans identically at three x offsets. Found in P1-10.
- [ ] **P1-28** `skills/cli-anything-inkstitch/SKILL.md` has the `text-to-satin` table row twice (two identical consecutive lines in the tools table). Remove one. Found in P1-10.
- [x] **P1-29** **(Needs Ruky)** Rebuild the reference fixtures with Phase 1's tools (only `small_lettering.svg` changes: its "B" becomes a fill) and re-record the baseline, so later tasks compare against Phase 1. Keep the P0-3 baseline by moving it to `docs/evidence/baseline-P0-3/`, re-record in its own commit, and log why (`tests/test_reference_designs.py` guard). Found at the P1-7 gate. — Ruky: yes (2026-12-10) — done by claude session_01TBisgpV3oh4rCq2wWo73Z4, branch claude/eshu-ruky-cli-setup-9c4pes (old baseline: docs/evidence/baseline-P0-3/)
- [ ] **P1-30** The first engine tool run on a freshly opened document reports `changed: true` even when the tool did nothing. `document open` writes `inkstitch_svg_version` 3, and the engine (`lib/update.py`) upgrades it and returns the whole document. Measured: `tools auto-satin --ids <a fill>` → `changed: true, bytes: 609` (P1-17 now adds `engine_message: "Please select at least one satin column."`). A second run reports `changed: false`. Also: a document with no version metadata makes the engine try to open an update dialog and exit 1 ("Unable to access the X Display"). Decide what `document open` should write (reader: `lib/update.py`, `lib/metadata.py`), and judge "changed" by comparing the art, not by non-empty output. Found in P1-17.
- [ ] **P1-31** `artifact/gate.py check_ignored_fill_methods` returns no finding when no Ink/Stitch binary is found, so `run_gate` without `--engine` silently skips the fill-method measurement. Decide whether that should be one design-level info/warning ("fill methods not measured: no engine"). Per element would be noise in the editor, which gates after every edit. Found in P1-18.
- [ ] **P1-32** The bootstrap schema's hand-written engine defaults and types are wrong in places (CLAUDE.md rule 2): `running_stitch_length_mm` default 1.5 where the engine's is 2.5 (`lib/elements/stroke.py running_stitch_length`); auto_fill `max_stitch_length_mm` 3.0 vs 4.0 (`lib/elements/fill_stitch.py max_stitch_length`); cross_stitch `fill_coverage` float 1.0 where the engine reads an int percent, default 50 (`FillStitch.fill_coverage`), so a bootstrap user writing `0.5` gets a value the engine can't parse. Option: ship mined defaults/types with the package the way P1-20 ships clamps. The ripple ranges (`line_count`, `exponent`, `skip_*`) are also still unreviewed. Found in P1-21.
- [ ] **P1-33** Closed satin rings in the reference designs (cap_logo `logo_border`, round_patch `patch_border`) start at their first rail node (3 o'clock). The stitch plan shows a short tie-in tail sticking out past the ring's outer edge there (`docs/evidence/P1-22/cap_logo_committed_vs_explicit_rungs.png`, right edge). Check whether it is the lock stitch (cf. the lock-tail defect in CLAUDE.md rule 4) and whether ring builders should put the seam where it hides, e.g. under the next element's start. Found in P1-22.
- [ ] **P1-34** P1-23's warning→element attribution costs one extra troubleshoot run (~1–2 s) per tied element, and the full test suite went from ~290 s to ~375 s. Ways to cut it, each to be proven against `docs/evidence/P1-23/ground_truth.py` (must stay 21/21): (a) drop candidates whose element class cannot raise that warning, using the warning→class map mined from `lib/elements/*.py` (e.g. rung/rail warnings come only from `SatinColumn`; CLAUDE.md rule 2: mined, not hand-written). That alone would settle all 5 reference-design ties with no extra runs. (b) Prefer an element whose outline the point lies on over one whose area merely contains it. (c) Pass `--no-engine-check` in tests that don't read `engine_check`. Found in P1-23.
- [x] **P1-35** `tools digitize-lineart` step 5 aligns the centerlines by matching their bbox to the ink's bbox, but centerlines sit half a line width inside the ink, so the whole design lands shifted up-left by half the thickest line width. At 1x on `docs/evidence/P1-8/test_image.png` that is 3 px and within `ink_fraction`'s 3 px radius; drawn at 2x it is ~7 px, so real strokes (the eye outline, the arc) score as spurs and are **deleted**, and the sewn DST lacks the right half of the ellipse (`docs/evidence/P1-24/base_2x_sewn.png`; P1-24's `uncovered_ink` now reports it). Recovered marks are placed from true raster coordinates, so they also land ~0.5 mm off from the rest of the design at 1x. Fix the alignment (e.g. register strokes onto the medial axis like `lineart.register_strokes`, or derive the offset from the trace instead of measuring bboxes), and test that the 2x image keeps every shape and reports only the text. Found in P1-24. — done by claude (follow-up session to P1-24), branch claude/eshu-ruky-cli-setup-9c4pes (step 5 measures the offset; evidence: docs/evidence/P1-35/)
- [ ] **P1-36** `tools digitize-lineart`'s recovery pass (`uncovered_ink_components` + `component_centerline`) stitches a chord across a thick shape. On `docs/evidence/P1-24/variants.py` base_2x, the eye ring (30 px thick) is centerlined as a circle; the 9 px coverage mask leaves its outer parts as one component < 40% covered, and that component gets a farthest-pair "centerline" across the ring (`docs/evidence/P1-35/base_2x_sewn_after.png`, the V over the small circle). Only thin marks should be recovered: judge with the ink's local half-thickness, as `uncovered_ink` does, or reject components whose thickness exceeds a line. Test: base_2x adds no recovered mark over the ring, and the 1x tick is still recovered. Found in P1-35.

## Phase 2 — Quality gates (so every later change is measurable)

- [ ] **P2-1** `validate decode`: decode an exported file and report stitch count, color changes, trims, jumps, longest stitch, bounding box. Read JEF with `{"trims": True, "trim_at": 3, "trim_distance": None}` — the default reader misreports trims (P1-5). *Needs: P1-7*
- [ ] **P2-2** `preview density`: density heat map (low/ok/high) over the design. *Needs: P1-7*
- [ ] **P2-3** `validate lint`: physical-constraint checks (satin too narrow/wide, text too small, stitches too short/long, tiny objects, design exceeds hoop). *Needs: P1-7*
- [ ] **P2-4** `tools cleanup` improvements: remove tiny/empty objects that cause thread breaks, with dry-run. *Needs: P2-3*
- [ ] **P2-5** Before/after comparison script that saves evidence to `docs/evidence/<TASK-ID>/`. *Needs: P2-1*
- [ ] **P2-6** ✅ **Gate:** All Phase 2 tools documented in the CLI skill and used on reference designs. *Needs: P2-1 … P2-5*
- [ ] **P2-7** `preview stitch-sim` draws every thread in the first thread's color (`commands/preview.py` uses `threadlist[0]`), and on DST input draws stitches > ~12.1 mm (which DST stores as jump + stitch) as dashed jumps, so a 14 mm satin looks like bare travel. Draw per color block; document or undo the DST split. Found in P0-2. *Needs: P1-7*

## Phase 3 — Cap digitizing (top priority feature)

- [ ] **P3-1** Add cap context to `document set-context`: cap style (structured, unstructured, trucker, beanie), frame type. *Needs: P2-6*
- [ ] **P3-2** Cap size check: warn when design exceeds cap limits or sits too close to the bill seam (tunable defaults). *Needs: P3-1*
- [ ] **P3-3** `tools sequence --cap`: reorder elements bottom-up and center-out, respecting color grouping. *Needs: P3-1*
- [ ] **P3-4** Cap presets: stronger underlay and pull compensation for structured fronts. *Needs: P3-1*
- [ ] **P3-5** Small cap text rules: center-run underlay, minimum sizes, widening suggestions. *Needs: P3-4*
- [ ] **P3-6** Write `skills/cap-digitizing/SKILL.md`. *Needs: P3-2 … P3-5*
- [ ] **P3-7** ✅ **Gate (Needs Ruky):** Ruky test-stitches the cap reference design and reports results. *Needs: P3-6*

## Phase 4 — Satin quality

- [ ] **P4-1** Auto spacing: satin density adapts to column width. *Needs: P3-7*
- [ ] **P4-2** Auto split for wide satins (randomized penetrations, tunable max length). Check Ink/Stitch's existing options first. *Needs: P3-7*
- [ ] **P4-3** Decision logic for wide shapes: satin vs split satin vs fill, written into the skill and `element describe` suggestions. *Needs: P4-2*
- [ ] **P4-4** Automatic rung generation (curvature-adaptive, perpendicular to local axis) with a preview for approval before conversion. *Needs: P3-7*
- [ ] **P4-5** Short stitches on tight curves. *Needs: P4-1*
- [ ] **P4-6** Stitch angle flow using guided fill / turning satin. Includes Ruky's decision on slanted column ends (upstream #25 `--end-style ease|path|engine`, see UPSTREAM_PRS.md) — ask him when this starts. *Needs: P4-4*
- [ ] **P4-7** ✅ **Gate:** Before/after evidence on all reference designs. *Needs: P4-1 … P4-6*

## Phase 5 — Image input

- [ ] **P5-1** `document import-image`: PNG/JPG → color-reduced, traced SVG with smoothed curves. *Needs: P4-7*
- [ ] **P5-2** Snap traced colors to a thread palette. *Needs: P5-1*
- [ ] **P5-3** Simplify nodes and remove specks below stitchable size. *Needs: P5-1*
- [ ] **P5-4** ✅ **Gate:** A PNG cap logo goes all the way to DST with lint passing. *Needs: P5-1 … P5-3*

## Phase 6 — Personalization & customization

- [ ] **P6-1** Batch lettering: one file per name from a CSV/text list, auto-fit to max width/height. *Needs: P5-4*
- [ ] **P6-2** Font range warnings with better-fitting font suggestions. *Needs: P6-1*
- [ ] **P6-3** Brand profiles (colors, fonts, defaults). *Needs: P5-4*
- [ ] **P6-4** Named styles/templates (reusable parameter sets). *Needs: P6-3*
- [ ] **P6-5** Colorways: multiple thread schemes per design, export each. *Needs: P6-3*
- [ ] **P6-6** Resize with recalculation of density, underlay, and compensation. *Needs: P5-4*
- [ ] **P6-7** Import own pre-digitized letters as a font with baseline/spacing alignment. *Needs: P6-2*
- [ ] **P6-8** ✅ **Gate:** Make 5 personalized cap files from a name list. *Needs: P6-1 … P6-7*

## Phase 7 — Fabric intelligence & production

- [ ] **P7-1** Auto Fabric: fabric choice applies settings to every element and updates on resize. *Needs: P6-8*
- [ ] **P7-2** Automatic overlaps where colors touch. *Needs: P6-8*
- [ ] **P7-3** Automatic knockouts of hidden stitching. *Needs: P7-2*
- [ ] **P7-4** Branching: auto-sequence with hidden travel runs to reduce trims (combine with cap sequencing). *Needs: P6-8*
- [ ] **P7-5** Laydown stitch for towels, fleece, knits. *Needs: P7-1*
- [ ] **P7-6** Production worksheet (PDF): threads, stitch count, size, frame, fabric, backing. *Needs: P6-8*
- [ ] **P7-7** Realistic preview and cap-front mockup. *Needs: P6-8*
- [ ] **P7-8** Multi-hoop splitting with alignment marks. *Needs: P6-8*
- [ ] **P7-9** ✅ **Gate:** Evidence review on reference designs. *Needs: P7-1 … P7-8*

## Phase 8 — Specialty techniques (one at a time)

- [ ] **P8-1** 3D puff mode + `skills/3d-puff/SKILL.md`. *Needs: P7-9*
- [ ] **P8-2** Appliqué conversion (placement, tack-down, cutting outline). *Needs: P7-9*
- [ ] **P8-3** Expose gradient fill for color blends. *Needs: P7-9*
- [ ] **P8-4** Raised satin for lettering. *Needs: P8-1*
- [ ] **P8-5** Texture effects: carving/emboss splits, hand-stitch randomization. *Needs: P7-9*
- [ ] **P8-6** Motif runs and fills. *Needs: P7-9*
- [ ] **P8-7** Fishbone satin (community request). *Needs: P7-9*
- [ ] **P8-8** Photo stitch (grayscale, then color). *Needs: P5-4*
- [ ] **P8-9** Thread painting / layered blending. *Needs: P8-8*
- [ ] **P8-10** Import DST/PES back into editable elements where possible. *Needs: P7-9*

## Phase 9 — Agent integration & publishing

- [ ] **P9-1** MCP server mode for the CLI. *Needs: P7-9*
- [ ] **P9-2** Review GreerBK/InkStitchMCP and simpsoka/zigzag for ideas; log adoptable ones as new tasks (check licenses). *Needs: P2-6*
- [ ] **P9-3** Polish and test all skills with skill-creator. *Needs: P8-1*
- [ ] **P9-4** **(Needs Ruky)** Publish skills and package release. *Needs: P9-1, P9-3*
