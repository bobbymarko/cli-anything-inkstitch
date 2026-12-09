# P1-5 evidence — trims and color changes in DST / PES / JEF

Ink/Stitch 3.3.0 writes every format via its bundled pyembroidery
(`lib/output.py write_embroidery_file`, `trims=True`, `full_jump=True`).
`decode_formats.py` exports each reference design through `export file` as CSV
(the engine's plan — ground truth), DST, PES and JEF, decodes them, and checks
each planned TRIM / COLOR_CHANGE is present **at the same point in the stitch
sequence** (keyed by stitches before the event). `results.json`.

## Result: nothing is lost

| design | plan trims / CCs | DST | PES | JEF |
|---|---|---|---|---|
| cap_logo | 3 / 2 | 3/3, 2/2 | 3/3, 2/2 (+2 trims) | 3/3, 2/2 |
| round_patch | 0 / 1 | 1/1 | 1/1 (+1 trim) | 1/1 |
| small_lettering | 16 / 0 | 16/16 (+1) | 16/16 (+1) | 16/16 (+1) |
| tight_curves | 0 / 1 | 1/1 | 1/1 (+1 trim) | 1/1 |
| wide_shape | 0 / 2 | 2/2 | 2/2 (+2 trims) | 2/2 |

Stitch counts are identical in all four files for every design. Extras:
- **PES** adds a trim before each color change.
- **All three** add one trim in small_lettering where the plan travels from
  "NY" to "EST" with an untrimmed jump (also seen in P0-3).
- DST stores no thread colors (0 threads) — known format limit; PES/JEF keep them.

## Two measurement traps found on the way (CLAUDE.md 4a)

1. **Matching by coordinates is wrong across formats.** A first pass matched
   events by (x, y) and reported PES as having lost every trim and color change
   (0/3, 0/2). PES uses its own origin; matched by sequence position, PES has all.
2. **pyembroidery's default JEF reader misreports trims.** JEF has no trim
   command; the writer (`JefWriter`) stores each trim as three zero-length
   jumps (`\x80\x02\x00\x00` × 3 — counted in the raw bytes: 3 and 16, exactly
   the plan). Read with defaults, pyembroidery drops zero jumps and guesses
   trims from jumps > 3 mm: cap_logo 2/3, small_lettering 10/16, and **279
   phantom trims** on wide_shape (one per 14 mm satin stitch, which JEF's
   12.7 mm limit splits into jump + stitch) — `results_jef_default_reader.json`.
   Read with `{"trims": True, "trim_at": 3, "trim_distance": None}` the file
   matches the plan exactly. Anything that decodes JEF (P2-1) must do the same.

## Open question for a real machine

Long stitches are stored as jump + stitch (DST > ~12.1 mm, JEF > 12.7 mm):
wide_shape's JEF holds 287 jumps over 3 mm inside one satin. A machine set to
trim automatically on long jumps could cut thread mid-column. That depends on
the machine's settings and can't be measured here.
