# Audit (ROADMAP P0-4)

2026-12-09, against `main` at e24d641, Ink/Stitch 3.3.0 on Linux. No code was
changed for this audit.

**How it was done.** Read the pipeline core (`cli.py`, `binary.py`,
`project.py`, `commands/export.py`, `preview.py`, `params.py`, `validate`),
then *drove the CLI* with bad and edge-case inputs and checked what came out
(decoded files, not exit codes), ran `flake8` for real errors, and folded in
what P0-1–P0-3 found. Every finding below says how to reproduce it. The large
planner/trace/artifact modules (`planner/`, `trace/`, `artifact/`, about half
the code) were only skimmed — see "Not covered".

Ranking: **High** = can produce a wrong or bad machine file with no signal;
**Medium** = wrong guidance, misleading numbers, or friction that causes
mistakes; **Low** = clutter and maintainability.

---

## 1. How the pipeline works

```
artwork.svg ──document open──▶ project.json (svg_path, session: hoop, context, palette…, history)
     │                               │
     │  params set / tools …         │  every mutation: lxml edit of the SVG + history patch (undo/redo)
     ▼                               ▼
SVG with inkstitch:* attributes ──▶ Ink/Stitch binary  (binary.py run_extension:
                                    `inkstitch --extension=<name> --k=v --id=… file.svg`)
                                       ├─ output            → export file  (DST/PES/JEF/CSV… on stdout)
                                       ├─ zip               → export zip
                                       ├─ stitch_plan_preview → preview generate / stats
                                       ├─ troubleshoot      → validate run
                                       └─ auto_satin, convert_to_satin, … → tools *
```

- **The CLI never makes stitches.** It writes `inkstitch:*` attributes
  (validated against a schema mined from the Ink/Stitch source by
  `schema/extract.py`) and lets the engine stitch. Stitch quality = engine +
  the attributes we choose.
- **Own planners** sit beside the engine for things it doesn't do:
  `tools text-to-satin` / `shapes-to-satin` (`planner/`, `trace/`) build satin
  columns from outlines; `tools digitize-lineart` traces rasters (vtracer).
- **Artifact editor** (`artifact/`): a localhost web editor plus a stitchability
  gate for the human-correction loop.
- **Warm worker** (`warm_worker.py`): optional long-running Ink/Stitch for fast
  previews, local socket or remote TCP with a token.
- Process boundary: success of every engine call is decided in
  `binary.run_extension` by **exit code only**; callers take stdout as the result.

---

## 2. Findings, ranked

### High

| # | Finding | Reproduce / evidence | Suggested home |
|---|---|---|---|
| H1 | **Unknown `--id` is silently ignored: the whole design is exported.** `export file --id nope` exits 0 and writes the full design (9296 bytes = the full `wide_shape.dst`; a real id gives 4940). Ids are passed straight to the engine (`run_extension(..., ids=…)`), which ignores ones it can't find. Same pass-through in `preview generate` and `preview stats` (same code path; not separately run). An agent exporting "just the logo" ships everything. | `export file --project P --format dst --out X --id nope` | P1-6 (top 3) |
| H2 | **Export success is judged by exit code; an empty result is "success".** An SVG with nothing stitchable exports a **0-byte** DST, exit 0, `"bytes": 0`. `export file` writes whatever stdout held (`Path(out).write_bytes(stdout or b"")`). | empty SVG → `export file` | P1-2 (already planned) |
| H3 | **No range checks on param values; the engine clamps silently.** `params set --row-spacing-mm -1` is accepted; the engine reads `max(row_spacing_mm, 0.1 mm)` (`lib/elements/fill_stitch.py:379`), so the fill becomes the densest possible: 3606 stitches vs 1473 at default (2.5×) — a typo that can damage a cap front. SPEC §2.9 promises `validate static` "flags param values out of declared range"; it returns `ok: true` here, and so does `validate run`. | `params set … --row-spacing-mm -1` then `validate static` | P1-6 (top 3) |
| H4 | **Engine warnings never reach the export.** A satin with only one rail and a zero-area fill export with exit 0 (572 bytes: the "satin" became an 18-stitch straight line, the fill vanished). `validate run` does see them ("Too narrow satin", "Border crosses itself") but only as warnings with `ok: true`, and export doesn't run it unless `--require-gate`. | `tests` probe: one-rail satin + degenerate fill | P1-6 (top 3) |
| H5 | **Satin lettering is twisted at cap sizes.** `tools text-to-satin` at 6 mm (DejaVu Sans Bold) sews a criss-crossing lower bowl in "B" and a stray zigzag on "r". Cap lettering is the main use case. | `docs/evidence/baseline/small_lettering/` | P1-10 |
| H6 | **Shipped Ink/Stitch fonts are not found on Linux (and likely Windows).** `shipped_fonts_dir` only knows the macOS `Resources/fonts/src` layout; `font fonts` lists 0 of 140. (The `.xz` font files themselves load fine — 98 glyphs from `small_font` by path.) | `font fonts` on Linux | P1-9 |
| H7 | **Fresh installs break line-art tracing.** `vtracer>=0.6` is unbounded; vtracer 1.0.0 removed `convert_image_to_svg_py`. | `tests/test_lineart.py` on a fresh install | P1-8 |
| H8 | **Hoop size is stored but never checked.** An 88 × 44 mm design in a 40 × 40 mm hoop exports, and `validate run` / `validate static` both say `ok`. (`hoop` appears only in `project.py`, `document.py`, `design_model.py`.) | `document set-hoop --width-mm 40 --height-mm 40`, then export/validate | P2-3 (already planned) |

### Medium

