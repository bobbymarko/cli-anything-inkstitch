# P4-5 — short stitches on tight curves (`params auto-short-stitch`)

Ink/Stitch already shortens satin stitches where their ends crowd on one rail
(`lib/elements/satin_column.py inset_short_stitches_sawtooth`, params
`short_stitch_inset` default "15" % and `short_stitch_distance_mm` 0.25). The
question was whether that default is enough, and where it is not.

Measured on a 270° arc, 3 mm wide, no underlay (same-rail gaps of the top
layer; known-answer control: a straight 3.5 mm column at 0.4 mm spacing
measures 0.4 mm everywhere):

| inner radius | inset "15" | inset "15 30" |
|---|---|---|
| 5 mm | 0 gaps < 0.2 mm | 0 |
| 2 mm | 0 | 0 |
| 1.5 mm | 0 | 0 |
| 1 mm | 16 of 46 (min 0.14 mm) | 0 (min 0.47) |
| 0.5 mm | 24 of 40 (min 0.11 mm) | 0 (min 0.46) |

Same stitch count either way. So the command keeps the engine's default and
adds its second level only where the plan shows the first failing: "15 30",
then "25 50" (50 is the engine's cap) if that still leaves crowded ends.

Reference designs (whole design, underlay off so only the top layer shows;
crowded ends circled red):

- cap_logo: 26 → 0 (`cap_logo_before.png`, `cap_logo_after.png`): the
  insides of the P bowl and both S curves; both get "15 30". The ring and C
  are left alone.
- small_lettering: 31 → 0 (`small_lettering_*.png`, zoom on "2026" in
  `small_lettering_numbers_zoom.png`): 11 of 31 satins change, mostly the
  small numerals' counters (7 need "25 50").
- round_patch, tight_curves, wide_shape: nothing crowded, nothing changed.
  The tight_curves snake's tightest gap is 0.26 mm with the default.

A lock stitch runs out and back along one line, so its ends land on the
end two before (gap 0); those retraces are not counted (`RETRACE_MM`). The
first version counted them and flagged 2 "crowded" gaps on almost every
letter.

Tests: tests/test_short_stitch.py (gap measure on known answers; the engine
control; tight vs wide ring; the full plan with underlay differs after the
command, so the engine reads what we write; dry run and `--overwrite`).
`make_evidence.py` regenerates the pictures.
