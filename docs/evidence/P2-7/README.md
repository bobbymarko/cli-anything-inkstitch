# P2-7 — stitch-sim draws per colour and follows the thread

`wide_shape_old_vs_new.png`: `preview stitch-sim` on the P0 baseline
`wide_shape.dst`, old code (left) and new (right), whole design, same size.

* Old: every block in `threadlist[0]`'s colour (DST stores none, so the
  default red), and the left 14 mm satin drawn as grey dashes. DST stores a
  move over 12.1 mm on an axis as jump + stitch; the old loop drew the jump
  dashed and skipped the stitch after it.
* New: one colour per block (the file's thread, or a palette when the file
  has none) and the split stitches drawn as thread. The JSON reports
  `split_stitches` (289 here) and `untrimmed_travel`.

The split limit is read from pyembroidery's writer (`MAX_STITCH_DISTANCE`,
compared per axis in `EmbEncoder.interpolate_gap_stitches`), so a 14.9 mm
diagonal of 10 × 11 mm is a plain stitch in DST, and PES holds 14 mm whole.
A file cannot tell untrimmed travel longer than the limit from a split stitch;
both lay thread, so both are drawn as thread.

Note: `docs/evidence/baseline/*/*.sim.png` were not made by this command's old
code (the baseline wide_shape image shows the satin solid), so they are no
reference for it.
