# P1-26 — junction cutting in the satin lettering planner

## What changed

The planner cuts a letter at each medial-axis junction by one fixed rule
(`planner/autostrokes.py _piece_strokes`): the straightest pair of branches runs
on through as one stroke, every other branch butts against it. Where that rule
picks the wrong pair, columns stack (P1-10's `flag_stacked` catches it) and the
letter falls back to fill.

* `letter_strokes(..., choices=, options_out=)`: a junction can now be cut
  another way: a named pair of its ends runs through (`("pair", a, b)`), or no
  pair does (`("none",)`, a corner). `options_out` lists the junctions. With
  neither argument the planner is unchanged.
* `glyph_columns.plan_text` (`search_junctions=True` by default): **only a
  letter that fails** as planned is re-planned with each junction cut every
  other way, one junction at a time and then two at a time (at most 160 plans).
  A re-cut is kept only if it passes the **same, unchanged checks** (flat_check,
  flag_stacked with `STACKED_SHARE_MAX` 0.35 and the 0.5 mm² gate) **and** a
  quality gate (below). Among those, the one whose columns overlap least wins.
  A letter that passes as planned is never searched, so its plan cannot change.

## Why there is a quality gate

By the existing checks alone the search "fixed" 61 of the 84 failing survey
letters. Looked at, many were plainly wrong. A Q tail laid along its ring and
out the other side reads as a crossing to the stacked detector. Thin serif
letters were planned with whole arms bare, and those still pass `flat_check`'s
sewable-area rule. A re-cut must therefore also be as good as a typical letter
that already passes. Each measure must be at or under the **90th percentile of
the 1,135 survey plans that pass as planned** (`survey/metrics.py`, `m2.py`,
`m3.py`):

| measure (`plan_quality`) | p90 of passing plans |
|---|---|
| bare share of the whole glyph | 13.45 % |
| widest overlap of two columns, in squares of their widths | 0.49 |
| worst rung lean from square to the centreline | 36.35° |
| widest rung / column median width | 1.81 (added after an Inter "R" rung stretched across the waist) |
| non-neighbouring rungs of one column that cross | 0 |
| area a column's own quads overlap, in squares of its width | 0.091 (these two were added after rule 3 caught a Liberation "a" at 20 mm: 0 → 90 crossings) |

Every measure was added because a re-cut that I looked at was bad. None was
picked in advance.

## Pass rules

**(1) Survey: failures go down, nothing that passed fails.** Re-run with the
current code first: `survey/before.json` (main) and `survey/after.json`
(`survey/survey_ok.py`, 10 fonts × A–Z a–z 0–9 × 6 and 4 mm = 1,240 plans; C059
and Nimbus come from `fonts-urw-base35`). **84 → 59 failing, 0 newly failing,
25 re-cut** (`survey/cmp.py`). All 25 are drawn in `images/recut_survey_*.png`.
How they look to me:

* Clean: DejaVu Sans Bold F (6 and 4 mm: stem plus two bars), Liberation Sans
  Q 4 mm (ring plus a tail that butts it), C059 D, T, n, M 4 mm, k 4 mm,
  DejaVu Serif g and r 4 mm, Caladea I, N, R, U, V, i, A 4 mm, Liberation Serif
  E and T 6 mm (serifs left bare, as in other passing letters of that font).
* **Weak, but within the gate:** DejaVu Sans Bold **B** 6 mm (see below), C059
  **Y** 6 mm (a wide trapezoid where the arms meet the stem), C059 **g** 6 mm (a
  dense fan where the ear joins), Caladea **r** 6 mm (a broken-up arm), C059 M
  6 mm (a diagonal runs over the right stem's top), Nimbus Sans Bold **1** (a
  small fan where the flag meets the stem).

**(2) small_lettering top-layer self-crossings = 0.** **Not met literally.**
Every column that is not a closed loop is 0, except one crossing in the 4 mm "E".
What the non-zero counts are, each checked against a control
(`small_lettering_crossings_*.txt`, `controls/`):

* **Lock stitches.** The 1–2 crossings on k, y, n, … disappear with `ties`
  set to 3 ("neither", reader `lib/elements/element.py ties`): the tie-in
  crosses the first satin stitch. `strip_measure.py --no-ties` measures without
  them, and every count below is without ties.
* **Ring seams ("o", "o", "0": 4 each).** `controls/ringctl.py` replaces the
  planned ring with a perfect annulus that has the same pairs and the same
  0.3 mm seam overlap. It crosses itself the same **4** times, with or without
  pull compensation. The same perfect ring without the overlap scores 0–1. These
  crossings are the designed seam overlap (`columns.RING_OVERLAP_MM`: pull-in
  opened a butted seam), not a planning defect.
* **"6" (16).** It is one column whose bowl closes back onto its own start,
  where the stem runs on. Cut into two columns at that joint
  (`controls/sixctl.py`), the bowl alone still crosses itself 7 times: its seam
  is the ring case. The rest is the stem laid over the bowl's butting start.
  With pull compensation 0 the count is 6. This is the same seam, inside one
  column.
* **"E" corner (1).** It sits at the mitred top-left corner and is 0 with pull
  compensation 0: two corner stitches lengthened by pull comp touch.

The junction search does not touch any of these, because they are all letters
that pass. Making the count literally 0 needs a decision about the seam (no
overlap, or the overlap sewn in step with the start) and about pull comp at
corners. That is a sewing question, not a junction-cut one.

**(3) 10/20/30 mm, DejaVu Sans Bold, Liberation Sans Bold, Inter Bold.** Only
letters whose plan changed can change. `survey/changed.py` lists 9 (2 more
would have changed before the self-overlap gate). Both sides were sewn as satin
(`--fallback satin`) and counted with underlay and ties off
(`rule3_10_20_30mm.txt`): **none got worse**. DejaVu "Q" at 20 mm went from
**44 → 0**; the other 8 went 0 → 0. Their plans are in
`images/recut_10_20_30mm.png`: E and F are a stem plus square-butting arms, Q is
a ring plus a tail, and Inter R is stem, bowl, bar and leg.

**(4) `flag_stacked` / `STACKED_SHARE_MAX` unchanged.** Yes. Every re-cut passes
the detector as it was, and `tests/test_stacked_columns.py` still pins the
old cut of the B and the 20 mm E as stacked (`search_junctions=False`).

**(5) Look at the whole of small_lettering and at the survey sheet.**
`images/small_lettering_before_after.png` shows the whole design with both
sides rebuilt from main and from this branch. Everything is identical except
the "B", which is satin again instead of fill (1533 → 1546 stitches, jumps 4 →
4). `images/B_6mm_sewn_underlay_off.png` shows the B sewn alone: the stem and
both bowls are clean, but **the waist is still a tangle** (fixed by P1-26b, below). The upper bowl's end,
a short fanned piece and the lower bowl cross there between columns. No
within-column check sees it (top-layer crossings 0). The search found only one
re-cut of this B that passes the checks (`controls/bcands.py`), so the search
alone could not do better.

The committed reference fixture is **not** rebuilt here. That would
re-baseline the gate (P1-29 style), which is Ruky's call.

## Tests

`tests/test_junction_search.py`:
* passing letters plan identically with and without the search;
* F 6 mm, Q and E 20 mm are re-cut and pass, and are still flagged without the
  search;
* the gate rejects the self-overlapping Liberation "a";
* the quality measures match a known-answer control;
* an engine differential: the re-cut 20 mm Q sews a different plan with 0
  top-layer crossings, where the old cut had more than 0 (44 measured).

`tests/test_stacked_columns.py` now uses "Gr" for its fallback tests, because
"B" no longer falls back.

Scripts under `survey/` and `controls/` were run from `/tmp/p126` and import
each other by that path. Adjust `sys.path` to re-run them.

## P1-26b — the "B" waist (joined bowls)

What the waist tangle was: the planner split each bowl into two columns at its
right side, with no drawn corner there (2 "hard seams", `column_checks.seams`).
The lower bowl's upper piece then fanned into the waist, under the upper
bowl's end. No check within one column could see that.

**A measure that sees it:** whole-letter top-layer crossings, counted within
each column and between columns, with underlay and lock stitches off
(`join/xinproc2.py`). The re-cut DejaVu Sans Bold "B" at 6 mm scores **79**.

**The fix (`glyph_columns._join_text_seams`):** the strokes behind each hard
seam are chained into one, the letter is re-planned with plan_text's own steps,
and each joined column's rails are laid on the outline (`follow_outline`). This
is what `plan_shapes` already did for artwork. The joined plan is kept only if
it passes flat_check, flag_stacked and the search gate, has fewer hard seams and
has no more fans. The "B" becomes stem + upper bowl + lower bowl. Whole-letter
crossings go **79 → 41**, every column scores 0, and the waist is clean
(`images/B_6mm_sewn_underlay_off_joined.png` next to
`images/B_6mm_sewn_underlay_off.png`; whole design in
`images/small_lettering_before_after.png`, where everything but the B is
unchanged).

**Why the join applies only to re-cut letters:** I measured every letter it
would change if allowed everywhere: 16 survey plans plus 3 at 10 mm
(`join/joined_list.py`, `join/changed2.py`). Whole-letter crossings went down
for 18 of 19, for example Inter Bold "B" 6 mm **144 → 53**, Liberation Sans
"m" 10 mm 80 → 52 and FreeSans "5" 29 → 7. They went up for one: Caladea "c"
6 mm, **4 → 19**, where the ball terminal folds into the joined column.

Counting within columns only, 5 of those letters looked worse. In 4 of them the
crossings had only moved from between two columns to inside the joined one, and
the whole-letter count went down. The plain within-column count from P1-10 is
the wrong yardstick for a change that alters how many columns there are.

No plan-level measure separated the Caladea "c" from the rest: rung turn, tilt,
piece length and the gate measures all overlap. I also tried a plan-level
zigzag estimate (`join/proxy.py`). Checked against the engine on these 19, it
got the direction wrong on 5, so it is not used.

So only letters the junction search re-cut are joined. In the survey that is
the DejaVu "B" alone. At 10/20/30 mm nothing changes beyond P1-26's 9 letters.
Letters that pass as planned, such as Inter Bold "B" with its 144 crossings,
are logged as P1-26c.
