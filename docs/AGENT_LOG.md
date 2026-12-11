# Agent Log

Newest entries at the bottom. Every agent adds one entry per task. Keep entries short; this is how the next agent learns what you know.

## Template

```
### <TASK-ID> — <short title>
- Date / agent: 
- Branch / PR: 
- Status: done | blocked | partial
- What changed: 
- How it was verified (tests, evidence folder): 
- Lessons / gotchas for future agents: 
- Follow-up tasks added to ROADMAP: 
- Needs Ruky to test on a machine?: yes/no — what to check
```

---

<!-- Entries go below this line -->

### P0-1 — Dev environment, Ink/Stitch install, full test suite
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgkDngJeUEA18NxKjV6)
- Branch / PR: `claude/inkstitch-cli-setup-99ou31` / no PR
- Status: done
- What changed: no code. Added `docs/ROADMAP.md`, `docs/WHITEPAPER.md`, `docs/AGENT_LOG.md` (supplied by Ruky; they did not exist in the repo before). Environment set up as below.
- Versions:
  - Python 3.13.18 (Ubuntu 24.04 container), pip 24.0; `pip install -e '.[dev]'` → cli-anything-inkstitch 0.1.3, pyembroidery 1.5.1, shapely 2.2.0, scipy 1.18.1, svgelements 1.9.6, fonttools 4.69.1, vtracer 1.0.0 (broken, see below → downgraded to 0.6.15).
  - Ink/Stitch **v3.3.0** (linux-x86_64, built 2026-07-31), release asset `inkstitch-3.3.0-linux-x86_64.tar.xz` extracted to `~/.config/inkscape/extensions/inkstitch/` (a `binary.discover()` search path). `detect_binary_version` → 3.3.0.
  - Engine source: `git clone --depth 1 --branch v3.3.0 https://github.com/inkstitch/inkstitch ./inkstitch` (gitignored). `schema extract` → schema-3.3.0.json, 19 stitch types, 145 params; matches the binary, so no `schema_warning`.
  - Inkscape: **not installed** (only needed for `--raster` previews / `preview rasterize`).
- How it was verified:
  - Full suite (`pytest tests/`): **1044 passed, 1 failed, 13 skipped, 2 xfailed**.
    - FAILED `tests/test_lineart.py::TestDigitizeLineartEndToEnd::test_raster_becomes_verified_routed_design` — `module 'vtracer' has no attribute 'convert_image_to_svg_py'`. vtracer 1.0.0 dropped that function; `pyproject.toml` pins only `vtracer>=0.6`. With `vtracer==0.6.15` all of `tests/test_lineart.py` passes. → P1-8.
    - SKIPPED: 5 BX font fixtures + 5 .rde corpus fixtures (licensed, gitignored — expected); 1 planner smoke test (`stitchpilot` not installed — expected, optional); 2 `TestShippedFonts` — **not expected**: binary is installed but `shipped_fonts_dir` only knows the macOS layout. → P1-9.
  - Engine smoke test (control with a known answer): a 140 px (= 37.04 mm) square, `document open` → `export file --format dst`, decoded with pyembroidery: 2281 stitches, 2 jumps, 0 trims, 0 color changes, bounds exactly ±18.5 mm (37 × 37 mm). Plotted the decoded stitches: a full tatami fill with underlay, no stray travel outside the shape.
- Lessons / gotchas for future agents:
  - **The Linux binary crashes on every extension until `libwayland-server0` is installed** (`ImportError: libwayland-server.so.0` from bundled wx, imported via `lib/extensions/__init__ → about → gui`). Exit code 1 with a traceback, so the CLI reports a `BinaryError` — at least it's not silent. `ldd` lists ~14 other missing libs in the bundle; none are on the extension import path, don't chase them.
  - The release asset name is `inkstitch-3.3.0-linux-x86_64.tar.xz` (no `v`); the GitHub releases API is blocked in this sandbox but the download URL works.
  - Don't start a full-suite run before the binary works: binary-backed tests fail rather than skip when `discover()` finds a binary that can't start.
  - CLI usability notes for P0-4 (AUDIT): every path (`--project`, `--svg`, `--out`) must be absolute; the root-level `--project` flag is not inherited by `document open` (it needs its own `--project`).
  - Setup script (tested from the checkout's parent dir; run it by hand in a fresh container — saving it as the cloud environment's setup script needs Ruky to approve from claude.ai or a current app):
    ```bash
    apt-get install -y -q libwayland-server0 || (apt-get update -q && apt-get install -y -q libwayland-server0)
    if [ ! -x "$HOME/.config/inkscape/extensions/inkstitch/bin/inkstitch" ]; then
      mkdir -p "$HOME/.config/inkscape/extensions"
      curl -sSL https://github.com/inkstitch/inkstitch/releases/download/v3.3.0/inkstitch-3.3.0-linux-x86_64.tar.xz | tar -xJ -C "$HOME/.config/inkscape/extensions"
    fi
    (cd cli-anything-inkstitch && pip install -q -e '.[dev]') && pip install -q 'vtracer==0.6.15'
    [ -d cli-anything-inkstitch/inkstitch ] || GIT_LFS_SKIP_SMUDGE=1 git clone -q --depth 1 --branch v3.3.0 https://github.com/inkstitch/inkstitch cli-anything-inkstitch/inkstitch
    ```
- Follow-up tasks added to ROADMAP: P1-8 (vtracer 1.0 breaks line-art tracing), P1-9 (shipped Ink/Stitch fonts not found on Linux/Windows).
- Needs Ruky to test on a machine?: no — setup only, no stitch output changed. (Worth knowing: if your own machine is Linux or Windows, `font fonts` / shipped-font lettering likely doesn't work there either — P1-9.)

### P0-2 — Reference test designs + render script
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgkDngJeUEA18NxKjV6)
- Branch / PR: `claude/inkstitch-cli-setup-99ou31` / no PR yet
- Status: done
- What changed:
  - `tests/fixtures/reference/`: five px-unit, already-digitized SVGs per WHITEPAPER §6 — `cap_logo` (50 mm: tatami disc, 3 mm satin ring, 9 mm "CAPS" satin text), `small_lettering` (6 mm and 4 mm cap height), `round_patch` (75 mm, 4 mm satin border), `wide_shape` (14 mm band as plain satin / engine split satin / tatami), `tight_curves` (3.5 mm satin through 4 mm-radius turns; six-petal fill). README lists what each exercises.
  - `tools/reference_designs.py`: `build` regenerates the fixtures through the public CLI (geometry here, every param via `params set` / `tools text-to-satin`); `render [--out DIR]` exports DST + CSV, the engine stitch-plan SVG, a needle-path PNG, and `stats.json` (stitches, jumps, trims, color changes, longest stitch, size), decoded from the files. ~30 s for all five.
  - `tests/test_reference_designs.py`: fixture contract (px units, the params each design exists to test), a control pattern for the decoder (known 14 mm stitch: CSV keeps it, DST splits it), and a binary-backed differential test — the same band sews >13 mm stitches as plain satin and ≤7.5 mm with split satin.
- How it was verified:
  - Looked at every whole-design render, then zoomed only on what looked wrong. Sizes match the drawn geometry (cap_logo 50.0 × 50.0 mm, round_patch 75.0 × 75.0 mm). Renders are byte-identical across two runs (md5 of every CSV/DST). Rebuild reproduces 4/5 fixtures byte-for-byte; `small_lettering` differs only in the random ids auto_satin assigns.
  - Plan stats (engine CSV): cap_logo 4874 st / 6 jumps / 3 trims / 2 color changes; small_lettering 1529 / 18 / 16 / 0; round_patch 9104 / 2 / 0 / 1; wide_shape 2627 / 3 / 0 / 2 (longest 14.01 mm = the plain satin, as designed); tight_curves 1668 / 2 / 0 / 1.
  - Full suite: **1054 passed, 0 failed, 13 skipped, 2 xfailed** in 188 s (P0-1 setup, incl. the vtracer 0.6.15 workaround for P1-8). vs P0-1: +9 new tests, +1 the lineart test now passing on vtracer 0.6.15; the skips are the same 13 as P0-1.
  - No stitch output of the CLI changed, so no `docs/evidence/P0-2/` (P0-3 stores the baseline).
- Lessons / gotchas for future agents:
  - **DST stats lie about long stitches.** DST caps a stitch at ~12.1 mm; pyembroidery writes each longer stitch as JUMP-to-midpoint + STITCH. wide_shape: plan 3 jumps / longest 14 mm, DST 360 "jumps" / longest 7 mm — same sewing. Measure the engine's decisions from the CSV export; use DST only for "what the machine file holds". Relevant to P1-5 and P2-1.
  - **Engine split satin doesn't split its zigzag underlay.** `max_stitch_length_mm=7` on a 14 mm satin still left 62 underlay stitches at 13.7 mm; `zigzag_underlay_max_stitch_length_mm` (read in `lib/elements/satin_column.py`) must be set too — text-to-satin already pairs them (`commands/tools.py` ~l.1207). For P4-2/P4-3; the digitization skill's "> 10 mm: don't satin" advice doesn't mention split satin at all (left for P4-3).
  - `small_lettering` shows a real text-to-satin defect at 6 mm (twisted lower bowl of "B", stray zigzag on "r") — kept as is; it's what the reference is for.
  - `preview stitch-sim` paints every thread in the first color; the stitch-plan SVG from `preview generate` has the real colors but needs Inkscape to rasterize (not installed).
  - Small extra items for P0-4: `skills/cli-anything-inkstitch/SKILL.md` lists `text-to-satin` twice (two identical table rows); Ink/Stitch 3.3 ships fonts as `font.json.xz` / `*.svg.xz`, which may be a second cause of P1-9.
- Follow-up tasks added to ROADMAP: P1-10 (text-to-satin twisted "B"/"r" at 6 mm), P2-7 (stitch-sim colors and DST long-stitch display).
- Needs Ruky to test on a machine?: not yet — P3-7 is the planned test-stitch. Optional now: stitch `build/reference/wide_shape/wide_shape.dst` on scrap twill to see plain vs split satin vs fill at 14 mm side by side.

### P0-3 — Baseline outputs
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgkDngJeUEA18NxKjV6)
- Branch / PR: `claude/inkstitch-cli-setup-99ou31` (stacked on P0-2, not yet merged) / no PR yet
- Status: done
- What changed:
  - `docs/evidence/baseline/`: the five reference designs rendered at commit `aec56d5` with Ink/Stitch 3.3.0 — per design `.dst`, `.csv` (engine plan), `.plan.svg`, `.sim.png`, `stats.json`; plus `summary.md` (table), `summary.json`, `manifest.json` (versions + sha256 of each fixture), `README.md` (how to compare, known issues, when to re-record). 2.5 MB.
  - `tools/reference_designs.py render`: project/lock/svg work files now go to a temp dir; writes `manifest.json` and `summary.md`; renumbers the random ids the engine puts in the stitch-plan SVG (`object7309` → `object-n1`, references rewritten) so renders are byte-identical.
  - `tests/test_reference_designs.py`: `normalize_ids` unit test; `test_baseline_was_taken_from_the_current_fixtures` fails if a fixture changes without re-recording the baseline.
- How it was verified:
  - Two full renders compared file by file: all 27 output files byte-identical (manifest excluded — it carries the commit).
  - Numbers identical to the P0-2 render (plan: cap_logo 4874/6/3/2, small_lettering 1529/18/16/0, round_patch 9104/2/0/1, wide_shape 2627/3/0/2, tight_curves 1668/2/0/1 — stitches/jumps/trims/color changes).
  - Guard test fails when one color in `round_patch.svg` is changed by one digit (then restored).
  - Full suite: **1056 passed, 0 failed, 13 skipped, 2 xfailed** in 199 s (+2 vs P0-2: the id-normalizing test and the baseline guard).
- Lessons / gotchas for future agents:
  - The stitch-plan SVG from `preview generate` gets fresh random ids every run (`object…`, `use…`); without renumbering, every comparison shows the whole file as changed.
  - **For P1-5:** in `small_lettering` the engine's plan travels from "NY" to "EST" with an untrimmed jump, and the DST writer inserts a trim there on its own (plan 16 trims → DST 17, `sJs` → `sTJJJs`). So trim counts depend on the export format, not just the engine; check PES/JEF the same way.
  - DST jump counts in the baseline (e.g. wide_shape 298) are mostly long stitches split by the format, not travel — use the `plan` row.
- Follow-up tasks added to ROADMAP: none.
- Needs Ruky to test on a machine?: no.

### P0-4 — Audit
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgkDngJeUEA18NxKjV6)
- Branch / PR: `claude/inkstitch-cli-setup-99ou31` / no PR yet
- Status: done
- What changed: `docs/AUDIT.md` only (no code). Pipeline overview, 8 High / 7 Medium / 7 Low findings each with a reproduction, "checked and fine", a recommended top 3 for P1-6, and what wasn't covered.
- How it was verified: every High finding was reproduced by driving the CLI and decoding its output (probe dir in the session scratchpad); the density and pull-comp skill claims checked against SKILL.md line numbers and the 3.3 schema. No code changed, so the test suite is unaffected (last full run: P0-3, 1056 passed).
- Lessons / gotchas for future agents:
  - The worst bugs here are *silent*: unknown `--id` exports the whole design (H1); out-of-range values are clamped by the engine (`row_spacing -1` → 0.1 mm, 2.5× density, H3); broken satins export with exit 0 (H4). Always decode the output file and compare to a known answer.
  - SPEC.md §2.9 promises `validate static` range checks; they don't exist. Don't trust SPEC as a description of behavior without trying it.
  - **Correction to my P0-2 entry:** the `.xz` font files are *not* a second cause of P1-9 — `lettering.py` reads them (`_read_maybe_xz`); only the folder-layout lookup is wrong.
  - `preview stats` counts are right (they match the CSV plan); a surprising 4760 during probing came from my own `-1` row-spacing test, not a stats bug.
- Follow-up tasks added to ROADMAP: P1-11 (JSON errors for Click usage errors), P1-12 (README: libwayland-server0), P1-13 (Needs Ruky: relative paths), P1-14 (Needs Ruky: enable CI). Recommended P1-6 top 3: H1 unknown ids, H3 range checks, H4 engine warnings at export.
- Needs Ruky to test on a machine?: no. Needs Ruky to read AUDIT.md for the P0-6 gate.

