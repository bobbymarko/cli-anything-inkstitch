# P1-4 evidence — density on the reference designs

`measure_density.py` (`--controls` for the known-answer shapes) → `density.json`.
Stitches are the engine's plan vertices for just those elements (underlay
included); area is the drawn shape; peak is the busiest 0.5 mm cell, as
`tools density-map` computes it. No code changed; reference output untouched.

## Controls (CLAUDE.md 4a)

| shape | expected | measured |
|---|---|---|
| 37 mm tatami square, defaults | area 1369 mm², ~1.67/mm² (P0-1: 2281 st) | 1369.0 mm², 2221 st, 1.62/mm² (row phase differs with position) |
| 30 × 4 mm satin, 0.4 spacing, no underlay | 120 mm², ~150 st, ~1.25/mm² | 120.0 mm², 160 st, 1.33/mm² (+ lock stitches) |

Whole-design stitch totals equal the baseline plan counts (4874, 9104, 1529,
1668, 2627), so the per-id renders cover every stitch.

## Results

| design | group | stitches | area mm² | average /mm² | peak /mm² |
|---|---|---|---|---|---|
| cap_logo | tatami fill | 3310 | 1557.8 | 2.12 | 28 |
| cap_logo | satin | 1564 | 600.8 | 2.60 | 28 |
| round_patch | tatami fill | 7443 | 3728.6 | 2.00 | 24 |
| round_patch | satin | 1661 | 891.9 | 1.86 | 28 |
| small_lettering | lettering | 1529 | 201.7 | 7.58 | 24 |
| tight_curves | satin | 901 | 394.8 | 2.28 | 16 |
| tight_curves | tatami fill | 728 | 215.1 | 3.38 | 24 |
| wide_shape | plain 14 mm satin | 350 | 573.5 | 0.61 | 12 |
| wide_shape | split satin (7 mm) | 776 | 573.5 | 1.35 | 32 |
| wide_shape | tatami fill | 1473 | 573.5 | 2.57 | 32 |

`tools density-map` (defaults: 0.5 mm cells, warn 20, error 35, warning
regions ≥ 1 mm²): peaks 24–32, **zero hotspots** on all five designs.

`lettering_area_check.png`: the satin areas (green) used for the lettering row
under its stitches (red). The area includes a few letter counters, so 7.58 is
if anything an underestimate.

## Conclusion (written into `skills/embroidery-digitization/SKILL.md` §4)

The two conflicting numbers measure different things: "0.6–1.5 /mm², > 2.0
over-stitched" is an **average**, "32/mm², no hotspots" is a density-map
**peak**. The average rule is wrong for Ink/Stitch — every default-spacing fill
with underlay measures 2.0–2.6, and satin averages rise as columns narrow
(lettering ~7.6). It was removed; the skill now gives the measured table and
points to spacing params + density-map hotspots instead.
