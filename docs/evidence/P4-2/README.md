# P4-2 — auto split for wide satins (`params auto-split`)

Ink/Stitch already splits satin stitches; the command chooses which columns
and writes the engine's own settings (`lib/elements/satin_column.py`):
`max_stitch_length_mm` (7 mm, Wilcom's Auto Split tip "to preserve the satin
effect"), `split_method` (staggered by default: Ink/Stitch's option that keeps
splits from lining up into a "valley"; `--method random` sets the default
method with `random_split_phase`; `simple` centres them), and
`zigzag_underlay_max_stitch_length_mm` when the column has zigzag underlay.
Only columns whose widest interior width is over the limit are touched; a
column that already splits is kept unless `--overwrite`.

wide_shape (DST, whole design, `wide_shape_compare.png`): `wide_satin` (14 mm,
no split) gets split; `wide_split` already splits and is kept. 2627 → 3087
stitches, DST jumps 298 → 9 (pyembroidery no longer cuts 14 mm stitches into
jump + stitch), longest thread 14.09 → 7.09 mm. The gate goes from a
`width_max` error to `width_split` warnings, and lint from `width_max` +
`stitch_long` errors to clean; the engine plan's longest stitch is 7.01 mm.

Engine checks in `tests/test_auto_spacing.py::TestEngineSplits`: a hand-set
6 mm split caps the plan at 6 mm (control), auto-split caps a 12 mm column
with zigzag underlay at 7 mm, and the split positions: simple puts 151 of
157 inner penetrations at one place, staggered spreads them over six (at most
39 of 233).