### P0-5 — Upstream PR review
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgkDngJeUEA18NxKjV6)
- Branch / PR: `claude/inkstitch-cli-setup-99ou31` / no PR yet
- Status: done
- What changed: `docs/UPSTREAM_PRS.md` (6 open upstream PRs, each with a merge/skip recommendation and the evidence); `docs/evidence/P0-5/` (#27 vs main lettering renders). No code.
- How it was verified:
  - Open list + descriptions from the GitHub PR pages (6 open: #6, #19, #25, #26, #27, #57; 56 closed). Our `main` already contains upstream `main` (ef46565).
  - Every PR: `git merge-tree` against our main (all conflict except #57), `git cherry` (no commit already applied), `git grep` for each PR's key functions on main (none present).
  - #19: merged into a scratch worktree, resolved the one SPEC.md conflict, full suite 1037 passed / 0 failed.
  - #26: its own two regression tests pass on our main and fail on the code just before its fix — the bug is already fixed here.
  - #27: "Brooklyn NY" at 6 mm with main vs #27, decoded and drawn: B much better, N worse (fan wedges piling at junctions), Y similar.
- Lessons / gotchas for future agents:
  - **The checkout is shallow.** `git merge-base` against PR refs silently returned nonsense (my own claim commit) until `git fetch --unshallow origin`. Unshallow before any history comparison.
  - The GitHub API is not available for the upstream repo from this sandbox; `git ls-remote <url> 'refs/pull/*'` gives every PR's head (a `refs/pull/N/merge` ref means open and mergeable at last check), and the web-fetch agent reads titles/descriptions.
  - To test whether an old PR's fix is still needed, run its tests against both our main and the PR's base — a test that fails on the base and passes on main means "already fixed".
- Follow-up tasks added to ROADMAP: none yet — proposed P1-1a (merge #19) and P1-1b (port #26's tests) are in UPSTREAM_PRS.md for Ruky to approve at P0-6; #27 is input for P1-10, #25 for P4-6.
- Needs Ruky to test on a machine?: no. Needs Ruky's decisions at P0-6: approve #19 / #26-tests; #25 end style (can wait for P4-6); do you use Chroma `.rde` files (#6)?

### P0-6 — Gate: Ruky's decisions
- Date / agent: 2026-12-09 / recorded by Claude Code (cloud session 01TBisgkDngJeUEA18NxKjV6); decisions by Ruky
- Branch / PR: `claude/inkstitch-cli-setup-99ou31` / PR #4
- Status: done
- Decisions (Ruky's words in brackets):
  - Upstream PRs ["do what you think is best"] → as recommended in UPSTREAM_PRS.md: P1-1a merge #19; P1-1b port #26's tests only; #27 is input for P1-10; #57 skip.
  - Chroma ["I will touch chroma in the future"] → keep `tools/rde_to_inkstitch.py` maintained; #6 (ODI) deferred, revisit only for other brands' native formats.
  - P1-6 top 3 ["so far yes"] → P1-6a unknown ids (H1), P1-6b range checks (H3), P1-6c engine warnings at export (H4).
  - P1-13 / P1-14 ["use best judgement"] → P1-13 relative paths approved (backward compatible). P1-14 stays with Ruky: only the repo owner can enable Actions; do it after P1-8 + new P1-15 so the first run is green.
  - #25 slanted column ends ["wait"] → parked in P4-6; ask Ruky when it starts.
- Found while deciding: CI pins Ink/Stitch source v3.2.2 vs the 3.3.0 binary (→ P1-15). The Actions settings API is blocked from this sandbox, so whether Actions is disabled was inferred from "workflow active, zero runs ever".
- Follow-up tasks added to ROADMAP: P1-1a, P1-1b, P1-6a–c, P1-15; P1-13 un-gated; P1-14 now needs P1-8 + P1-15.
- Phase 1 is open. Next task by the rules: P1-1a.

### P1-1a — Merge upstream #19 (square pairing rungs for hand-edited satins)
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10) (open one only when Ruky asks)
- Status: done
- What changed:
  - Merged upstream PR #19 (b02881a) unchanged as a merge commit: `trace/rungs.py pairing_rungs` / `pair_unpaired_rails`, `artifact/gate.py rail_node_count`, editor `set_path` adds rungs to rung-less satins with unequal rail node counts (result carries `rungs_added`), `tests/test_pair_rungs.py` (8 tests, incl. a binary-backed differential one).
  - SPEC.md conflict: kept our `gate` row (`--engine` text) and inserted #19's twist-risk explanation.
  - Starting-point comments on `PAIR_RUNG_STEP_MM` 2.5, `PAIR_RUNG_OVERSHOOT_MM` 0.3, `PAIR_RUNG_SQUARE_DEG` 20 (what each trades off, where it came from).
  - CLI skill: artifact `gate` row mentions twist risk and the automatic pairing rungs.
- How it was verified:
  - Engine readers #19 cites all exist in the 3.3.0 source: `lib/elements/satin_column.py` `rungs`, `_synthesize_rungs`, `rail_indices`, `TwoRungsWarning`.
  - `docs/evidence/P1-1a/hand_edited/`: a 4 mm arch edited through `apply_edits` so its rails have 13 vs 7 nodes. Engine zigzag slant off square, median: **59.8° before → 4.3° after** (31 rungs added); unedited control 0.0°; a slanted-rung control reads its known 26.6°. Looked at the whole-design plots: before sweeps diagonally along the arch, after matches the control.
  - Reference designs: all 26 rendered files byte-identical to the baseline (only the commit hash in summary.md differs) — expected, nothing there goes through the editor.
  - Full suite: **1064 passed, 0 failed, 13 skipped, 2 xfailed** (+8 = #19's tests; same 13 skips as P0-3).
- Lessons / gotchas for future agents:
  - `pyproject.toml` sets `addopts = "-q"`, so `pytest tests/ -q` is `-qq` and prints **no summary line**. Run plain `pytest tests/` (or `-o addopts=""`) to see the counts.
  - In a satin zigzag, half the stitches lean by one stitch spacing relative to the rungs (`atan(spacing/width)`, ~5.7° at 0.4 mm on 4 mm). A "slant" measurement must be read with that in mind — the square control's p90 is 5.5°, not 0°.
  - Evidence scripts must pass absolute paths to the CLI until P1-13 lands.
- Follow-up tasks added to ROADMAP: none.
- Needs Ruky to test on a machine?: optional — only matters if you hand-edit satins in the artifact editor. Drag/insert nodes on one side of a satin column, then check the stitch-plan overlay sews straight across instead of leaning; on fabric, a sewn edited column should look like an unedited one.

### P1-1b — Port upstream #26's regression tests
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10) (open one only when Ruky asks)
- Status: done (P1-1 is now done too: P1-1a and P1-1b)
- What changed: `tests/test_satin_simplify.py` only — `KINKED_D` (a routed Lora "H" stem with a 0.1 mm rail kink and the rung auto_satin synthesized on it), `_crossings` helper, `test_rung_at_a_small_kink_still_crosses_both_rails`, `test_simplified_kinked_satin_still_renders` (binary-backed). From upstream 97b4fb1; none of its code.
- Adapted, not copied verbatim:
  - #26's `_subpaths` parsed raw M/L numbers; main's `simplify_satin_d` refits rails as beziers (`C`), so the helper now flattens through `artifact/gate.py flatten_path`. Without that the test would read control points as rail points.
  - #26 imported `_crossings` from `trace/satinize.py`, which main doesn't have; it lives in the test file, so the check is independent of the code under test.
  - Skipped #26's third test (`test_rails_still_simplified_away_from_rungs`) — not in the task, and main's `test_dense_arc_rails_shed_most_nodes` asserts the same thing.
- How it was verified:
  - Both tests pass on main. On main the kinked satin passes through **unchanged** (6 → 6 nodes): the guard that keeps it is `_rung_crossings_kept` (falls back to the original `d` when any rung/rail crossing count changes).
  - Mutation check: with `_rung_crossings_kept` forced to `True` (pytest plugin from the scratchpad, no source edit), the simplifier drops the kink node and **both tests fail** — the rung crosses a rail 0 times, and the engine returns an empty document (`XMLSyntaxError: Document is empty`), the exact upstream symptom. So the tests catch the bug on our code, not just on upstream's.
  - Full suite: **1066 passed, 0 failed, 13 skipped, 2 xfailed** (+2).
  - No stitch output changed (tests only), so no evidence folder or reference render.
- Lessons / gotchas for future agents:
  - When porting a test from an older branch, check the function it calls still returns the same shape of output (here: polylines → beziers). A test that parses the wrong format can pass for the wrong reason.
  - To prove a regression test still bites after the fix moved, mutate the current guard from a throwaway pytest plugin (`PYTHONPATH=<dir> pytest -p <module>`) instead of editing the source.
- Follow-up tasks added to ROADMAP: none.
- Needs Ruky to test on a machine?: no — tests only.

### P1-2 — Judge engine calls by output, not exit code
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` (stacked on P1-1b, not yet merged) / no PR
- Status: done
- What changed:
  - New `engine_output.py`: `check_machine_file` (non-empty, decodes with pyembroidery, ≥1 stitch; write-only png/svg/txt just non-empty), `check_zip` (a file per requested format), `check_plan_svg` (`__inkstitch_stitch_plan__` present), `EngineOutputError` (subclass of `BinaryError`, exit 3) whose message ends with the engine's stderr ("Ink/Stitch says: …").
  - `binary.py`: `run_extension_full` also returns stderr; `run_extension` unchanged for every existing caller.
  - `export file` / `export zip` / `preview generate` / `preview stats`: checked before anything is written. `export file` payload gains `stitches` (decoded from the file); `export zip` gains `files`. `validate run`/`fix`: empty troubleshoot output is an error, not "ok".
  - SPEC (exit codes, §2.11, preview, §4.7 `EngineOutputError`), CLI skill, CLAUDE.md layout updated. `tests/test_raster.py` fakes now return a real plan layer.
- How it was verified:
  - Engine source: `inkstitch.py` exits 0 after `errormsg` for `InkstitchException`/XMLSyntaxError; `base.py no_elements_error`; `output.py`/`zip.py`/`stitch_plan_preview.py` effects.
  - Drove the CLI before and after on a nothing-stitchable SVG and a 37 mm square (table in `docs/evidence/P1-2/README.md`): 0-byte DST, SVG-saved-as-zip, empty zip, plan-less preview, 0-stitch stats all → exit 3 with the engine's reason, no file written; the square unchanged and decodes to 2281 stitches (the P0-1 known answer).
  - `tests/test_engine_output.py` (19 tests: checks, faked-engine commands, binary-backed differential). On the old code all 10 command-level tests fail.
  - Reference designs: 26/26 files byte-identical to baseline.
  - Full suite: **1085 passed, 0 failed, 13 skipped, 2 xfailed** (+19).
- Behaviour changes to know about: `preview stats` on a design with nothing stitchable now errors (exit 3) instead of returning 0 stitches; `export` no longer writes a file when the check fails. Exit code 3 and the JSON error shape are as before; the new `type` is `EngineOutputError`.
- Lessons / gotchas for future agents:
  - When nothing is stitchable, `zip` and `stitch_plan_preview` don't print nothing — inkex echoes **the input SVG**. A non-empty check isn't enough; check for what the result must contain.
  - Click's test runner mixes stderr into `result.output`; in `--json` error tests read `result.stdout`.
  - Many tests fake `tools_mod.run_extension` / `commands.*.run_extension` by name. Switching a call site to `run_extension_full` means moving those fakes (done here for preview; why tools was left for P1-17).
  - My probe script made a `work/` dir in the repo by using `$PWD` after a `cd`; keep probe output under the scratchpad with absolute paths.
- Follow-up tasks added to ROADMAP: P1-16 (`zip --png-realistic` gives the wrong PNG), P1-17 (tools drop the engine's reason), P1-18 (gate fill-method check skipped silently on engine failure).
- Needs Ruky to test on a machine?: no — no stitch output changed. You'll just see clearer errors: exporting a design with nothing stitchable now fails with Ink/Stitch's reason instead of producing an empty file.

### P1-3 — Fill pull compensation
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` (stacked on P1-2, not yet merged) / no PR
- Status: done
- What changed:
  - No CLI code: the mined 3.3 schema already has `pull_compensation_mm` / `_percent` on `auto_fill` (tatami) only, matching the engine's `select_items`; `params set` writes them (two-value `"a b"` kept) and refuses them on contour fill.
  - `tests/test_differential_params.py::TestFillPullCompensation` (8 binary-backed tests): control is exactly the drawn 30 mm square; rows lengthen along the stitch angle only (0° → width, 90° → height); `"a b"` is per end; negative = identical plan to 0; percent scales with row length; `expand_mm` moves every side; contour fill ignores it.
  - `skills/embroidery-digitization/SKILL.md` §6: removed "Ink/Stitch has no fill pull comp — use negative `expand_mm`"; added a table of the three params by what they move, the engine facts (tatami only, negatives clamped, the ~0.13 mm rebuild), and a starting point with its reasoning. Fabric-table heading now says satins **and tatami fills**.
- No negative-`expand_mm` workaround existed in code; the `.rde` converter's positive `FILL_EXPAND_MM` closes gaps, which is the engine's intended use — kept.
- How it was verified: engine readers `lib/elements/fill_stitch.py` (650–680), `lib/stitches/tatami_fill.py` (`adjust_shape_for_pull_compensation`, `apply_pull_compensation`); measurements + picture in `docs/evidence/P1-3/`; full suite **1093 passed, 0 failed, 13 skipped, 2 xfailed** (+8).
- Lessons / gotchas for future agents:
  - **A fresh container uses the bootstrap schema until `schema extract` runs** (it lacks fill pull comp and many params, and every payload carries `schema_warning`). Run `INKSTITCH_SOURCE=$PWD/inkstitch python -m cli_anything_inkstitch schema extract` after setup. Tests are unaffected (they extract into an isolated cache).
  - Fill pull comp ≠ expand: pull comp moves row ends only (along the stitch direction); expand moves the whole outline. Don't swap one for the other.
  - Any non-zero fill pull comp adds ~row_spacing/2 per row end by itself (shape rebuild) — `0.01` is not "almost nothing", it's ~0.14 mm.
- Follow-up tasks added to ROADMAP: none. (The bootstrap schema lacking these params is by design — CLAUDE.md rule 2 forbids hand-extending engine facts.)
- Needs Ruky to test on a machine?: optional, worth doing when convenient — sew a tatami fill block butted against a satin border on cap twill with `pull_compensation_mm` 0 vs 0.15 and check whether the fill rows reach the border along the stitch direction. That gives the skill's starting number a real measurement.

### P1-4 — Density guidance from measurement
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` (stacked on P1-3, not yet merged) / no PR
- Status: done
- What changed: docs only. `skills/embroidery-digitization/SKILL.md`: new §4 "Two density numbers" (average vs density-map peak, measured table by element type, how to read it); removed the "stitch count / area 0.6–1.5, > 2.0 over-stitched" rule (FAQ now points to spacing params + density-map hotspots); crest table's density column labelled as a density-map peak. `docs/evidence/P1-4/` (script, controls, results, area check picture).
- How it was verified:
  - Controls first: 37 mm tatami square area exact (1369 mm²), 1.62/mm² vs P0-1's 1.67; 30 × 4 mm satin 120 mm², 1.33/mm² vs ~1.25 estimated. Per-element renders sum to the baseline plan totals for all five designs.
  - Results: tatami + underlay 2.0–2.6/mm² average; 3–4 mm satins 1.9–2.6; satin lettering ~7.6 (narrow columns); plain 14 mm satin 0.6. Peaks 24–32 everywhere, including a single-layer default fill; `tools density-map` found zero hotspots on all five.
  - Looked at the lettering area polygons over the stitches before trusting the 7.6.
  - No code changed; last full suite (P1-3) 1093 passed.
- Lessons / gotchas for future agents:
  - "Density" means two different numbers here — say which. Average depends on stitch type and width; peak depends on cell size (0.5 mm) and is always ~10× the average.
  - A satin's average rises as it narrows (fixed penetrations per mm of length), so lettering always looks "dense" by average.
  - The reference designs have not been test-sewn; the skill says so next to the table. The only sew-out evidence for thresholds is the celtic patch (peak 32, clean).
- Follow-up tasks added to ROADMAP: none.
- Needs Ruky to test on a machine?: optional — if any reference design gets sewn (P3-7 plans the cap one), note whether any area puckers or cuts; that would put a real limit next to these numbers.

### P1-5 — Trims and color changes through DST / PES / JEF
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` (stacked on P1-4, not yet merged) / no PR
- Status: done — no loss found, so nothing to fix; documented and pinned
- What changed: `tests/test_export_formats.py` (6 binary-backed tests on cap_logo: every planned trim/color change present in DST, PES, JEF at the same sequence point; JEF trims are 3 zero-jumps in the bytes; the default JEF reader's misreport pinned). `docs/evidence/P1-5/` (script, results, README). CLI skill export row: format notes + how to decode JEF. ROADMAP P2-1: JEF reader settings note.
- How it was verified: all five reference designs exported via the CLI to CSV/DST/PES/JEF and decoded; events matched by stitch index, not coordinates. Raw JEF byte count of `\x80\x02\x00\x00`×3 equals the plan's trim count (3, 16). Full suite **1099 passed, 0 failed, 13 skipped, 2 xfailed** (+6).
- Lessons / gotchas for future agents:
  - **Compare machine files by sequence position, not (x, y)**: PES uses its own origin; a coordinate match "lost" every PES event.
  - **pyembroidery's default JEF reader is wrong for Ink/Stitch files**: it drops the 3-zero-jump trim code and calls every jump > 3 mm a trim (279 phantom trims on wide_shape). Read with `{"trims": True, "trim_at": 3, "trim_distance": None}`.
  - PES adds a trim before each color change; all formats add one trim at small_lettering's untrimmed NY→EST travel.
- Follow-up tasks added to ROADMAP: none new (note added to P2-1).
- Needs Ruky to test on a machine?: **yes, when convenient** — sew `wide_shape` (the 14 mm plain satin) from DST and from JEF on your machine. Long stitches are stored as jump + stitch; if the machine is set to trim on long jumps it may cut the thread mid-satin. Tell us whether it did, and which machine/setting.

### P1-6a — Refuse unknown ids (AUDIT H1)
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` (stacked on P1-5, not yet merged) / no PR
- Status: done
- What changed: `commands/_helpers.py require_ids` (names every missing id, `UserError`, exit 1; empty list still = whole design), called before the engine in `export file`, `preview generate`, `preview stats` and `tools.run_tool_core` (every engine tool: auto-satin, auto-run, convert-to-satin, satin-to-stroke, flip-satin, fill-to-satin…). SPEC §4.7 and the CLI skill note it. `tests/test_unknown_ids.py` (11 tests).
- Before (probed on wide_shape): `export file --id nope` → whole design (2627 st); `--id wide_fill --id nope` → nope silently dropped; `preview generate/stats` same; **`tools auto-satin --ids nope` re-routed the whole document (`changed: true`)**; other tools "no changes". Engine reason: `lib/extensions/base.py get_nodes` — no selection = every node.
- Already fine and left alone: `params set --id`, `element *`, `commands attach`, `suggest-rungs`, `shapes-to-satin` refuse; `params set --ids` reports bad ids per element in its payload (documented bulk behavior).
- How it was verified: probe before/after (all refuse after); tests patch the engine call to fail if reached and check the SVG is byte-identical; differential with the real binary: whole 2627 vs `--id wide_fill` 1473 stitches. On old code 10/11 tests fail. Full suite: 1109 passed + 1 flaky failure, then **1110 passed, 0 failed** on re-run.
- Lessons / gotchas for future agents:
  - Any engine call with ids: a missing id isn't an error to Ink/Stitch, it's "no selection" → whole document. For auto_satin/auto_run that means a full re-route.
  - `git stash push -- <paths>` including an untracked file fails (stashes nothing) — check `git stash list` before assuming old code is checked out.
- Follow-up tasks added to ROADMAP: P1-19 (flaky `test_dense_and_simplified_rails_stitch_the_same`).
- Needs Ruky to test on a machine?: no.

### P1-6b — Range-check param values against the engine's clamps (AUDIT H3)
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` (stacked on P1-6a, not yet merged) / no PR
- Status: done
- What changed: `schema/extract.py _engine_clamps` mines `engine_min`/`engine_max` (+ `engine_clamp_source` citation) from each reading property's clamp: 36 in v3.3.0. `schema/validate.py`: values past an engine clamp are refused (`params set`, `apply-preset`, artifact edits, param-writing tools); the old hand-picked `min`/`max` now only produce `range_warnings`. `validate static` now checks every stored value (`invalid_param_value` error / `unusual_param_value` warning), skipping the attribute that classified the element (legacy `fill_method="auto_fill"`). Bootstrap ranges that exclude the engine default are dropped (cross_stitch `fill_coverage` 0.1–1.0 refused the engine's default 50) and carried to renamed types (`tatami_fill` had no range at all). SPEC §2.4 validation + §2.9, CLI skill.
- Before: tatami `row_spacing_mm -1` / `0.05`, negative fill pull comp, `zigzag_angle 120` all written and silently clamped; `validate static` said `ok` on them.
- How it was verified: `tests/test_param_ranges.py` (28: AST shapes on synthetic source, mined facts from ./inkstitch, CLI refuse/warn, binary differential: row_spacing -1 ≡ 0.1 ≠ 0.4 and fill pull comp -0.5 ≡ 0 ≠ 0.5). `docs/evidence/P1-6b/` (clamp table, engine-behaviour table, before/after probe from a worktree of the old commit). Full suite **1139 passed, 0 failed, 13 skipped, 2 xfailed**. Reference renders byte-identical to baseline (no stitch output change).
- Lessons / gotchas for future agents:
  - Engine getters for `*_mm` params return px, so a bare `max(..., 0.01)` is 0.01 **px** (0.0026 mm); `0.1 * PIXELS_PER_MM` is 0.1 mm. Convert per getter (`_getter_scales_to_px`).
  - Every schema `min`/`max` was hand-written bootstrap carried forward, keyed by pre-3.3.0 type names, so renamed types silently lost them.
  - Tests isolate the cache dir → bootstrap schema unless a test extracts the real one (`mined_schema` fixture).
- Follow-up tasks added to ROADMAP: P1-20 (bootstrap fallback has no clamps), P1-21 (review the hand-picked usual ranges).
- Needs Ruky to test on a machine?: no.

### P1-6c — Engine warnings in the export payload (AUDIT H4)
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` (stacked on P1-6b, not yet merged) / no PR
- Status: done
- What changed: `engine_output.engine_check` runs `troubleshoot` over the export's own selection and parses the validation layer; never raises. `export file` / `export zip` add it to the payload as `engine_check` after writing (non-blocking, exit code unchanged); human mode prints one stderr `warning:` line, `--json` stays quiet on stderr; new `--no-engine-check` flag (backward compatible). SPEC §2.11, CLI skill export rows, CLAUDE.md layout.
- Before: the AUDIT H4 probe (one-rail satin + zero-area fill) exported with exit 0 / 999 stitches and nothing else.
- How it was verified: `tests/test_export_engine_check.py` (14: parser/failure modes with the engine faked, CLI payload/stderr/opt-out, binary differential: H4 probe → "Too narrow satin" + "Border crosses itself"; `--id good` → 0 issues; zip). `docs/evidence/P1-6c/` probe before/after on the H4 design and all 5 reference designs. Full suite **1153 passed, 0 failed, 13 skipped, 2 xfailed**. Reference renders byte-identical to baseline. Cost ~+1 s per export (cap_logo 2.9 vs 1.9 s).
- Lessons / gotchas for future agents:
  - Click's CliRunner mixes stderr into `.output`; any new stderr line on a success path breaks tests that `json.loads(r.output)` — keep `--json` mode stderr-quiet.
  - Troubleshoot issues carry position + `inkscape:label`, not the element id.
  - Our own reference designs carry engine warnings nobody saw (small_lettering 20).
- Follow-up tasks added to ROADMAP: P1-22 (triage reference-design warnings), P1-23 (map engine warnings to element ids).
- Needs Ruky to test on a machine?: no.

### P1-8 — vtracer 1.0 support
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` (stacked on P1-6c, not yet merged) / no PR
- Status: done (Ruky chose: port the code, don't pin)
- What changed: `trace/lineart.py trace_to_svg` uses `vtracer.convert_file(..., Config(clustering="bw", mode="spline"))` when `vtracer.Config` exists, else the 0.6 `convert_image_to_svg_py(colormode="binary")`. Comment in `build_px_document` on 1.0's relative commands / no translate. `pyproject.toml` range unchanged (`vtracer>=0.6`, comment added) — no dependency change. CLI skill row notes both versions work.
- How it was verified: old code under 1.0 fails the lineart end-to-end test (AttributeError), new code passes under both. `tests/test_lineart.py::TestVtracerVersions` (3, run without vtracer: API choice both ways; 0.6-style translate+absolute and 1.0-style relative/no-transform SVG build the same document). Measured on a richer test image (`docs/evidence/P1-8/`): IoU 0.6 vs 1.0 through our pipeline 0.9990 (11 px of ~10.5k), both ≈0.74 vs ink; measurement controls ink/ink=1.0, ink/3px-shift=0.524. `digitize-lineart` end to end: identical fills/strokes/tops/gate/684 stitches; DSTs differ in 11 records by 0.1 mm. Full suite **1156 passed, 0 failed** under both 0.6.15 and 1.0.0. Reference renders byte-identical.
- Lessons / gotchas for future agents:
  - PIL mode "1" images sum as 255 per pixel; mixing that with 0/1 counts gave a nonsense IoU — the ink-vs-ink / shifted-ink controls caught it.
  - Test a second dependency version side by side with `python -m venv --system-site-packages` + install the other version there; the editable package stays importable.
- Follow-up tasks added to ROADMAP: P1-24 (digitize-lineart silently drops small text while reporting gate_ok).
- Needs Ruky to test on a machine?: no — but if you trace your own line art on a new install, vtracer 1.0 is now fine.

### P1-9 — Shipped fonts found on Linux/Windows
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` (stacked on P1-8, not yet merged) / no PR
- Status: done
- What changed: `embroidery/lettering.py shipped_fonts_dir` mirrors the engine's reader (`lib/lettering/paths.py` → `lib/utils/paths.py get_bundled_dir`): `<extension>/fonts/src` beside `<extension>/bin` (Linux/Windows), then the macOS `Resources/fonts/src` walk it already had.
- How it was verified: `font fonts` 0 → 140 (before run from a worktree of the old commit); `font compose --font small_font --text "Ruky Caps"` → 15 elements, 1109 stitches, engine_check 0/0, whole plan rendered and inspected (`docs/evidence/P1-9/`). `TestShippedFontsLayout` (3, no binary: Linux, macOS, none). Full suite **1161 passed, 0 failed, 11 skipped** (2 fewer skips). Reference designs don't use shipped fonts, so not re-rendered.
- Lessons / gotchas for future agents: for any engine-bundled resource (fonts, tiles, palettes, symbols), resolve it the way `lib/utils/paths.py get_bundled_dir` does — the layout differs per OS.
- Follow-up tasks added to ROADMAP: none.
- Needs Ruky to test on a machine?: optional — on your Mac, `font fonts` should still list 140 (the macOS path is unchanged).

### P1-10 — text-to-satin twists "B" / "r" (diagnosed; blocked on Ruky's decision)
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: blocked — needs Ruky (unclaimed; no code changed)
- What was tried: rendered `Br` with routing / curve refit / one-pass each switched off — defect unchanged, so it is not downstream. Compared planned pairs to written paths per column — identical, so the defect is in `plan_text`'s junction cutting: B's upper-bowl column has its inner rail cutting across the letter (overlapping B0, 90° rung fan), the lower bowl splays at the waist, r's arm column runs a rail down inside the stem. The planner's check passes them (`_crossed` sees only consecutive rungs; overlap allowance 48 mm² on B). Built a top-layer self-crossing metric (per column, underlay stripped) and validated it on controls (plain satin 0, split 0, tight snake 4/809; with underlay left on it wrongly scored 1067 — fixed). Compared with Ink/Stitch's shipped `small_font` via `font compose`: 32/33 columns clean.
- Evidence: `docs/evidence/P1-10/` (README with options, plots, metric scripts).
- Lessons / gotchas for future agents:
  - Any stitch-crossing metric must strip underlay first: the top layer always crosses its own underlay.
  - `plan_text("B")` and `plan_text("Br")` plan different columns for the same B — compare plan vs output from the same call.
  - Before building lettering, check the 17 shipped fonts that reach ≤ 6.5 mm (`font fonts`: size_mm × scale[0]).
- Follow-up tasks added to ROADMAP: none yet — depends on Ruky's choice (options 1–3 in the evidence README).
- Needs Ruky to test on a machine?: no — needs a decision.

### P1-11 — JSON error shape for Click usage errors (AUDIT M4)
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed: `cli.py GroupedCLI.main` — with root `--json`, Click usage errors (missing required option, nonexistent `click.Path`, unknown option/command, bad type) print `{"error": {"type": "UsageError", "message", "usage"}}` on stdout + `error:` on stderr, exit 1. Without `--json`: unchanged (Click text, exit 2). SPEC §4.7, CLI skill error note.
- How it was verified: repro before (plain text, exit 2) / after; `tests/test_usage_errors_json.py` (9: five usage-error kinds, human mode unchanged, UserError unchanged, success/help/version, `--json` after the command name). Full suite **1170 passed, 0 failed**.
- Lessons / gotchas for future agents: usage errors are raised during parsing, before `Group.invoke` — an error shim in `invoke` never sees them; override `main`.
- Follow-up tasks added to ROADMAP: none.
- Needs Ruky to test on a machine?: no.

### P1-12 — README: Linux needs libwayland-server0 (AUDIT M7)
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed: README "Install (dev)": the Linux note (bundled `libgbm.so.1` links the system `libwayland-server.so.0`, not shipped; `apt-get install libwayland-server0`), the headless v3.3.0 install into the path binary discovery checks, and the optional engine-source checkout + `schema extract`.
- How it was verified: `ldd` on the bundled libs — only `libgbm.so.1` needs `libwayland-server.so.0` (owned by Debian `libwayland-server0`); other "not found" libs are optional and the engine runs without them, so they are not documented. Discovery path and `schema extract` checked in `binary.py` / `commands/schema_group.py`.
- Lessons / gotchas for future agents: `ldd` "not found" on a PyInstaller bundle overstates requirements — only document what an engine call was seen to fail without.
- Follow-up tasks added to ROADMAP: none.
- Needs Ruky to test on a machine?: no.

### P1-13 — Accept relative paths (AUDIT M5)
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done (approved by Ruky at P0-6)
- What changed: `project.require_absolute` resolves relative paths and `~` against the working directory (`os.path.abspath`: collapses `..`, doesn't follow symlinks) instead of refusing; empty path → `UserError`. `to_absolute` alias. `ProjectFile.load/load_or_create` and `project_lock` now use the resolved value (they discarded it before); the REPL resolves its project once at start. SPEC §1/§2.1, CLI skill rule 4.
- How it was verified: probe — `document open --project p.json --svg design.svg` stores an absolute `svg_path`; export from a subdirectory with `../p.json` and the absolute path from `/` both work. `tests/test_relative_paths.py` (10). Full suite **1180 passed, 0 failed**. Backward compatible: every previously valid (absolute) path is unchanged.
- Lessons / gotchas for future agents: a validate-only helper whose return value callers ignore becomes a bug the moment it starts transforming — check every call site uses the return.
- Follow-up tasks added to ROADMAP: none.
- Needs Ruky to test on a machine?: no.

### P1-15 — CI engine-source pin v3.3.0
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed: `.github/workflows/ci.yml` both inkstitch checkouts `ref: v3.2.2` → `v3.3.0`.
- How it was verified: CI simulated locally (empty HOME/XDG → no binary, fresh caches; engine source at the pinned tag): v3.3.0 → 1106 passed, 0 failed, 85 skipped; v3.2.2 → 3 failed (P1-6b tests of 3.3.0-only facts). Python 3.10–3.12 not run here (3.13 local).
- Lessons / gotchas for future agents: simulate CI with `HOME=<empty dir>` + fresh `XDG_CACHE_HOME`: hides the user-dir binary and the extracted schema cache in one go.
- Follow-up tasks added to ROADMAP: none. P1-14 (Ruky enables Actions) is now unblocked — P1-8 and P1-15 are done.
- Needs Ruky to test on a machine?: no — but P1-14 needs you on GitHub.

### P1-16 — `export zip --png-realistic` sends the engine's realistic flag
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed: `commands/export.py zip`:
  - `--png-realistic` → `format-png-realistic=true` (cites `lib/extensions/zip.py`); it used to send `format-png`, pyembroidery's flat PNG.
  - New `--x-spacing-mm`; `--y-spacing-mm` default 0 → 100 (the engine's default).
  - A missing Inkscape is reported as a named `UserError`.
  - `engine_output.check_zip` requires `*_realistic.png`.
- How it was verified:
  - `tests/test_export_zip_png.py` (9 tests; 7 fail on the old code). This includes a real-engine differential: the x-spacing 30 vs 60 mm repeat widens the DST by 30 mm. A real-engine run with Inkscape checks the archive holds `*_realistic.png`.
  - Looked at both PNGs (`docs/evidence/P1-16/old_vs_new_png.png`).
  - Full suite: 1189 passed, 11 skipped. Reference plan CSVs are byte-identical to the baseline.
- Lessons / gotchas for future agents:
  - The realistic and simple PNGs shell out to Inkscape (`png_simple.generate_png`). The container has none by default; `apt-get install -y inkscape` (1.2.2) works.
  - `BinaryError` keeps only the first 500 characters of stderr, so the cause at the end of a traceback is lost.
- Follow-up tasks added to ROADMAP: P1-25 (`--y-repeats`, `--png-simple`, the DPI options are not exposed).
- Needs Ruky to test on a machine?: yes, briefly. `export zip --formats dst --png-realistic` on a machine with Inkscape; open the `_realistic.png`.

### P1-14 — GitHub Actions enabled on the fork
- Date / agent: 2026-12-10 / Ruky (recorded by Claude Code, cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: — / —
- Status: done (Ruky)
- What changed: Ruky enabled workflows on the fork's Actions tab. "Allow all actions" was already selected in Settings → Actions → General.
- How it was verified: not yet. PR #6's merge commit on main had 0 check runs, so Actions was off then. The first PR to main is the proof that it is on now. Agents can't read the Actions API through the session proxy (403), so check the PR's checks list instead.
- Lessons / gotchas for future agents: "Allow all actions" in Settings is not enough on a fork; the Actions tab has its own enable button.
- Needs Ruky to test on a machine?: no

### P1-10 — text-to-satin: catch stacked columns, fall back, point to shipped fonts (options 2 + 3)
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done (Ruky chose 2 + 3; option 1 → P1-26)
- What changed:
  - `trace/glyph_columns.py`: new `column_shape`, `stacked_columns`, `flag_stacked`, and `STACKED_SHARE_MAX` 0.35 / `STACKED_MIN_OVERLAP_MM2` 0.5, both with measured reasoning. `plan_text` and `_plan_merged` fail a letter with a column stacked on another.
  - `tools text-to-satin`: adds `stacked_share` and a stderr warning in human mode that names the letter and suggests `font compose`.
  - Skills: small-lettering guidance (shipped fonts first).
  - Fixture `small_lettering.svg` rebuilt.
- How it was verified:
  - Each "B" column sewn separately with underlay off: the defect is two columns over the bowl.
  - Survey of 1,116 glyph plans in 10 fonts; 22 of the 23 flagged glyphs inspected by eye, all real defects; misses documented.
  - `tests/test_stacked_columns.py` (20 tests, with synthetic and font controls, plus an engine differential).
  - Full suite: 1209 passed.
  - small_lettering: the "B" is now fill, nothing else moved; the other 4 designs' CSVs are byte-identical.
- Lessons / gotchas for future agents:
  - `reference_designs.py render` reads the committed fixture SVGs, so a change to a tool that builds them shows up only after `build <name>`. A rebuilt fixture trips `test_baseline_was_taken_from_the_current_fixtures` (re-baseline in its own commit).
  - I first committed with `pytest … | tail && git commit`. `tail` exits 0, so a failing suite committed anyway; fixed in the next commit. Check pytest's own exit code.
  - An existing test asserted a defective plan was OK (DejaVu "E" at 20 mm, stem fanned across the arm). Look at what a test pins before trusting it.
  - Serif tucks look like stacking by share alone; the area gate separates them.
  - The planner is not translation-invariant (P1-27).
- Follow-up tasks added to ROADMAP: P1-26 (option 1 with pass rules), P1-27 (position-dependent planning), P1-28 (duplicate skill row).
- Needs Ruky to test on a machine?: optional. Run `python tools/reference_designs.py build small_lettering` (or text-to-satin "Brooklyn NY" at 6 mm in DejaVu Sans Bold) and sew it; the "B" is now a tatami fill. Compare against the same text in `small_font` via `font compose`.

### P1-7 — Phase 1 gate: reference designs vs baseline
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4); Ruky approved running it ("Ok")
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed: no code. `docs/evidence/P1-7/`.
- How it was verified:
  - The committed fixtures render byte-identical to the baseline (all 5 designs: CSV, DST, plan SVG).
  - Rebuilt with today's tools, only small_lettering changes: the P1-10 "B" fill, 1529 → 1527 stitches. I looked at the whole design.
  - Engine warnings: cap_logo 3, round_patch 1, small_lettering 20 (17 rebuilt), others 0.
- Lessons / gotchas for future agents:
  - The safety check refuses `rm $var/...`; write `"${var:?}"`.
  - Byte-identical render files were pruned from the evidence to keep the repo small (each full render is about 2.5 MB).
- Follow-up tasks added to ROADMAP: P1-29 (Needs Ruky: rebuild fixtures and re-baseline).
- Needs Ruky to test on a machine?: no

### P1-29 — Rebuild reference fixtures, re-record the baseline
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4); Ruky approved ("Yes")
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed:
  - `docs/evidence/baseline/` moved to `docs/evidence/baseline-P0-3/`, with a "superseded" note.
  - Fixtures rebuilt (`reference_designs.py build`): only `small_lettering.svg` changed, its "B" now a fill (P1-10).
  - Baseline re-recorded (`render --out docs/evidence/baseline`); its README says what changed and where the old one is.
- How it was verified:
  - 4 designs' CSVs are byte-identical to the P0-3 baseline.
  - small_lettering's CSV is byte-identical to the P1-7 gate's rebuilt render.
  - `test_reference_designs.py` (fixture-hash guard included) and `test_stacked_columns.py` pass.
- Lessons / gotchas for future agents: compare new work against `docs/evidence/baseline/` (the Phase 1 output). Folders P0-3 to P1-7 refer to `baseline-P0-3/`.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-17 — `tools *` passes on the engine's reason
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed:
  - `commands/tools.py run_tool_core` uses `run_extension_full`. Engine stderr goes into the payload as `engine_message` and into the no-change `note`.
  - Tests that faked `tools_mod.run_extension` now patch `run_extension_full` through `tests/engine_fakes.py`.
  - SPEC §2.8 and the CLI skill updated.
- How it was verified:
  - The engine run directly shows the errormsg on stderr with exit 0 and empty stdout.
  - `tests/test_tools_engine_message.py`: 5 tests, a real-engine differential among them; 4 of the 5 fail on the old code.
  - Full suite: 1214 passed, 11 skipped (pytest's own exit code 0).
  - Reference renders are byte-identical to the baseline.
- Lessons / gotchas for future agents:
  - Run directly, the binary needs `INKSTITCH_OFFLINE_SCRIPT=true`, and a document with no `inkstitch_svg_version` makes it want a display.
  - A first tool run after `document open` returns the version-upgraded document even when the tool did nothing (P1-30).
  - `extra_payload`'s truthiness doubles as "pre-processing changed the doc", so don't add report fields to it.
- Follow-up tasks added to ROADMAP: P1-30.
- Needs Ruky to test on a machine?: no

### P1-18 — gate fill-method check: "not checked" instead of a silent pass
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed: `artifact/gate.py` `plan_hash` returns a reason on failure. A failed render adds a `fill_method_not_checked` warning (engine stderr or exception text). SPEC gate row and the CLI skill updated.
- How it was verified:
  - `tests/test_gate_fill_method_not_checked.py` (6 tests; 4 fail on the old code, 1 runs a non-existent binary unmocked, 1 runs the real engine).
  - Full suite: 1220 passed.
- Lessons / gotchas for future agents: `check_ignored_fill_methods` imports `discover`/`run_extension_full` inside the function, so patch them on `cli_anything_inkstitch.binary`.
- Follow-up tasks added to ROADMAP: P1-31 (no-binary case).
- Needs Ruky to test on a machine?: no

### P1-19 — flaky `test_dense_and_simplified_rails_stitch_the_same`: not reproduced
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: ⚠ blocked: not reproducible; unclaimed
- What changed: nothing in code.
- What was tried:
  - 3 back-to-back full-suite runs: 1220 passed each.
  - 32 runs of `TestStitchPlanEquivalence` in 4 parallel workers sharing the engine's on-disk stitch-plan cache: 0 failures.
  - About 10 more full runs during P1-6b … P1-18: all passed.
  - Measured the margin: dense and simplified both give 60 stitches (ratio 1.0), so failing needs at least 3 stitches of difference, an empty plan or an engine crash.
  - Read the engine's cache (`lib/utils/cache.py`): one diskcache per user, cleared wholesale when `check()` warns. The key (`lib/elements/element.py get_cache_key`) covers params, parsed path, style and the previous stitch, so it was not shown to be the cause.
- Lessons / gotchas for future agents: when a test fails once, save its output before re-running; P1-6a didn't, and the cause can't be recovered now. Leading guess: memory pressure in that period (the suite was OOM-killed in the foreground then).
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-20 — engine clamps ship with the package
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed:
  - `schema extract --write-clamp-table` (new, optional flag) writes the mined clamps to `schema/engine_clamps.json`, which is shipped in the wheel. 122 clamps for v3.3.0.
  - `bootstrap_schema()` merges them into the params it lists (30 of them) and records `source.engine_clamps_from`.
  - SPEC §2.4/§3.2 and the CLI skill updated.
- How it was verified:
  - `tests/test_clamp_table.py` (12 tests): the shipped table equals a fresh extraction; on the bootstrap schema `params set --row-spacing-mm 0.05` is refused (before: written silently); `validate static` flags it.
  - `pip wheel .` contains the JSON.
  - Full suite: 1232 passed, 11 skipped, 2 xfailed (pytest exit code 0).
- Lessons / gotchas for future agents: the bootstrap schema refuses params it doesn't list, so clamps on those (fill pull comp, `zigzag_angle`) were never reachable there. Only the 30 listed ones were the gap. When moving to a new Ink/Stitch release, re-run `schema extract --write-clamp-table` or the staleness test fails.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-21 — usual ranges reviewed
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed:
  - Every hand-picked usual range in `schema/bootstrap.py` now has its reason beside it.
  - 10 ranges tightened (e.g. fill `max_stitch_length_mm` 0.1–10 → 1.5–7).
  - `fill_coverage`'s range dropped (wrong unit).
  - Ripple ranges marked unreviewed.
  - SPEC and the CLI skill updated.
- How it was verified:
  - `docs/evidence/P1-21/measure.py` measured engine output at each value, against known-answer controls.
  - `tests/test_usual_ranges.py` (24 tests).
  - No reference design gains a warning.
  - Full suite: 1256 passed, 11 skipped, 2 xfailed (pytest exit code 0).
- Lessons / gotchas for future agents: a test SVG declaring `inkstitch_svg_version` 3 gets `max_stitch_length_mm=3` stamped on its fills by the engine (`lib/update.py _update_to_four`), so "default" measures 3 mm, not 4. Declare version 4 in measurement fixtures.
- Follow-up tasks added to ROADMAP: P1-32 (wrong bootstrap defaults/types; ripple ranges).
- Needs Ruky to test on a machine?: no, though the bounds are starting points until a sew-out (P3-7) confirms them.

### P1-22 — reference-design engine warnings: all harmless
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed: no builder change. `tests/test_reference_designs.py::test_engine_warnings_are_the_accepted_set` pins the 21 accepted warnings, with each verdict stated next to the set.
- How it was verified:
  - Each warned element was rewritten into the form its warning asks for (closed rail broken at the start node, implied rungs drawn in, dangling rung extended) and rendered by the engine. Plans were identical across the whole design: no penetration moves more than 0.001 mm.
  - Control: sliding a rung 1 px changes the plan.
  - Two-rung rails checked against the engine's longest-two rule.
  - Whole-design renders inspected by eye.
  - Full suite: 1261 passed, 11 skipped, 2 xfailed (pytest exit code 0).
- Lessons / gotchas for future agents:
  - An element rendered alone (`stitch_plan_svg(ids=[…])`) can differ from the same element in the design in its opening tie-in, so compare whole designs.
  - The engine's rung-intersection validation is stricter than shapely on a rung that ends exactly on a rail node, while stitching still uses that rung.
- Follow-up tasks added to ROADMAP: P1-33 (ring seam tail).
- Needs Ruky to test on a machine?: no

### P1-23 — engine warnings name their element
- Date / agent: 2026-12-10 / Claude Code (cloud session 01TBisgpV3oh4rCq2wWo73Z4)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed:
  - New `svg/issue_owner.py`: troubleshoot position → element geometry in engine px space; ties settled by re-running troubleshoot on each tied element alone.
  - `validate run` and export `engine_check` issues now carry `id` (or `id: null` + `id_candidates`).
  - SPEC and the CLI skill updated.
- How it was verified:
  - `docs/evidence/P1-23/ground_truth.py`: per-element troubleshoot runs as truth on all 5 reference designs. 21/21 issues traced to the right element; geometry alone 0 wrong, 5 ties, all settled by the engine.
  - `tests/test_issue_owner.py` (13 tests, including a mm-unit document with a transformed group, with a raw-coordinates control).
  - Full suite: 1274 passed, 11 skipped, 2 xfailed (pytest exit code 0).
- Lessons / gotchas for future agents: a fill's area contains every point of a letter on top of it, so geometry alone can't separate them. The engine's own per-element run can. The tie-breaking runs cost about 1–2 s each; the full suite went from ~290 s to ~375 s because export tests now pay for them.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-24 — digitize-lineart reports ink it did not stitch
- Date / agent: 2026-12-10 / Claude Code (cloud sessions; started in 01TBisgpV3oh4rCq2wWo73Z4, finished in a follow-up session)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed:
  - `trace/lineart.py uncovered_ink`: judges each ink pixel against the strokes (registered onto the medial axis), groups leftovers, reports patches ≥ 1 mm² that reach more than a line width past stitched ink.
  - `tools digitize-lineart` payload: `uncovered_ink: [{bbox_mm, area_mm2}]` and `coverage_ok`; human-mode stderr warning; overlay paints uncovered ink magenta. `gate_ok` unchanged (report, not block).
  - CLI skill row updated.
- How it was verified:
  - `docs/evidence/P1-24/coverage_controls.py`: the test image is drawn from code, so each shape's pixels are known. base reports only the text, no_text nothing, text_free only the text.
  - base_2x reports the text and 47.6 mm² of the eye outline. Checked on the exported DST (`preview stitch-sim`): that half of the ellipse really is not sewn (cause: P1-35).
  - `tests/test_lineart.py`: `TestUncoveredInk` (10 synthetic-raster tests), `TestUncoveredInkOnTheCommand` (real engine, with/without text), and the existing end-to-end test now asserts a clean drawing reports nothing.
  - Full suite: pytest exit code 0 (1285 passed, 12 skipped, 2 xfailed; every skip is a missing fixture, Inkscape or stitchpilot).
- Lessons / gotchas for future agents:
  - The WIP note called base_2x a false positive. It was a true one: look at the sewn file before tuning a detector to stay quiet.
  - An area threshold in mm can't separate corner nubs from dropped marks: the same nub is 1 mm² at 50 mm and 4 mm² at 100 mm. Reach past stitched ink, relative to line thickness, separates them (nubs ≤ 1x, dropped letters ≥ 3.5x).
  - `pyproject` sets `addopts = "-q"`, so `pytest -q` prints no pass/fail summary line; check the exit code or pass `-o addopts=""`.
- Follow-up tasks added to ROADMAP: P1-35 (step-5 alignment deletes real strokes at higher resolution).
- Needs Ruky to test on a machine?: no

### P1-35 — digitize-lineart step 5 measures, not snaps
- Date / agent: 2026-12-10 / Claude Code (cloud session, follow-up to P1-24)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #7 (merged 2026-12-10)
- Status: done
- What changed: `lineart.stroke_offset` registers the centerlines onto the ink's distance field; step 5 of `tools digitize-lineart` applies that measured offset instead of matching bboxes. `uncovered_ink` shares the helpers.
- How it was verified:
  - Probe (`docs/evidence/P1-35/probe_offset.py`): before step 5 the engine's strokes already sat on the ink's centerline (10.5 px for a 6 px line after an 8 px margin). The measured offset is (0, 0) on all four control images.
  - base_2x: spurs removed 4 → 0; eye outline unstitched 55.6% → 0.0%; only the text reported. Whole sewn designs inspected (`preview stitch-sim`).
  - New and extended tests fail on the old step 5 and pass now.
  - Full suite: 1287 passed, 12 skipped (same environmental skips as P1-24), 2 xfailed (pytest exit code 0).
- Lessons / gotchas for future agents: "position must be measured" was right, but a bbox is the wrong measurement for centerlines, which sit half a line width inside their ink.
- Follow-up tasks added to ROADMAP: P1-36 (recovery pass stitches a chord across a thick ring).
- Needs Ruky to test on a machine?: no

### CI on main — first full CI run of the Phase 1 work
- Date / agent: 2026-12-10 / Claude Code (cloud session, follow-up to P1-24/P1-35)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #8 (merged 2026-12-10), then this entry's PR
- Status: done
- What changed:
  - PR #8: `tests/test_pair_rungs.py` imported `from tests.test_artifact_gate`. CI runs plain `pytest`, which puts `tests/` on `sys.path`, not the repo root, so collection failed on every job and PR #7 merged with no test run on CI. Now `from test_artifact_gate import make_project`, like `tests/test_engine_gate.py`.
  - `.gitattributes`: reference fixtures `-text`. On PR #8's CI, Linux py3.10–3.12 passed; Windows failed only `test_baseline_was_taken_from_the_current_fixtures` ("cap_logo.svg changed since the baseline") because the Windows checkout converted the fixtures to CRLF.
- How it was verified: plain `pytest` on test_pair_rungs.py fails before, 8 passed after. The Windows fix can only be confirmed on CI.
- Lessons / gotchas for future agents: run plain `pytest` (as CI does), not only `python -m pytest`, which adds the working directory to `sys.path` and hides bad imports. A test that hashes files breaks on Windows checkouts unless `.gitattributes` keeps them byte-exact.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-28, P1-25, P1-36, P1-27 — Phase 1 batch (roadmap thread)
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #10
- Status: done
- What changed:
  - P1-28: duplicate `text-to-satin` row removed from the CLI skill.
  - P1-25: `export zip` gains `--y-repeats`, `--png-simple`, `--png-simple-line-width-mm`, `--dpi-realistic`, `--dpi-simple` (names and defaults from `lib/extensions/zip.py Zip.__init__`); `check_zip` requires `*_simple.png` when asked. SPEC and skill updated.
  - P1-36: the recovery pass skips ink components thicker than its 9 px band (`RECOVER_MAX_HALF_PX`), so a thick ring is no longer "recovered" as a chord.
  - P1-27: `plan_text` plans each glyph in its own font frame and moves the result into place.
  - `tests/test_flat_joints.py` had a second `from tests.` import (only reached with the engine installed).
- How it was verified:
  - P1-25: real-engine differentials (`TestRealEngineP1_25`): y spacing moves the second row only with 2 rows; doubling DPI doubles the PNG; thicker line width puts more thread on the canvas (also checked by eye). Inkscape was installed in the container for this (`apt-get install inkscape`).
  - P1-36: controls unchanged at 1x; base_2x recovers only the tick; whole sewn design checked (`docs/evidence/P1-36/`).
  - P1-27: B plans identically at five positions; small_lettering letters keep pass/fail (`docs/evidence/P1-27/`).
  - New tests fail on the old code.
- Lessons / gotchas for future agents:
  - With Inkscape installed, tests that skipped before (realistic render) run too.
  - The lettering planner is numerically sensitive to translation. Plan in a fixed frame and move the result, or the same glyph can plan differently.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-30, P1-31 — document version stamp, "changed", gate without engine
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #10
- Status: done
- What changed:
  - P1-30: `document open` stamps a new document with the engine's current `inkstitch_svg_version` (4; pinned to `lib/update.py` by `tests/test_svg_version.py`), written as `inkstitch:inkstitch_svg_version` like the engine's. Unversioned documents that already carry params keep 3 (legacy). When several stamps exist, the engine-written one is kept. Tools judge `changed` by the art outside `<metadata>` and list metadata the engine wrote as `engine_metadata_written`.
  - P1-31: with no binary, the gate gives one design-level `fill_method_not_checked` warning instead of nothing.
- How it was verified:
  - Found while reproducing P1-30: the old stamp (3) made the engine run its 3 → 4 update on every new document, which writes `max_stitch_length_mm="3"` onto fills. Differential test: open → `params set auto_fill` → export sews at most 3.0 mm with the old stamp and 4.0 mm now.
  - A tool that does nothing on a fresh document now reports `changed: false`; a real engine edit (control) still reports `changed: true`.
  - Full suite: 1307 passed, 11 skipped, 2 xfailed; the one failure was a faked-engine test that echoed the unchanged document and expected `changed: true`. It now sends a real edit, and a new test pins that an echo is no change.
- Lessons / gotchas for future agents:
  - The committed reference fixtures carry version 3, so baselines don't move. Rebuilding them now stamps 4, so their fills would sew at the engine's 4 mm default instead of 3 mm. Expect that if P1-29-style rebuilds happen again.
  - The engine reads the first `inkstitch_svg_version` in document order and writes its own namespaced one, so stale plain stamps make it re-run its update forever.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no, but new designs now sew fills at 4 mm max stitch length (the engine's default) where they used to get 3 mm.

### P1-32 — mined param table; stitch types the engine never reads
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #11
- Status: done
- What changed:
  - `schema/engine_params.json` (new, written by `schema extract --write-clamp-table` next to the clamp table): type, default, unit, value_kind, options/enum/labels and gui_text of every param the bootstrap schema lists, mined from the engine. `bootstrap_schema()` lets it win over the hand values. Fixes e.g. auto_fill max stitch 3.0 → 4.0, running stitch length 1.5 → 2.5, cross_stitch fill_coverage float 1.0 → int 50, `ties` boolean → dropdown index, guided_fill_strategy labels → index.
  - `range_warnings` now also checks list-valued params (`value_kind` multi_float/multi_int). It skipped them before, also on the extracted schema, so a 0.3 mm running stitch never warned.
  - Ripple usual ranges reviewed by measurement: line_count has no fixed range (line spacing = shape size / count); exponent 0.5–2.0; skip_start/skip_end min 0, no max. `params set` warns when skip_start + skip_end >= line_count, because the engine then drops both (`lib/stitches/ripple_stitch.py _adjust_skip`).
  - Stitch-type definers: `legacy_fill` now writes `fill_method="legacy_fill"` (was `auto_fill="False"`), `manual_stitch` writes `stroke_method="manual_stitch"` (was `manual_stitch="True"`), in bootstrap and the extractor map. Switching type strips those pre-v4 attrs. `classify` recognises `stroke_method="manual_stitch"`.
  - Removed the invented `cross_stitch_half` type; half crosses are `cross_stitch` + `cross_stitch_method half_cross` (added to the bootstrap).
- How it was verified:
  - Shipped table equals a fresh extraction; every bootstrap param's contract equals the extracted one.
  - Plan differentials with the engine: `--stitch-type legacy_fill` and `manual_stitch` used to sew exactly the default tatami / running stitch on a new document; now legacy fill equals the engine's own `fill_method="legacy_fill"` plan, and manual stitch puts needles only on the path nodes. `fill_method="cross_stitch_half"` sews exactly tatami; half_cross differs.
  - Ripple measurement has a known-answer control (defaults: 10 turns, ~1 mm apart). The first version clustered radii into rings, failed its control (3 rings), and was replaced after plotting the plan: a closed ripple is one spiral.
  - New tests fail on the old code.
- Lessons / gotchas for future agents:
  - Since P1-30 stamps new documents as version 4, any attribute only `lib/update.py` reads is now dead on new documents. `legacy_fill` broke that way in PR #10; `manual_stitch` was already dead (its update runs only for versions 1–2).
  - A test document born with inkstitch attrs and no version is stamped 3 and gets 3 mm fills, so differential tests should carry a version 4 stamp.
- Follow-up tasks added to ROADMAP: P1-37 (`bean_stitch` writes a stroke_method the engine does not know).
- Needs Ruky to test on a machine?: no

### P1-33 — ring seam tie-in tail (checked: not a defect)
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #12
- Status: done (no code change)
- What changed: `tests/test_ring_seam.py` (guard: the cap_logo and round_patch rings keep every needle drop, locks included, between their rails); evidence in `docs/evidence/P1-33/`.
- How it was verified: radius of every ring needle drop in the engine's plan against the rail radii known by construction (control: max and min radius equal the outer and inner rail to 0.02 mm). Zoomed plan render around the seam.
- Lessons / gotchas for future agents: at 2 px line width, a whole-design render can make a stitch on a circle's extreme point look like it sticks out past its neighbours. Measure radii before calling it a tail.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-34 — faster warning attribution
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #12
- Status: done
- What changed: `svg/issue_owner.py attribute` narrows geometric ties before any confirming troubleshoot run: (a) drops candidates whose engine classes cannot raise the message, using `schema/engine_warnings.json`, mined from `lib/elements/*.py` by `extract_warning_owners` and written by `schema extract --write-clamp-table`; (b) prefers an element whose outline carries the point over one whose area contains it. `narrow=False` keeps the P1-23 behaviour, which the P1-23 evidence script now uses.
- How it was verified: `docs/evidence/P1-34/attribution.py` against the per-element known answer: 0 wrong and 0 unresolved of 21, with confirming runs down from 8 to 2. Unit tests cover both directions: a satin message drops the fill under it, and a fill-only message at the same point drops the satin. The shipped table is pinned to a fresh extraction.
- Lessons / gotchas for future agents: a satin ring's closed rails count as an area in `_geometry`, so everything inside the ring "lies on" the ring. The outline-only view (b) is what separates them.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-37 — bean_stitch wrote a stroke_method the engine does not know
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #12
- Status: done
- What changed: `--stitch-type bean_stitch` writes `bean_stitch_repeats="1"` (bootstrap and extractor map) instead of `stroke_method="bean_stitch"`, and keeps a non-zero repeat count the element already has. `classify` calls a running stroke (no stroke_method, `running_stitch`, or the old `bean_stitch`) with any non-zero repeats a bean stitch, otherwise a running stitch. Switching type strips the old `stroke_method="bean_stitch"`. The bootstrap bean type also gained `ties`, like running_stitch, since a beaned running stitch now classifies as bean. SPEC updated.
- How it was verified: plan differential: `--stitch-type bean_stitch` equals the engine's own `bean_stitch_repeats="1"` plan and differs from the running stitch; the old `stroke_method="bean_stitch"` alone sews exactly the running stitch. New tests fail on the old code.
- Lessons / gotchas for future agents: a first guess at a bean point-count formula (1 + 3(n-1)) was wrong because of lock stitches. Compare against the engine's own direct encoding instead.
- Follow-up tasks added to ROADMAP: none
### P1-26 — junction search for failed satin letters
- Date / agent: 2026-12-10 / Claude Code (cloud session, P1-26 thread)
- Branch / PR: `claude/project-thread-p8at56` / PR #14
- Status: partly done (rules 1, 3, 4 met; rule 2 not met literally; rule 5 shows the "B" waist still tangles)
- What changed:
  - `planner/autostrokes.py letter_strokes(choices=, options_out=)`: a junction can be cut another way: a named pair of ends runs through, or none does (a corner). With neither argument the planner is unchanged.
  - `trace/glyph_columns.py plan_text(search_junctions=True)`: a letter that fails is re-planned with each junction cut every other way (one, then two junctions, at most 160 plans). A re-cut is kept only if it passes the unchanged checks (flat_check, flag_stacked) and a quality gate (`plan_quality`, `_search_gate`): each of six measures at or under the 90th percentile of the 1,135 survey plans that already pass. A passing letter is never searched.
  - CLI skill: the text-to-satin row mentions the re-cut and its payload keys.
- How it was verified:
  - Survey (10 fonts × 62 chars × 6/4 mm, re-run on main first): 84 → 59 failing, 0 newly failing. I looked at all 25 re-cut letters; 6 are weak, and they are named in the evidence README.
  - The checks alone let 61 re-cuts through, many plainly wrong when drawn, which is why the gate exists. Each gate measure was added after a re-cut I looked at, or rule 3, caught a bad one.
  - Rule 3: 9 letters changed at 10/20/30 mm. None got worse; DejaVu Q 20 mm 44 → 0 top-layer crossings.
  - small_lettering: every non-loop column 0 crossings except one pull-comp crossing in the 4 mm "E". Ring seams were checked against a perfect-annulus control (same 4 crossings), lock stitches against ties off. Whole design looked at before and after.
  - Full suite: 1343 passed, 15 skipped, 2 xfailed. New `tests/test_junction_search.py` includes an engine differential.
- Lessons / gotchas for future agents:
  - The flat check's bare rule counts only "sewable" area, so thin serif letters pass with whole arms bare. Don't treat `plan_ok` as "looks right".
  - The stacked detector skips a column that comes out on both sides of another ("a crossing"), so a Q tail laid along the ring and out the other side passes it.
  - Top-layer crossings with ties on include the tie-in. Measure with `docs/evidence/P1-26/strip_measure.py --no-ties`.
  - The reference fixture was not rebuilt. Rebuilding makes small_lettering's "B" satin (1533 → 1546 stitches), and that needs a P1-29-style re-baseline.
- Follow-up tasks added to ROADMAP: P1-26a (seam crossings in loops, Needs Ruky), P1-26b (B waist between-column tangle, other weak re-cuts).
- Needs Ruky to test on a machine?: no

### P1-26b — the "B" waist: join split bowl pieces
- Date / agent: 2026-12-10 / Claude Code (cloud session, P1-26 thread)
- Branch / PR: `claude/project-thread-p8at56` / PR #14
- Status: done (P1-26c follow-up for letters that pass as planned)
- What changed:
  - `glyph_columns._join_text_seams` (plan_text `join_seams=True`): in a letter the junction search re-cut, strokes split at a hard seam (`column_checks.seams`) are chained, re-planned with plan_text's steps, and the joined columns' rails are laid on the outline. The result is kept only if every check and the gate pass, with fewer hard seams and no more fans. This is plan_shapes' existing artwork join, applied to text.
- How it was verified:
  - A whole-letter crossing count (within + between columns, underlay and ties off) sees the tangle: DejaVu Sans Bold "B" 6 mm 79 → 41; all its columns 0. Sewn render and whole small_lettering looked at: only the B changes.
  - Allowed on all letters, the join helped 18 of 19 and hurt Caladea "c" (4 → 19). No plan-level measure separated it; a zigzag estimate failed its engine control 5/19. So the join is limited to re-cut letters.
  - Survey unchanged (59 failing, none newly failing); 10/20/30 mm: nothing new changes. Full suite: 1364 passed, 15 skipped, 2 xfailed.
- Lessons / gotchas for future agents:
  - Within-column crossing counts move when the number of columns changes: joining two columns turns between-column crossings into within-column ones. Compare whole-letter counts for such changes.
- Follow-up tasks added to ROADMAP: P1-26c.
- Needs Ruky to test on a machine?: no

### P2-1 — validate decode
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: `validate decode <file>` (`engine_output.decode_machine_file`): stitches, jumps, trims, color changes, stops, threads, longest stitch, longest jump, longest thread, and bounding box in mm. JEF is read with the P1-5 settings. SPEC and skill updated.
- How it was verified: known-answer patterns built with pyembroidery and written the way the engine writes them (`trims`, `full_jump`), in DST, PES, JEF and EXP. Engine export of cap_logo reproduces the P1-5 decode (4874 stitches; 3 trims in DST/JEF, 5 in PES; 2 color changes) and its 50 × 50 mm size. The JEF test also shows the default reader gets a different trim count.
- Lessons / gotchas for future agents: a stitch-to-stitch "longest stitch" says 7.09 mm for wide_shape's DST but 14.09 mm for its PES, because DST splits the 14 mm satin stitches into jump + stitch. Measure thread from needle drop to needle drop until a trim cuts it (`longest_thread_mm`, 14.09 mm in all three formats). Also: test patterns must be written with the engine's settings, or JEF holds no trims at all.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P2-2 — preview density (low / ok / high)
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: `preview density` plus `embroidery/coverage.py`. "Low" cannot come from penetration counts (P1-4: a plain wide satin covers fully at 0.61 penetrations/mm²), so it measures thread coverage of the art instead. Each plan stitch is drawn 0.37 mm wide (the engine's realistic-render thread, `lib/svg/rendering.py stitch_height`) over the art area (fills even-odd, satins between rails). A cell is low when it is ≥ 75% art and covered < 0.37/0.6. "High" reuses the density-map hotspots.
- How it was verified: `docs/evidence/P2-2/controls.py` runs fills at row spacing 0.25–1.5 mm through the engine. Median coverage tracks 0.37/spacing (0.92 vs 0.92 at 0.4 mm; 0.46 vs 0.46 at 0.8 mm), 0.5 mm has no low cells, and 0.8 mm and wider is > 90% low. Satins flag from zigzag spacing 1.0 mm. All five reference designs: 0 low cells, 0 hotspots. Looked at the whole cap_logo map and a sparse-fill control (`cap_logo_and_sparse_fill.png`).
- Lessons / gotchas for future agents: a 7 px thread at 0.05 mm/px under-reported every coverage by ~5%, so the raster is sized so the thread is exactly 8 px. Cells that hold a non-integer number of rows alias, so unit tests use spacings that divide the cell.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P2-3 — validate lint
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: `validate lint` (`lint.py`) runs these checks: satin width (the gate's thresholds), long stitches (> 8 mm warning, > 12 mm error, needle drop to needle drop inside each plan section), hammering runs of short stitches (4+ under 0.3 mm), tiny strokes/satins (< 1 mm), text-to-satin lettering under 4 mm cap height, and hoop fit (rotation allowed). SPEC and skill updated.
- How it was verified: every check has a document that triggers it and a control that doesn't (tests/test_validate_lint.py). Short-run threshold: on all five reference designs, runs of sub-0.3 mm stitches are at most 2 long (lock stitches), so 4 never fires on them, while a manual stitch with nodes 0.2 mm apart does. cap_logo, round_patch and tight_curves lint clean; small_lettering gets only `width_narrow` warnings (0.6–0.95 mm letter columns); wide_shape's plain 14 mm satin is the one error.
- Lessons / gotchas for future agents: the gate's satin width check calls wide_shape's split satin (14 mm column, 7 mm split stitches) unstitchable. Lint drops width_max/width_wide when the satin sets `max_stitch_length_mm` and lets the plan judge stitch length.
- Follow-up tasks added to ROADMAP: P2-8 (the same false width_max in the editor gate).
- Needs Ruky to test on a machine?: no

### P2-4 — tools cleanup options and dry run
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: `tools cleanup` maps every option of the engine's Cleanup (`lib/extensions/cleanup.py Cleanup.__init__`: thresholds, which kinds to remove, empty groups). `--dry-run` runs the same removal on a scratch copy and returns `would_remove` ids: the engine's own dry run only prints text to stderr, which is translated and fragile to parse. Real runs report `removed` and stay one undo step.
- How it was verified: a document with one removable object of each kind next to a keeper of the same kind. The dry run lists exactly the 4 removable ids and leaves the file byte-identical; the real run removes exactly those and undo brings them back; the keep flags and thresholds change the list as the engine's code says.
- Lessons / gotchas for future agents: the old `--keep-empty-groups` in SPEC was never implemented. The command took no options at all.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P2-5 — before/after evidence script
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: `tools/evidence_compare.py`. Takes a before and an after (SVG exported through the engine, or any machine file), writes `docs/evidence/<TASK>/compare.png` (both whole designs side by side, one scale, one colour per colour block) and `compare.json` (both decodes from `engine_output.decode_machine_file` and the difference).
- How it was verified: tests/test_evidence_compare.py (machine-file input; a 14 mm stitch DST splits is drawn as one thread; default out dir; an SVG through the engine with zero difference against itself). Sample docs/evidence/P2-5/: the P0 baseline wide_shape DST against today's export, zero difference, looked at the whole image. A sparse-fill before/after by hand showed the change (+940 stitches) where expected.
- Lessons / gotchas for future agents: draw from needle drops, not from the command stream, or DST's split satin stitches show as travel (the same trap as P2-7).
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P2-7 — stitch-sim colours and DST split stitches
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: new `embroidery/needle_path.py` (`thread_blocks`, `split_limit_mm`) follows the thread per colour block and labels each segment stitch / split / travel / jump. `preview stitch-sim` draws from it, one colour per block, split stitches as thread, untrimmed travel dashed dark grey, cut-thread moves dashed light grey; it reports `color_blocks`, `colors`, `split_stitches`, `untrimmed_travel`, `split_limit_mm`. `tools/evidence_compare.py` uses the same module (it used a Euclidean 12.1 mm test before; pyembroidery splits per axis).
- How it was verified: tests/test_preview_stitch_sim.py: known-answer patterns written with the engine's writer settings (DST split 14 mm stitch, 8 mm untrimmed travel, trimmed move, a 10 × 11 mm diagonal DST keeps whole, PES keeps 14 mm whole, limit read from the writer). The two render tests fail on the old code. Old vs new render of the whole wide_shape DST (docs/evidence/P2-7/), and the new render of cap_logo DST (three colours, no split stitches, 3 trims).
- Lessons / gotchas for future agents: the baseline `*.sim.png` images were not produced by the old stitch-sim code; don't use them as its reference. PES snaps thread colours to its palette (#ff0000 reads back as #ed171f).
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P2-8 — gate width check on split satins
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: `artifact/gate.py check_satin` judges the stitch the needle makes: min(width, `max_stitch_length_mm`) when the satin sets a split length (`SatinColumn.max_stitch_length_px`; 0 or unset = no split). Over 12 mm is still `width_max`, over 8 mm `width_wide`; a wide column split short enough gets a non-blocking `width_split` warning. `validate lint` drops its own special case and reuses the gate. Second fix found on the way: the bootstrap schema had no `fill_method_default`, so without an extracted schema cache (CI, fresh containers) `default_fill_method()` said `auto_fill` and the gate failed wide_shape for an explicit `fill_method="tatami_fill"`, 3.3.0's default. `engine_params.json` now carries the mined default and `bootstrap_schema()` uses it.
- How it was verified: tests/test_artifact_gate.py::TestSplitSatin (20 mm column: unsplit and split 0 error, split 7 passes with only width_split, split 10 width_wide, split 13 width_max; engine differential: the engine gate's longest stitch drops from > 19 mm to ≤ 7 mm with the split). The editor gate on wide_shape now reports only wide_satin's real width_max error and the wide_split note. The two fill-default tests fail on the old code.
- Lessons / gotchas for future agents: a schema fact missing from the bootstrap tables silently changes gate results between a machine with an extracted cache and one without. Random split jitter can stretch a split piece past the split length; the engine gate measures the real stitches.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P2-6 — Phase 2 gate
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: CLI skill: `validate lint` and `validate decode` rows in the Validate table, `preview density` in the Preview table, stitch-sim QA notes for the new colours and travel shading, a "Before/after evidence" section for `tools/evidence_compare.py`. `docs/evidence/P2-6/run_phase2_tools.py` runs every Phase 2 tool on the five reference designs.
- How it was verified: `docs/evidence/P2-6/summary.json` and the five stitch-sim renders, looked at whole. Every finding is an expected one (wide_shape's deliberately too-wide satin; small_lettering's self-crossing letter rails, which P1-26 owns). Density: 0 low / 0 high everywhere; cleanup dry run removes nothing; evidence_compare self-diff zero.
- Lessons / gotchas for future agents: the editor gate checks rail crossings and lint does not, so small_lettering lints clean but fails the gate until P1-26 lands.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P3-1 — cap context
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: `document set-context --cap-style structured|unstructured|trucker|beanie --cap-frame wide-angle|standard|flat`, stored as `cap_style` / `cap_frame` in the project context (so `element list` / `describe` show them) and validated when set through `--set KEY=VALUE` too. The labels are ours, not the engine's: Ink/Stitch has no notion of caps. Frame types: wide-angle = commercial ~270° cap driver, standard = ~180° cap frame, flat = hooped flat.
- How it was verified: tests/test_context.py (stored and surfaced, every choice accepted, unknown values refused both ways, undo and unset).
- Lessons / gotchas for future agents: P3-2's size limits should key off `cap_frame` (a wide-angle driver allows a wider design than a 180° frame); keep every number a tunable default with its source (WHITEPAPER 3.1).
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P3-2 — cap size and bill-seam check
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: new `cap.py` (limits plus sources) and three `validate lint` warnings when the context names a cap: `cap_height` (structured/trucker 2.1 in = 53.3 mm, unstructured 2.0 in = 50.8 mm, beanie 50.8 mm as an unsourced assumption), `cap_width` (standard ~180° frame 4.5 in = 114.3 mm, wide-angle 5.5 in = 139.7 mm front only, flat = the hoop check), `cap_bill_gap` (under 3/8 in = 9.5 mm above the bill seam; the planned gap comes from context `cap_bill_gap_mm`, since placement is the operator's choice). Every limit can be overridden through context keys. The lint payload shows the limits in force as `cap`.
- Sources: BERNINA "JEI E 16 Cap Embroidery" (height rule, 2.10–2.25 in standard, 2.0 in low profile, 3/8–1/2 in above the seam), Melco's cap guide (same rule), OTTO Cap (front max 4.5 in wide), supplier front imprint area 5.5 in. None says what a 270° driver can wrap to the sides; that needs the machine's field spec.
- How it was verified: tests/test_cap_limits.py: each limit on both sides of its threshold, beanie skips the bill, overrides, and an engine-backed lint of cap_logo (50 × 50 mm plan: clean on a structured front, cap_height and cap_bill_gap with a 45 mm limit and a 5 mm gap).
- Lessons / gotchas for future agents: the size is the plan's needle extent, not the art's bounding box, so pull compensation and underlay are included.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no (P3-7 covers the cap sew-out)

### P3-3 — tools sequence --cap
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: `tools sequence --cap [--dry-run]` and `embroidery/sequence.py`. Document order is stitch order (`lib/elements/utils/nodes.py iterate_nodes`). Siblings are cut into runs that sew one colour (`node_to_elements`: fill, then stroke, reversed by stroke_first), and only units inside a run move, so no colour change is added and no fill passes its outline. Inside a run: rows by vertical overlap, bottom row first; in a row, the unit nearest the design's centre line, then left outward, then right outward. `text-to-satin` letter groups and groups holding engine `*-underpath` travel are moved whole, never reordered inside (that would strand the route). After a reorder every unit but the run's last ends in `trim_after`; the last keeps the old last unit's trim state.
- How it was verified: tests/test_tools_sequence.py: two rows of three squares sew bc, bl, br, tc, tl, tr, checked in the engine's own PES output against the original order as the control; colours never pass each other; letters inside a group are ordered; dry run and undo; trims; and a two-word engine test where the longest thread goes from 22.0 mm (original order) to 4.0 mm. On the reference designs: cap_logo moves 2 letters, small_lettering 12 units, round_patch none. Looked at the whole small_lettering before/after (docs/evidence/P3-3/).
- Lessons / gotchas for future agents: reordering changes which jumps exist, so trims have to move with it. A design that relied on a long jump being read as a trim (DST: 3+ jumps) loses that trim when the jump gets shorter. PES hides it, because its reader treats long jumps as trims, so check DST.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: yes, in P3-7 (sequence on the cap reference design)

### P3-4 — cap presets
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: built-in presets shipped in `src/cli_anything_inkstitch/presets/`: `cap-structured-satin` (contour + zigzag underlay, pull comp 0.25 mm), `cap-structured-fill` (crossed 45/-45 underlay at 1.0 mm, pull comp 0.15 mm), `cap-unstructured-satin/-fill` (contour only, 0.2 mm; one default underlay layer, 0.1 mm), `cap-beanie-satin/-fill` (knit numbers, 0.35 / 0.3 mm, cross-hatch). Each JSON carries `why` and `sources`. `params apply-preset --preset cap` picks `cap-<family>-<satin|fill>` from the context's `cap_style` (trucker counts as structured) and the element's stitch type. `list-presets` lists built-ins (`builtin: true`); a user preset of the same name wins. The bootstrap schema now lists `pull_compensation_mm` / `pull_compensation_percent` on auto_fill (`FillStitch.pull_compensation_px` / `pull_compensation_percent`, contract from engine_params.json): before, the CLI refused fill pull comp on any machine without an extracted schema.
- Sources: Melco's cap guide (light density, crossed, diagonal underlay; fill direction not parallel to the seam); cap guides on structured vs unstructured (stronger underlay and tighter pull comp on structured, softer on unstructured); the digitization skill's fabric and fill pull-comp tables. All are starting points.
- How it was verified: tests/test_cap_presets.py: every built-in validates against the schema; context and element pick the right preset; user presets win; engine differential per kind: satin 1273 → 1370 stitches, top edge +0.2 mm; fill 1273 → 1474, width 40.0 → 40.6 mm (0.15 mm + the ~0.13 mm row rebuild per end, as the skill says).
- Lessons / gotchas for future agents: a param missing from the bootstrap list is refused on every machine without an extracted schema cache (CI, fresh containers), so a preset that validates on a dev box can fail there. The preset test validates against the schema the test run loads.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: yes, in P3-7

### P3-5 — small cap text rules
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: `cap.text_findings`, run by `validate lint` when the context names a cap, gives one warning per `text-to-satin` lettering group for each of: `cap_text_small` (capitals under 0.25 in = 6.35 mm, Printful's hat guide; `cap_min_text_mm`); `cap_text_underlay` (columns under 2 mm without center-walk underlay, or with zigzag: WHITEPAPER 3.1 center run, skill §5); `cap_text_narrow` (sewn width under 1 mm, skill §12). For a narrow column the suggested `pull_compensation_mm` is the fabric's share (0.2 mm twill, 0.35 mm beanie, `cap_fabric_pull_comp_mm`) plus half the missing width; pull comp is per side (`SatinColumn.pull_compensation_px`, "mm (each side)"). Built-in preset `cap-small-text-satin` (center walk only, pull comp 0.2 mm). `lint.lettering_heights` is shared with `text_small`.
- How it was verified: tests/test_cap_text.py: each check on both sides of its threshold, overrides, a suggestion that clears its own warning, the preset validates, and small_lettering on a structured cap ("EST 2026" 4.2 mm and "Brooklyn NY" 6.3 mm too small; its columns already have center walk; 11 "EST 2026" columns of 0.76–0.98 mm get suggestions, and setting them clears the warning). The cap presets' engine differential (P3-4) shows satin pull comp widening the plan.
- Lessons / gotchas for future agents: pull comp on a satin is per side, and the fabric's share only restores the drawn width. A suggestion that ignores that never clears its own warning.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: yes, in P3-7

### P3-6 — cap-digitizing skill
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #13
- Status: done
- What changed: new `skills/cap-digitizing/SKILL.md`: the workflow (context → presets → sequence → optimize-trims → lint → DST decode → stitch-sim), the style and frame tables with limits, what each lint finding means, the presets and when not to use them, small-lettering fixes, how the sequencing works, verification notes, what is not covered yet (3D puff, side panels, automatic fill angle), and sources. Fix found while running it: `params apply-preset --preset cap` refused a `fill_method="tatami_fill"` element; it now maps every default-fill name (`fill_method_aliases`).
- How it was verified: ran the skill's commands as written on cap_logo (docs/evidence/P3-6/): lint clean, DST 5539 stitches / 3 trims / longest thread 3.62 mm, and looked at the whole stitch-sim render. New test for the tatami case in tests/test_cap_presets.py.
- Lessons / gotchas for future agents: run a skill's example commands as written before shipping it. The first real run found a bug that every unit test had missed.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: yes, P3-7 is the cap sew-out gate

### P4-1 — satin spacing from column width
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #15
- Status: done (started before the P3-7 sew-out; Ruky asked to continue)
- What changed: `params auto-spacing [--ids] [--thread-weight] [--percent] [--overwrite] [--dry-run]` and `embroidery/spacing.py`. The engine reads one `zigzag_spacing_mm` per satin (`lib/elements/satin_column.py SatinColumn.zigzag_spacing`), so the command picks one per element from its median nearest-rail width (a split satin by its split length, as the gate does since P2-8): under 1.5 mm 0.45, 1.5–7 mm left unset (engine 0.4), 7 mm and over 0.36. Thread offsets from Wilcom's thickness table, `--percent` like Wilcom's Auto Spacing. Spacings the element already sets are kept unless `--overwrite`. One history entry. Also: `validate lint` no longer reports the engine's half-stitch lock as a `stitch_short` run (`lint._half_stitch_lock`, reading `lib/stitch_plan/lock_stitch.py half_stitch` and `get_direction_and_length`).
- Sources: Hatch help "Satin outlines" (very narrow columns need less density); Wilcom EmbroideryStudio help "Apply satin stitch with auto spacing" (narrow ~110–115 %, wide ~85–90 %, 4 mm at 0.4 mm) and "Satin auto-spacing" (thread offsets). Neither publishes its width table, so the bands are starting points.
- How it was verified: tests/test_auto_spacing.py: the rule; dry run; standard columns stay unset; undo; explicit spacings kept; split satins; engine differential measuring the rail penetration pitch, first on hand-set 0.4/0.6 mm (known answers), then 0.4 → 0.45 (narrow) and 0.4 → 0.36 (wide). On the reference designs (docs/evidence/P4-1/, whole designs): small_lettering 31 narrow columns, 1527 → 1432 stitches, same trims and longest thread; wide_shape 2627 → 2706; the rest unchanged. Lint before/after: the same findings once the lock fix was in.
- Lessons / gotchas for future agents: a half-stitch lock's step is half the last stitch, clamped to 0.5–1.5 mm, so a 0.5–0.6 mm last stitch makes four steps under 0.3 mm. Any change that shortens the last stitch of an element can make a "short run" appear. DST `longest_stitch_mm` moves when a long stitch is cut into pieces at other places; compare the engine plan for stitch length.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: yes. The bands are starting points; the narrow lettering of small_lettering is the case to sew.

### P3-7 — software check of the cap reference design (sew-out still open)
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #15
- Status: software part done; the gate itself (Ruky's sew-out) is open
- What happened: Ruky asked "Test it for me". Ran the cap skill's workflow on cap_logo and then everything that judges output: lint clean, DST and PES decode (3 trims, 2 colour changes, longest stitch 3.62 mm, 50.4 × 50.4 mm against 53.3 mm), density peak 32/mm² with no hotspots or low cells, engine troubleshoot 3 warnings (closed rail, two letters without rungs). `artifact gate --engine` failed: `satin_multi_pass` on `logo_border`, the ring sewn in two top passes (two seams). `end_at_nearest_point=False` fixes it (one pass, 5539 → 5489 stitches) but the bootstrap schema refused that param, so it could not be set on a fresh machine. Added `start/end_at_nearest_point` to the bootstrap (table regenerated) and a gate step to the cap skill. Test: tests/test_ring_passes.py.
- Lessons / gotchas for future agents: lint does not run the engine pass check; the P3-6 workflow run reported "lint clean" while the gate would have failed. Run `artifact gate --engine` before calling a design ready. A fix the gate suggests has to be settable on the bootstrap schema.
- Needs Ruky to test on a machine?: yes, this is P3-7.

### P4-2 — auto split for wide satins
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #15
- Status: done
- What changed: `params auto-split [--ids] [--max-mm 7] [--method staggered|random|simple] [--staggers] [--jitter] [--overwrite] [--dry-run]`. Ink/Stitch already splits satins, so the command only picks the columns (widest interior width over the limit) and writes the engine's settings: `max_stitch_length_mm`, `split_method`, `split_staggers`, `random_split_phase`, `random_split_jitter_percent` (readers in `lib/elements/satin_column.py`), plus `zigzag_underlay_max_stitch_length_mm` when zigzag underlay is on (`SatinColumn.zigzag_underlay_max_stitch_length`). These params were added to the bootstrap schema and engine_params.json regenerated (split_method's options mined: default/simple/staggered). `auto-spacing` and `auto-split` share `_satins`, `_satin_widths`, `_write_params` in commands/params.py.
- Sources: Wilcom EmbroideryStudio "Split satin stitches" ("Use a length of 7.00 mm to preserve the satin effect"); Ink/Stitch satin column docs (staggering avoids a "valley effect").
- How it was verified: tests/test_auto_spacing.py TestAutoSplitCommand and TestEngineSplits (known-answer control, plan capped at 7 mm including underlay, simple vs staggered split positions). wide_shape before/after (docs/evidence/P4-2/): lint and gate errors cleared, longest thread 14.09 → 7.09 mm.
- Lessons / gotchas for future agents: random phase belongs to the "default" split method (`select_items`), not a method of its own. Adding a param to the bootstrap changes what text-to-satin writes on machines without a mined schema: `_lettering_satin_params` sets `max_stitch_length_mm` on wide columns, and an unknown name used to drop all of a column's params. The full suite then failed `test_routed_E_keeps_every_move_on_the_letter`, which had only passed because of that gap (the mined schema gives the same 7 counter-crossing stitches).
- Follow-up tasks added to ROADMAP: P1-38 (bootstrap lacks `trim_after`). The routed-E test was `xfail(strict=True)` for a while; after merging main with P1-26's E re-plan (PR #14) it passes and the marker is removed.
- Needs Ruky to test on a machine?: yes, a wide split satin (staggered vs random) is worth one sample.

### P4-3 — satin, split satin or fill for wide shapes
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #15
- Status: done
- What changed: `embroidery/wide_shapes.py advise / satin_advice`; `element describe` adds `width_advice` (choice, reason, next command, widths) to every satin column. The thresholds are the tool's existing ones: the gate's 0.5 mm `width_min` and 12 mm `width_max`, the 1 mm narrow warning, and the 7 mm split length (now `spacing.AUTO_SPLIT_MAX_MM`, shared by auto-split). A column whose widest point is at least twice its narrowest goes to fill (the skill's "width varies a lot → fill"; the factor 2 is a reading, not a measurement). The skill gets the table.
- How it was verified: tests/test_wide_shapes.py (each branch; describe on one and all elements). Reference designs: wide_shape's two 14 mm satins → split_satin (the already-split one only needs auto-spacing); small_lettering's 31 columns and cap_logo's 8 → satin.
- Lessons / gotchas for future agents: there is no engine satin-to-fill tool (`lib/extensions` has fill_to_satin only), so the fill advice says to redraw.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no (advice only)

### P4-4 — rung suggestions with a preview (part 1)
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #15
- Status: in progress
- What changed: `tools suggest-rungs` already placed rungs perpendicular to the medial axis. It now takes `--spacing-mm` and `--preview PNG` (`trace/rungs.py render_rungs_preview`), works in mm in any document unit, measures the bend from the last rung, trims branch ends that run into corners (`TAPER_TRIM`), and drops rungs more than 25° off square to the outline or crossing an earlier rung.
- How it was verified: tests/test_suggest_rungs.py (new: px vs mm document give the same density, the preview draws the whole fill and its rungs; the old "curve more than twice the bar" check is replaced, since that count came from pixel jitter). The previews of wide_fill are in docs/evidence/P4-4/.
- Lessons / gotchas for future agents: summing |Δangle| over skeleton pixels measures jitter, not bend.
- Follow-up tasks added to ROADMAP: none (the open part stays on P4-4)
- Needs Ruky to test on a machine?: not yet

### Fix — Windows CI: schema files read as UTF-8
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #16
- Status: done
- What changed: main's Windows job failed after PR #15. P4-2 put the engine's first non-ASCII unit ("± %", `random_split_jitter_percent`) into engine_params.json, and `read_text()` without an encoding decodes it as cp1252 on Windows, both when reading the shipped table and when parsing the engine source. Every read and write of schema files in `schema/` (bootstrap, cache, extract, probe) now passes `encoding="utf-8"`. This is a user-facing fix too: Windows users got a garbled unit.
- How it was verified: under `LC_ALL=C PYTHONUTF8=0`, tests/test_engine_param_table.py fails 3 tests before the fix and passes all 17 after it.
- Lessons / gotchas for future agents: pass an encoding to every `read_text`/`write_text` of files that can hold non-ASCII text; Linux CI does not catch a missing one.

### P4-4 — rung suggestions (part 2, done)
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #17
- Status: done
- What changed: `trace/rungs.py suggest_rungs` skips one local half-width past the end-cap trim (the axis still bends toward the corners there) and drops a rung whose outline hits land within min_spacing of another rung's (`_edge_hits`).
- How it was verified: tests/test_suggest_rungs.py::TestFatShapes on wide_shape's `wide_fill`: rungs square, crossing the outline twice, apart (the old code left two meeting on one edge); and the engine's fill-to-satin driven by them: total turning of the satin's stitch direction 37 deg against the band's ~40 deg bend; the old rungs gave 104 deg (fanned stitches) and fail the test. Whole-design before/after in docs/evidence/P4-4/.
- Lessons / gotchas for future agents: the engine converts with rungs that meet on an edge without complaint; only the plan shows the fan. A "converted fine" check proves nothing about rung quality.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P1-19 — empty stitch-plan render now raises the engine's message
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #17
- Status: open (cause still unknown)
- What changed: the full suite caught the flaky failure once: lxml "Document is empty" in `artifact/design_model.py _render_plan`, i.e. the engine's `stitch_plan_preview` exited 0 and wrote nothing. `_render_plan` now raises `EngineOutputError("stitch_plan_preview", "wrote no SVG", stderr)` so the next occurrence carries the engine's own stderr instead of an XML parse error.
- How it was verified: tests/test_empty_plan.py (monkeypatched empty output; real engine on a nothing-to-stitch document gives stderr "no objects"). 112 parallel stress renders did not reproduce the original failure.
- Lessons / gotchas for future agents: the engine exits 0 with empty stdout; judge it by output (`engine_output.py`), never by exit code.
- Follow-up tasks added to ROADMAP: none (P1-19 stays open)
- Needs Ruky to test on a machine?: no

### P4-5 — short stitches on tight curves
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #17
- Status: done
- What changed: new `params auto-short-stitch` (commands/params.py, rules in embroidery/short_stitch.py). It plans each satin alone with the engine (underlay off), measures the spacing of stitch ends along each rail, and where any are under 0.2 mm writes the engine's second inset level, `short_stitch_inset` "15 30" (then "25 50"). The bootstrap schema gained `short_stitch_inset` and `short_stitch_distance_mm` (engine_params.json regenerated) (shapes-to-satin's twill/knit/fleece presets write the same two params).
- How it was verified: tests/test_short_stitch.py (known-answer gaps, engine control column, tight ring 16 → 0 while a 5 mm ring is left, full-plan differential). Whole-design before/after on cap_logo (26 → 0) and small_lettering (31 → 0) in docs/evidence/P4-5/.
- Lessons / gotchas for future agents: the half-stitch lock's out-and-back looks like two crowded zigzag ends (gap exactly 0); exclude retraces before counting.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: optional (a small-numeral sew-out would show it)

### P4-6 (part 1) — slanted column ends follow the slant; P1-38 — trim_after in the bootstrap
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #18
- Status: done (P4-6 finished in part 2 below); P1-38 done
- What changed: Ruky chose "follow the slant" for slanted column ends. `ease_end` takes `hold_mm` (keep the cut's angle that far before easing), and `ease_letter_ends` takes `end_style` (path/ease/engine) and `tucked`. `text-to-satin` and `shapes-to-satin` gain `--end-style`, default path. The bootstrap schema adds the engine's element params `trim_after`/`stop_after` (lib/elements/element.py) to every stitch type, so routed lettering keeps its trims and params without a mined schema.
- How it was verified: tests/test_end_style.py (slanted-bar known answer; DejaVu Bold V's free ends 8.7/11.1° → 0°; engine plans differ by style; routed E has no param_errors, which fails without the bootstrap fix). Measurement table and whole-text pictures in docs/evidence/P4-6/.
- Lessons / gotchas for future agents: at a narrow point, holding a level cut fans the stitches; the fans check rejects it, and the end falls back to the tip ease.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: a cap sew-out of slanted letters would confirm the look

### P4-6 (part 2, done) — `tools guide-fill`
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #18 (default strategy change: PR #20)
- Status: done
- What changed: new `tools guide-fill` (commands/tools.py) with `trace/rungs.py flow_guide`. The fill's centre line becomes a guide line marked by the engine's `selection_to_guide_line`, the fill becomes guided_fill (`guided_fill_strategy` written as the engine's dropdown index; default copy, the engine's: parallel_offset laid a density hotspot in wide_shape's acute corner, found at P4-7), and a fill sharing its group is wrapped in its own (lib/marker.py reads guides from the parent group).
- How it was verified: tests/test_guide_fill.py (centre line of a straight and an arc band; wrap/mark/method; skip and overwrite; undo; engine control and arc band: p90 row angle off the band 67° → under 30°). Whole-design picture and table in docs/evidence/P4-6/.
- Lessons / gotchas for future agents: the skeleton is pure Python and costs ~cells²; suggest_rungs' 2000-cell cap took 47 s on one band, and flow_guide caps at 500. A guide that stops short of the shape's ends is run on straight by the engine.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P4-7 — Phase 4 gate on the reference designs
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #20
- Status: done
- What changed: docs/evidence/P4-7/run_phase4.py runs auto-split, auto-spacing, auto-short-stitch and guide-fill on the five reference designs and compares each before/after (lint, gate, density, DST decode, whole-design picture). guide-fill now defaults to the engine's `copy` strategy.
- How it was verified: summary.json and README table. wide_shape: lint fails → ok, gate width_max → none, longest thread 14.09 → 7.11 mm. cap_logo, round_patch, tight_curves: no new findings. small_lettering: the same 3 P1-26a crossings as before, and no thread across the B's counters after guide-fill (0 segments, with a known-crossing control).
- Lessons / gotchas for future agents: run `preview density` after any fill-direction change. The plan looked fine, but parallel_offset rows piled into an acute corner.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: optional (wide_shape before/after sew-out)

### Fix — main CI after PR #18
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #19
- Status: done
- What changed: the P1-38 lettering test routed an E, and routing calls the engine, which CI doesn't have. It now sets "EE" with `--no-route`; letters are still trimmed apart, so it checks the same thing without the binary.
- Lessons / gotchas for future agents: a test that runs text-to-satin with routing needs the binary. Check new tests with the binary blocked, not just with `INKSTITCH_BINARY` pointing nowhere (discover() still returns that path).

### P5-1 — `document import-image`
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #21
- Status: done
- What changed: new `document import-image` (commands/document.py) and trace/image_import.py: flatten alpha, weighted k-means in Lab (≤ `--colors`, close centers merged), fold edge-blend clusters and slivers, drop the background (transparent, else dominant border color), largest color first with `--overlap-mm` underlap (default 0.3, the shapes-to-satin tuck), trace each color's mask with vtracer at 2–4× after a 1 px smooth, one `<g id="color_N">` per color. Payload carries per-layer area and a pixel `fidelity`; `--preview` writes source | reduced | traced. numpy added to the `trace` extra.
- How it was verified: tests/test_image_import.py (22: analytic ring/box/star IoU, JPEG, transparency, background modes, overlap only under the later color, in-between color and thin outline kept, blend and sliver folding, rasterizer on a known square, shifted-trace control, CLI, engine color blocks and `--background none` differential). docs/evidence/P5-1: three inputs at 99.8–99.9 % agreement; the rasterizer agrees with an Inkscape render on 99.9 % of pixels.
- Lessons / gotchas for future agents: our first rasterizer (PIL polygon) bloated shapes by its outline; check any measuring stick on a known square first. The plan preview recolors near-white thread (`visible_on_white`), so don't identify a white block by its preview color.
- Follow-up tasks added to ROADMAP: none (node count and specks are P5-3)
- Needs Ruky to test on a machine?: no

### P5-2 — snap colors to a thread palette
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #21
- Status: done
- What changed: embroidery/thread_match.py mirrors lib/threads/palette.py nearest_color (colormath2 Lab, CIE94 K_L=2, thread first) and the element choice of lib/extensions/apply_palette.py. New `document apply-palette --palette NAME [--ids] [--dry-run]` (one undo step, writes `thread-palette` metadata), `document list-palettes`, and `document import-image --palette`. Fixed `palettes_dir()` and `_bundled_symbol` for the Linux bundle layout (files beside `bin/`, lib/utils/paths.py get_bundled_dir); the palette index now loads only `InkStitch*.gpl`, as the engine does. colormath2 added to the dev extra for the comparison test.
- How it was verified: tests/test_thread_match.py (15: known Lab values, CIE94 asymmetry, colormath2 comparison on three palettes, which elements change, skips, ids/dry-run, collisions, command + undo, import-image --palette, engine plan colors before/after) and tests/test_palettes.py (Linux and macOS bundle layouts). docs/evidence/P5-2: 750/750 same thread as colormath2 over all 75 palettes.
- Lessons / gotchas for future agents: the plan preview nudges colors (visible_on_white), so compare plan block colors with a small tolerance. An installed-bundle path probe needs a test per OS layout; the Linux one had been silently returning nothing.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P5-3 — specks and node count
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #21
- Status: done
- What changed: trace/image_import.py `merge_specks` (8-connected regions of any color, background and transparency included, under the engine's Small Fill area of 20 px² = 1.4 mm² or thinner everywhere than 0.5 mm, take their border's majority color; bbox-local so speckled images stay fast) and `simplify_d` (outline refit with svg/curvefit within FIT_TOL_MM). `import-image` gained `--min-area-mm2`, `--min-width-mm`, `--simplify-mm`; the payload reports `specks` and `nodes`. The image-share color fold from P5-1 is off by default (it recolored a real 2 × 2 mm square). scipy added to the `trace` extra.
- How it was verified: tests/test_image_import.py (+6: known grid, known-answer specks image feature by feature, off switch, same pixels at 5× the size are not specks, node count and outline shift ≤ tolerance, engine differential: Small Fill warnings 9 with the merge off, 0 with it on). docs/evidence/P5-3.
- Lessons / gotchas for future agents: judge "too small" in mm against the engine's own warning, not as a share of the image. A 0.1 mm refit tolerance bowed straight lettering edges; 0.05 mm did not.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P5-4 — gate: PNG cap logo to DST with lint passing
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #21
- Status: done
- What changed: trace/image_import.py traces with `trace_layers` (per connected region: Gaussian blur by `smooth_px`, 0.5 iso-line by marching squares in `iso_contours`, rings nested even/odd into shell + holes by `nest_rings`, holes wound opposite to shells in `_rings_d`) instead of vtracer at 2–4×; outline refit floor `QUANT_PX` = 0.75 source px. lint.py `_hammering`: a short-stitch run that reaches 4 steps only by counting a half-stitch lock is not a `stitch_short` run. New docs/evidence/P5-4/run_gate.py.
- How it was verified: run_gate.py: 800 px transparent PNG → import-image 100 mm with Madeira Polyneon (3 threads, agreement 99.84 %) → structured cap context, cap preset on all 11 elements, `sequence --cap`, `optimize-trims` → `validate lint` ok with 0 warnings, `artifact gate --engine` ok (5603 stitches, 8 trims, 0 untrimmed moves) → DST, engine check clean, decode 5603 stitches / 2 colour changes / 90.6 × 41.4 mm. Control: the same logo as vectors with the same presets lints clean too. Whole-design sim and import preview checked by eye. Tests: tracer known answers (hole kept and wound opposite, island in a hole, 45° slope traces straight), lint lock exemption. P5-1 and P5-3 evidence regenerated with the new tracer. Full suite 1554 passed, 11 skipped, 2 xfailed.
- Lessons / gotchas for future agents: the first import warned `stitch_short` ×3 where the vector control had none: vtracer left one-pixel stair notches on 45° edges and the 45° cap underlay broke into 0.18 mm stitches along them. Compare an import against the same design drawn as vectors; a lint warning that only the import has is a trace defect. Renders with the nonzero rule fill holes whose winding matches the shell; our fidelity rasterizer is even-odd, so only looking at a render caught it.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no (the physical cap sew-out is still P3-7)

### P5-4 review round — satin lettering, fill angles
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #21
- Status: done, one open point (below)
- What changed: Ruky reviewed the sewn cap logo (tatami lettering, one fill angle everywhere, rule off balance, open-looking fills, gaps at joins). `tools shapes-to-satin` gained `--wide-as-fill` (default on; `_wide_fill_reason`): a shape with a column over 7 mm whose width at least doubles stays a fill, the embroidery/wide_shapes.py advise rule. run_gate.py now satins the lettering and rule with `--fabric cap`, gives each fill colour its own angle (15 / -60 / 60), re-balances the stand-in art, imports at 85 mm (fits the 53.3 mm cap height) and saves the engine's realistic render.
- How it was verified: run_gate.py: lint ok 0 warnings, gate ok (6099 stitches, 13 trims), DST 80 × 49.2 mm; realistic render looked at whole (docs/evidence/P5-4/source_vs_thread.png). tests/test_wide_as_fill.py (7: rule known answers; disc 18 mm stays fill, 2 mm bar satins; control: `--no-wide-as-fill` satins the disc). Full suite 1561 passed, 11 skipped, 2 xfailed. Density: fill rows are the engine default 0.25 mm (the sim only draws 1 px lines). Overlap 0.3 mm and pull comp were already in place.
- Lessons / gotchas for future agents: the engine's realistic preview is an image placed beside the page (stitch_plan_preview.py translate), so rasterizing the page shows the plain design; take the embedded PNG (run_gate.py save_plan_png). Import width covers the whole PNG canvas, margins included.
- Follow-up tasks added to ROADMAP: none. Open: the second M of SUMMIT fails the planner's outline check (4.2 % outside at 83–87 mm, no option helps) and falls back to fill; the first M passes. Same junction weakness as P1-26.
- Needs Ruky to test on a machine?: no


### P5-4 second review round — sew order, letter spacing
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #21
- Status: done, M junctions open
- What changed: `document import-image --sew-first '#rrggbb,...'` (trace/image_import.py layer_masks `first`): listed colours sew first, the rest largest first; the overlap grows under whatever sews later. The gate sews the sun first so the mountain's slope is the visible edge, and the stand-in art's letter spacing is 22 px (was 12).
- How it was verified: tests/test_image_import.py test_sew_first_puts_the_box_under_the_ring (box becomes color_1 and grows under the ring; control: default order puts the ring first). Gate: lint ok 0 warnings, gate ok, 6105 stitches; realistic render looked at whole (source_vs_thread.png). test_image_import + test_wide_as_fill: 39 passed.
- Lessons / gotchas for future agents: a raster can't say which shape is in front; largest-first put the sun over the mountain and its row ends beaded over the slope. Joint overlap and mitre options don't change a failing M plan: the outline check runs before the join tidy.
- Follow-up tasks added to ROADMAP: none. Open: M junctions (one M fails the outline check at 3.2 % outside and sews as fill; the other is satin but bulky at the top-left join). Planner junction work, P1-26 area.
- Needs Ruky to test on a machine?: a test stitch-out of out/summit.dst on a cap when convenient (with P3-7).
- Auto-digitizer notes (Ruky asked): every change this design needed is written as a rule in skills/embroidery-digitization/SKILL.md §16 "Raster logo → cap file".

### P5-4 M junctions — traced corners sharpened
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR #22
- Status: done
- What changed: trace/image_import.py `sharpen_corners`, run on every traced ring when smooth_px > 0: where the direction turns > 40° across ±3 px, the rounded run is replaced by the intersection of lines fitted to 4 px of outline either side (moves at most 2.5 px; scaled by the blur radius). Circles and dots are untouched.
- How it was verified: the cause was found by comparing the same DejaVu Sans Bold "MM" traced vs text-to-path through shapes-to-satin --fabric cap: vector Ms clean (overlap 0.98 mm²), traced Ms fanned (2.0-2.6 mm²), with the refit turning each corner into a curve several px long. tests/test_image_import.py TestCorners (6): blurred rectangle's corners back within 0.2 px (control: 0.73 px off), circles r 3-20 px unchanged, traced MM fixture plans as satin with less overlap and less outside than with sharpening off. Gate: every letter satin, lint ok 0 warnings, gate ok, 5846 stitches; render looked at whole. P5-1/P5-3 evidence regenerated (agreement 99.81/99.79/99.78 %, nodes badge 8566 → 198). Full suite: 1567 passed, 1 failed: the 43° slope test, whose spread now caught a 0.47 px tilt (the sharpened acute corners carry the blur's bias), not wobble. It now measures wobble about the edge's best-fit line and separately bounds the offset (< 0.6 px from the true line); the staircase control still trips it. test_image_import: 38 passed.
- Lessons / gotchas for future agents: when a planner misbehaves on traced art, run the same shape as clean vectors first. Joint options changed nothing here because the bad cut came from the outline. A synthetic polygon M did not reproduce it; the real rendered font did, so the test uses it.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: a cap test stitch-out of out/summit.dst when convenient

### P6-1 — batch lettering fitted per name
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR pending
- Status: done
- What changed: new `font batch` (commands/font.py) and embroidery/batch.py. Ink/Stitch's Batch Lettering extension does the lettering (args and output naming read from lib/extensions/batch_lettering.py); it applies one scale to every name and clamps it to the font's range, so we measure every name at one scale (decoded DST extents), render each at the largest whole-percent scale that fits the box (names sharing a scale share a call), re-decode, and step down 1 % while over (pull compensation is physical mm, so size is only nearly proportional). Names that only fit below min_scale are sewn at the minimum and flagged.
- How it was verified: tests/test_batch_lettering.py (9): name files (txt, csv column, BOM, blanks), fit logic on a fake engine with a fixed 0.4 mm term (height-bound vs width-bound, a step down, below-minimum report, shared calls), and an engine differential: the engine's single 100 % scale sews ALEXANDER over a 100 mm box (control), fitted it and BO both fit and the files on disk measure what the payload says. docs/evidence/P6-1: five names in a 100 × 20 mm box, all fit (BO 79 % height-bound, ALEXANDER 53 %), sheet.png drawn to one mm scale and looked at.
- Lessons / gotchas for future agents: the engine stitches everything in the SVG it is given, so batch runs on a blank document; empty texts are skipped but still take an index in the output names, so drop blanks before the call.
- Follow-up tasks added to ROADMAP: none (P6-2 adds better-fitting font suggestions for the names that don't fit)
- Needs Ruky to test on a machine?: no

### P6-2 — font range warnings and better-fitting font suggestions
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR pending
- Status: done
- What changed: new embroidery/font_fit.py estimates a line's width from font.json the way lib/lettering/font.py lays it out (forced letter case, horiz_adv_x / default / the glyph's SVG right edge, kerning "a b" then legacy "ab", word spacing default 20 px), and the scale each shipped font needs for a box. `font batch` now marks characters the font lacks (`missing_glyphs`, `fits: false`; the engine silently sews default_glyph) and, with `--suggest N` (default 3), lists fonts for every name that doesn't fit; the top one is rendered with Batch Lettering and its decoded size stored as `verified`. New `font suggest --text --max-width-mm --max-height-mm --like` gives the estimate only. Technique fonts (applique, cross stitch, multicolor, tartan, ripple, monogram) are only suggested when the original is one.
- How it was verified: tests/test_font_fit.py (11): advances, space default, kerning keys, letter case, missing glyphs, SVG right edges in an mm-viewBox font (connector paths skipped, transformed glyph left out), limited_by, suggestion exclusions/ranking, the width margin, and an engine check on Barstitch Bold (advance table) and Bluenesia Satin (no advances). Engine differential in tests/test_batch_lettering.py: ALEXANDER over a 50 mm box at Barstitch Bold's minimum (control), the suggested font measured inside it; "BO~" flagged for "~". docs/evidence/P6-2: estimate vs engine on 21 fonts × 5 names (median +1.7 %, 92/105 within -3..+8 %, worst -6.2 %), and a 50 × 20 mm batch where four of five names can't fit Barstitch Bold and every suggestion measured 49.8 mm wide.
- Lessons / gotchas for future agents: font SVGs can have an mm viewBox (Bluenesia: 2 in, viewBox 50.8), so glyph edges must go through width/viewBox before they compare with font.json px advances (estimates were 73 % short without it). The estimate leaves out each word's first-glyph side bearing and the last glyph's trailing space, so it is a ranking tool; always measure the rendered file before promising a fit. Height uses font.json "size", which reads ~15 % under the sewn height on Barstitch Bold.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P6-3 — brand profiles
- Date / agent: 2026-12-10 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/eshu-ruky-cli-setup-9c4pes` / PR pending
- Status: done
- What changed: new embroidery/brand.py and commands/brand.py (`brand create/list/show/apply`); `font batch --brand`. A profile holds threads (name, hex, number), fonts (primary/secondary), a default box and project context keys. The threads are written as an Ink/Stitch GIMP palette into Inkscape's palettes folder, which lib/threads/catalog.py searches before the bundled palettes; embroidery/palettes.py now reads that folder too (user_palettes_dir mirrors lib/utils/inkscape.py guess_inkscape_config_path: INKSCAPE_PROFILE_DIR, PYTHONPATH under home, the frozen binary's path before "extensions", else ~/.config/inkscape).
- How it was verified: tests/test_brand.py (9): thread specs and validation (one-word numbers, duplicate colors), palette file read back by the engine-rule parser, palettes folder resolution, create/list/show, catalog threads, apply recolors + sets context + two undo steps restore it; engine differential: the same design's zip threadlist names Madeira threads under Madeira Polyneon (control) and "Summit Navy 1743" / "Summit Orange" after `brand apply`, so the engine found the palette where we wrote it.
- Lessons / gotchas for future agents: the engine drops palette rows whose last word is missing (row split at the last space) and keys threads by color, so two brand threads of one color collapse; tests must set INKSCAPE_PROFILE_DIR and XDG_CONFIG_HOME to tmp so they never write into the real ~/.config.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no

### P6-5 — colorways
- Date / agent: 2026-12-11 / Claude Code (cloud session, roadmap thread)
- Branch / PR: `claude/project-thread-oei3ax` (from c4f70b4) / PR pending
- Status: done
- What changed: new `colorway` command group (commands/colorway.py: add, list, remove, slots, apply, export) and embroidery/colorways.py. Colorways are stored in brand profiles (embroidery/brand.py: validate_colorways, resolve_thread_ref, set/drop/get_colorway, install_colorway_palette) as one thread per slot; a slot is a distinct stitched colour in the engine's sewing order (lib/elements/utils/nodes.py node_to_elements: fill before stroke, reversed by stroke_first; lib/elements/clone.py: a clone sews its source's colour). `colorway export` recolors a copy per colorway, installs the colorway's own palette and names it in thread-palette metadata, runs the engine's zip extension once per colorway, and writes `<design>_<colorway>.<fmt>` plus an optional threadlist. `brand show` lists colorways.
- How it was verified: tests/test_colorways.py (14): slot order (clone first, stroke_first, gradients and hidden skipped), recolor of every target, fit errors, thread references, validation (same thread twice allowed, two threads of one colour refused), palette read back by the engine-rule parser, add/list/remove, apply + undo. Engine differential: two colorways of one design give identical DST bytes and PES stitch records, different PES colours, and threadlists naming each colorway's threads in the engine's block order. Mutation controls: dropping the stroke_first reversal or the clone handling fails that test. Evidence docs/evidence/P6-5: SUMMIT in three colorways, 5846 stitches each, rendered whole and looked at.
- Lessons / gotchas for future agents: never key lxml elements by id(): lxml makes a fresh proxy for an element no Python object holds, so ids get reused and the first slot listing silently lost two colours (the threadlist showed an un-recolored block). The engine writes PES v1, which holds only Brother PEC colours, not thread names; the P6-3 SKILL line saying PES carries brand names was corrected. The threadlist's "Thread Order" header is followed by a rule and a blank line.
- Follow-up tasks added to ROADMAP: none
- Needs Ruky to test on a machine?: no