| # | Finding | Evidence | Suggested home |
|---|---|---|---|
| M1 | **Digitization skill gives outdated/contradicting guidance** that agents follow: (a) "Inkstitch doesn't have a single fill pull comp param … use negative `expand_mm`" (`skills/embroidery-digitization/SKILL.md:192`) — fills have `pull_compensation_mm` and `_percent` in 3.3; (b) "Text < 5 mm tall: don't satin" (l.370) — 4 mm satin is normal cap practice and our own reference uses it; (c) density: "stitch count / area should be roughly 0.6–1.5 … > 2.0 is over-stitched" (l.481) vs "32/mm², no hotspots" reported as fine (l.284); (d) wide satins: "> 10 mm don't satin" never mentions engine split satin, and split satin needs `zigzag_underlay_max_stitch_length_mm` too (P0-2 measurement). | file lines cited | P1-3 (a), P1-4 (c), P4-3 (d); (b) → P3-5 |
| M2 | **DST-based numbers mislead on long stitches.** DST stores any stitch > ~12.1 mm as jump + stitch: `wide_shape` = 3 jumps in the engine plan, "298" in the DST. `preview stitch-sim` on a DST draws those as dashed jumps and paints every thread in the first color. | `docs/evidence/baseline/summary.md` | P2-7, P2-1 |
| M3 | **Trims differ by export format.** `small_lettering`: the plan jumps "NY" → "EST" untrimmed; the DST writer inserts a trim (16 → 17). Unknown for PES/JEF. | baseline CSV vs DST | P1-5 |
| M4 | **Error output is inconsistent for agents.** Click's own errors (missing file for `--font` / `--dst`, missing required option) ignore `--json` — plain usage text — and exit **2**, which SPEC reserves for project/SVG errors. An agent can't tell "bad flag" from "corrupt project" by exit code. | `tools text-to-satin --font /nope.ttf …` | new task |
| M5 | **Absolute paths required for every path.** By design (SPEC §2.1), but every human and most first agent attempts trip on it (`project must be absolute: t.json`). Resolving relative paths against the working directory would be backward compatible. | any command with a relative path | new task (ask Ruky: SPEC change) |
| M6 | **No CI runs on this fork.** `.github/workflows/ci.yml` exists but the Actions API lists no runs, so nothing checks PRs before merge. | `gh api repos/Eshu-Ruky/cli-anything-inkstitch/actions/runs` → empty | Needs Ruky (enable Actions) |
| M7 | **Linux binary needs `libwayland-server0`** or every engine call fails (`ImportError` from bundled wx). The CLI reports it as a `BinaryError`, but README's install note doesn't mention it. | P0-1 log | docs task (small) |

### Low (code quality / clutter)

| # | Finding | Evidence |
|---|---|---|
| L1 | Very large modules make changes risky and reviews slow: `commands/tools.py` 2307 lines, `planner/columns.py` 2218, `commands/font.py` 1935, `trace/glyph_columns.py` 1826, `artifact/design_model.py` 1728. | `wc -l` |
| L2 | `flake8`: a dict key written twice (`design_model.py:318/328`, same value), a shadowed import (`document.py:241`), a redefined local (`glyph_columns.py:1764`), 5 unused variables, 46 unused imports. No behavior bug found among them. | `flake8 --select=F src/` |
| L3 | 17 broad `except Exception` blocks. Most are labeled advisory; `artifact/gate.py:511` turns an engine render failure into "no finding" for the fill-method check, so that check can pass without having run. | grep |
| L4 | Upstream-personal infrastructure that doesn't apply here: `scripts/deploy_live.sh` (systemd units in the upstream author's home), remote warm engine notes (MS-01, Tailscale), dated "Bob, 2026-11-…" comments. Harmless, but confusing for new agents. | files cited |
| L5 | `skills/cli-anything-inkstitch/SKILL.md` lists `text-to-satin` twice (two identical table rows). | l.148–149 |
| L6 | `.lock` files are left next to every project after use (filelock). Clutter only. | any rendered project dir |
| L7 | Engine unit warning (`document open` on a mm-unit SVG) is correct and sizes come out right (40 mm square → 40.0 mm), but the message is engine-internals text; a one-line plain summary first would help humans. | `document open` on a mm-unit SVG |

### Checked and fine

- Bad flag values (`--row-spacing-mm abc`), unknown params, unknown ids for
  `params set` / `element describe`, missing/corrupt project files, missing
  binary: all clean JSON errors with the documented exit codes, no tracebacks.
- `session undo` reverts `params set` exactly.
- Non-px documents: warned at `document open`; output size correct.
- Editor server binds `127.0.0.1` only; the remote warm engine requires a
  token compared with `hmac.compare_digest`.
- Rendering is deterministic (P0-3).

---

## 3. Recommended top 3 for P1-6

P1-2 (silent engine failures, H2), P1-8/9/10 (H5–H7) and P2-3 (H8) are already
roadmap tasks, so the top 3 *new* fixes are:

1. **H1 — reject unknown `--id`** in `export`, `preview generate/stats` (and
   anywhere ids reach the engine): look the ids up in the SVG first and fail
   with a `UserError`, as `params set` already does.
2. **H3 — range-check param values** at `params set` and in `validate static`
   (what SPEC already promises), using engine-side minimums where the engine
   clamps (cite the reader, e.g. `fill_stitch.py row_spacing`). Warn rather
   than refuse where a value is legal but unusual.
3. **H4 — surface engine warnings at export**: run the troubleshoot pass (or
   the existing gate) and put its warnings in the export payload, without
   blocking — an agent then sees "Too narrow satin" next to the file it
   just wrote.

## 4. Not covered

- `planner/`, `trace/`, `artifact/` internals (~13k lines) beyond what the
  probes exercised; the REPL; `font import*` flows; `export zip`;
  `commands` (visual commands) group; Windows/macOS behavior.
- Performance on large designs.
