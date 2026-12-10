# P1-23 — engine warnings name their element

**Problem.** Troubleshoot reports a position and the element's
`inkscape:label` (`lib/extensions/troubleshoot.py insert_pointer`). Our
designs are unlabelled, so `validate run` / export `engine_check` could not
say which element a warning was about.

**Fix.** `svg/issue_owner.py`:
1. Maps each position to the elements whose geometry lies within 0.1 mm of
   it, in the engine's px space (ancestor transforms + the viewBox transform
   of `lib/svg/units.py get_viewbox_transform`). Fill areas count too, since
   some warnings sit at `representative_point()` inside a shape.
2. Where several elements qualify, re-runs troubleshoot on each of them alone
   (it validates only the selection) and keeps the one reporting the same
   issue at the same point.

Issues gain `id` (or `id: null` + `id_candidates`).

## Known answer (`ground_truth.py` → `ground_truth.txt`)

Truth = troubleshoot run on every element alone, for all five reference
designs.

| | wrong | unresolved |
|---|---|---|
| geometry only | 0 / 21 | 5 (rings and letters lying on a fill) |
| with engine confirmation | **0 / 21** | **0** |

`tests/test_issue_owner.py` repeats this on a mm-unit document with a
translated and scaled group: `validate run` ids equal the per-element runs.
The control (the same coordinates read as raw user units) does not land on
the element.

Cost: one extra troubleshoot run per tied element, e.g. 3 on cap_logo
(`validate run` 5 s in total).
