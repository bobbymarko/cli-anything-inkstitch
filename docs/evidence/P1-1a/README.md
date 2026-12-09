# P1-1a evidence — merge upstream #19 (square pairing rungs for hand-edited satins)

Ink/Stitch 3.3.0. "Before" = commit 44e500e (pre-merge), "after" = the merge plus
the starting-point comments.

## 1. Hand-edited satin (`hand_edited/`)

`hand_edited/hand_edited_satin.py` drives the editor's real edit path
(`artifact.design_model.apply_edits`, op `set_path`) on a rung-less 4 mm arched
satin (34 mm outer radius, 140° sweep), then asks the engine for the stitch plan
and measures how far each column-crossing stitch leans off the local cross
direction. The edit leaves the outer rail with 13 nodes and the inner with 7,
the extra 6 bunched at the left end — what node inserts while reshaping produce.

| column | rungs added | stitches | slant median | p90 | max |
|---|---|---|---|---|---|
| control_slanted (rungs drawn leaning 2 mm over 4 mm; known answer 26.6°) | – | 204 | 21.2° | 26.6° | 26.6° |
| control_square (the arch before the edit) | – | 422 | 0.0° | 5.5° | 5.5° |
| **edited, before** | 0 | 278 | **59.8°** | 76.9° | 78.8° |
| **edited, after** | 31 | 424 | **4.3°** | 10.0° | 15.5° |

The controls validate the measurement (CLAUDE.md 4a): the slanted control reads
exactly 26.6° for the rung-direction stitches; the other half of a zigzag leans
by one stitch spacing (~0.4 mm over 4 mm = 5.7°) less, which is why its median
is lower and why the square control's p90 is 5.5° rather than 0°.

Pictures (whole design, grey = rails/rungs, blue = engine needle path):
`hand_edited/before/edited.png` sweeps diagonally along the arch (stitch count
drops to 278 because each stitch spans far more column); `hand_edited/after/edited.png`
looks like the unedited control. `report.json` in each folder has the numbers.

## 2. Reference designs (`after/`)

`tools/reference_designs.py render --out docs/evidence/P1-1a/after`: all 26
output files (CSV, DST, plan SVG, sim PNG, stats) are **byte-identical** to
`docs/evidence/baseline/`; only the commit hash in `summary.md` differs. Expected:
#19 only acts inside the editor's `set_path` op, which no reference design uses.
The duplicate per-design files were not kept; `summary.*` and `manifest.json` were.
