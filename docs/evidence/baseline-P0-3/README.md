> **Superseded** on 2026-12-10 by `../baseline/` (re-recorded at P1-29). This is the original P0-3 "before". Evidence folders from P0-3 through P1-7 compare against it.

# Baseline (ROADMAP P0-3)

The "before" for every later task: the five reference designs
(`tests/fixtures/reference/`) rendered by the code as it stood at P0-2, with
Ink/Stitch 3.3.0. Versions and the hash of each fixture are in
`manifest.json`; the numbers are in `summary.md`.

Per design (`<name>/`):

| File | What it is |
|---|---|
| `<name>.dst` | Machine file, as a customer would get it |
| `<name>.csv` | The engine's stitch plan, one record per line — diff this to see what changed |
| `<name>.plan.svg` | Engine stitch-plan preview with real thread colors (open in a browser or Inkscape) |
| `<name>.sim.png` | Needle path drawn from the CSV (all threads in one color; gray dashes = jumps) |
| `stats.json` | Stitches, jumps, trims, color changes, longest stitch, size — from the CSV (`plan`) and the DST (`dst`) |

## Comparing a change against it

```bash
python tools/reference_designs.py render --out docs/evidence/<TASK-ID>/after
diff docs/evidence/baseline/summary.md docs/evidence/<TASK-ID>/after/summary.md
diff docs/evidence/baseline/cap_logo/cap_logo.csv docs/evidence/<TASK-ID>/after/cap_logo/cap_logo.csv
```

Renders are deterministic (byte-identical across runs, apart from
`manifest.json`'s commit), so **any** difference is caused by the change. If
nothing should have changed and something did, that is the finding. A
proper comparison tool is P2-5.

Then look at the whole `sim.png` / `plan.svg` of each design that moved
(CLAUDE.md rule 4) — a count is not a check.

## Known things in this baseline (not regressions when they persist)

- `small_lettering`: twisted lower bowl of "B" and a stray zigzag on "r" at
  6 mm (ROADMAP P1-10).
- `wide_shape`: `wide_satin` sews 14 mm stitches on purpose (the "don't do
  this" case). DST stats show 298 jumps for it because DST stores each stitch
  over ~12.1 mm as jump + stitch; the plan has 3.
- `small_lettering`: the plan moves from "NY" to "EST" with an untrimmed jump;
  the DST writer adds a trim there itself (plan 16 trims, DST 17). Whether
  PES/JEF do the same is P1-5's question.
- DST files carry no thread colors; `stitch-sim` paints one color (P2-7).

## When to re-record

Only when the environment changes on purpose (a new Ink/Stitch version) or a
fixture is changed/added. Re-record in its own commit, say why in
`docs/AGENT_LOG.md`, and keep the old numbers in the log entry so the jump is
explained. `tests/test_reference_designs.py::test_baseline_was_taken_from_the_current_fixtures`
fails when a fixture no longer matches this baseline.
