# P2-5 — before/after evidence script

`tools/evidence_compare.py --task <ID> --before A --after B` decodes both
sides (SVGs are exported through the engine first; machine files are read as
they are) and writes `compare.png` (whole design, both sides at one scale)
and `compare.json` (`validate decode` of each side and the differences)
into `docs/evidence/<ID>/`.

Sample here: the P0 baseline DST of `wide_shape` against today's engine
export of `tests/fixtures/reference/wide_shape.svg`. Zero difference in every
decode field (2627 stitches, 0 trims). The 14 mm satin on the left is drawn
as full stitches although DST stores each as jump + stitch: the drawing
follows the thread from needle drop to needle drop until a trim, colour change
or stop cuts it.

Limit: a file cannot tell an untrimmed travel over 12.1 mm from a split
stitch, so such travel is drawn as a stitch.
