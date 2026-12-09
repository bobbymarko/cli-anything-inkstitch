# Reference designs (WHITEPAPER §6, ROADMAP P0-2)

Fixed designs every task renders before and after its change, so results are
comparable across tasks. They are already digitized (all `inkstitch:*` params
set), px-unit documents (viewBox = width/height at 96 px/in).

| File | What it exercises |
|---|---|
| `cap_logo.svg` | ~50 × 50 mm cap-front logo: tatami disc, 3 mm satin ring border (contour underlay), "CAPS" 9 mm satin text on top |
| `small_lettering.svg` | "Brooklyn NY" at 6 mm and "EST 2026" at 4 mm cap height — the sizes small cap text breaks at |
| `round_patch.svg` | 75 mm patch: tatami background running 1 mm under a 4 mm satin border (contour + zigzag underlay) |
| `wide_shape.svg` | One 14 mm band three ways: `wide_satin` (plain satin, ~14 mm stitches), `wide_split` (engine split satin, 7 mm), `wide_fill` (tatami) |
| `tight_curves.svg` | 3.5 mm satin snake through 4 mm-radius turns (inner rail 2.25 mm); a six-petal fill with tight concave curves |

Sizes and widths are starting points chosen to make each design hit one known
problem, not recommendations. Reasoning sits next to each number in
`tools/reference_designs.py`.

## Render

```bash
python tools/reference_designs.py render                  # -> build/reference/<name>/
python tools/reference_designs.py render --out DIR cap_logo
```

Per design: `<name>.dst` (machine file), `<name>.csv` (the engine's stitch plan),
`<name>.plan.svg` (engine stitch-plan preview, real thread colors),
`<name>.sim.png` (needle path drawn from the CSV; one color only), and
`stats.json` with counts decoded from both files. `summary.json` collects them.
About 30 s for all five. Output is byte-identical between runs.

**Read `plan` and `dst` stats differently.** DST caps a stitch at ~12.1 mm, so
pyembroidery writes every longer stitch as JUMP-to-midpoint + STITCH. For
`wide_shape` the plan has 3 jumps and a 14 mm longest stitch; the DST has 360
"jumps" and a 7 mm "longest stitch" for the same sewing. Use `plan` for what the
engine decided, `dst` for what the machine file contains.

## Rebuild (only when a design changes)

```bash
python tools/reference_designs.py build [names...]
```

Needs `/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf` (text goes through
`tools text-to-satin`). Rebuilding is deterministic except for the random ids
the engine's `auto_satin` gives routed letters in `small_lettering.svg`.
Changing a fixture invalidates every baseline taken from it
(`docs/evidence/baseline/`), so prefer adding a new design to editing one.
