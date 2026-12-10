# P4-7 gate — Phase 4 on the five reference designs

`run_phase4.py` runs the Phase 4 pass on a scratch copy of each design, in
the order the skills give: `params auto-split` (P4-2), `params auto-spacing`
(P4-1), `params auto-short-stitch` (P4-5), then `tools guide-fill` (P4-6) on
fills whose centre line is at least 3x their mean width. Each side gets lint,
the editor gate, density and a DST decode. `<design>/compare.png` draws the
whole design before (left) and after (right) from the DST. Full numbers are
in `summary.json`.

| design | changed by Phase 4 | lint | gate errors | density hotspots | DST stitches | longest thread |
|---|---|---|---|---|---|---|
| cap_logo | short stitches on the P bowl and S (10 → 0, 16 → 0 crowded ends) | ok → ok | none → none | 0 → 0 | 4874 → 4874 | 3.31 → 3.31 mm |
| round_patch | nothing (one 4 mm satin ring, standard band) | ok → ok | none → none | 0 → 0 | 9104 → 9104 | 4.13 → 4.13 mm |
| small_lettering | 31 narrow satins open to 0.45 mm; 7 get short stitches; the B's fill follows its stem | ok → ok | 3 rail_self_cross → same 3 | 0 → 0 | 1527 → 1441 | 3.01 → 3.00 mm |
| tight_curves | nothing (the snake's tightest rail gap is 0.26 mm with the default inset) | ok → ok | none → none | 0 → 0 | 1668 → 1668 | 3.61 → 3.61 mm |
| wide_shape | 14 mm satin split at 7 mm; both wide satins close to 0.36 mm; the band fill follows the band | **fails → ok** | **width_max → none** | 0 → 0 | 2627 → 3098 | **14.09 → 7.11 mm**, DST jumps 298 → 9 |

Reading it:

- **wide_shape** is the design Phase 4 was for. Its lint and gate errors
  are gone, its longest thread halves, and the DST stops cutting 14 mm
  stitches into jump + stitch. The fill's rows now run along the band
  (P4-6: rows 78° → about 2° off the band, median).
- **cap_logo**: the short-stitch insets move stitch ends on the insides of
  the P and S without changing any count, so the DST numbers are
  identical. The crowding itself is in docs/evidence/P4-5/.
- **small_lettering**: wider spacing on its 0.8 to 1.5 mm columns accounts for most of the
  86-stitch drop (the B's guided fill changes its count too). The 3 `rail_self_cross` errors were there before. They
  belong to P1-26a (whether ring-seam crossings count as defects), still
  open for Ruky. The B's guided fill lays no thread across its counters
  (checked: 0 stitches cross either counter, with copy or parallel offset).
- **round_patch, tight_curves**: nothing to do, and nothing changed.

What the gate found and fixed: with `parallel_offset` as guide-fill's
default, wide_shape's fill gained a density hotspot (36 stitches/mm²,
`preview density` error) in its acute bottom-left corner. `copy`, the
engine's own default, lays none there or on 80° and 140° test arcs, so it
is now the default (docs/evidence/P4-6/).

Not covered by this run:
- P4-3 width advice and P4-4 rungs are advice and review tools. Their
  evidence is in docs/evidence/P4-4/.
- P4-6's end style changes how text-to-satin and shapes-to-satin build
  letters. The committed fixtures are not rebuilt (P1-7), so its evidence
  is in docs/evidence/P4-6/.
