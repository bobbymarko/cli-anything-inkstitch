# P1-22 — reference-design engine warnings: all harmless

Current counts (after the P1-29 rebuild): cap_logo 3, round_patch 1,
small_lettering 17, tight_curves 0, wide_shape 0. All come from
`lib/elements/satin_column.py SatinColumn.validation_warnings`. Each was
mapped to its element and tested by rewriting the element into the form the
warning asks for: if the engine sews the same plan, the warning changes
nothing.

| Warning | Where | Test | Verdict |
|---|---|---|---|
| Rail is a closed path (×2) | cap_logo `logo_border`, round_patch `patch_border` (builder `satin_d(closed=True)`) | `Z` replaced by an explicit line back to the first node, i.e. "break the path at the start node" as the warning suggests | **Identical plans** (943 / 1661 stitches). Harmless. |
| Satin has no rungs (×16) | text-to-satin columns with 2 rails, equal node counts | Engine reads them as "old-style" satins and draws rungs at paired nodes (`_synthesize_rungs`). Drew those rungs in explicitly. | **Whole design identical**: same stitch count and structure, no penetration moves more than 0.001 mm (`render_compare.txt`). Rendered alone, some differ only in the opening tie-in. Harmless. |
| Satin has exactly two rungs (×2) | small_lettering `text0_l4_c1`, `text0_l4_c2` | Engine guesses the 2 longest subpaths are rails (`rail_indices`) | Guess = the rails text-to-satin wrote (lengths 12.7/14.1 vs 4.9/4.6 rungs; 13.4/13.8 vs 5.2/2.9). Harmless. |
| Rung doesn't intersect rails (×1) | small_lettering `text1_l6_c0` (the "6"), subpath 7, which ends exactly on a rail node | Whole design with the rung extended 1.3× so it clearly crosses; and with it removed | **Extended = identical**: the engine already sews it as a crossing rung, so the warning is a validation false alarm. (Removed: moves stitches up to 0.031 mm.) Harmless. |

**Control.** In `differential.py`, sliding one drawn-in rung 1 px along a rail
changes the plan (37 → 39 stitches). So "identical" really means identical.

**Looked at.** `small_lettering_committed_vs_explicit_rungs.png` and
`cap_logo_committed_vs_explicit_rungs.png` show both versions of the whole
design. Every warned letter sews as a clean zigzag across its column.

**Seen while looking, not caused by any warning** (logged as P1-33): the cap
ring has a seam at 3 o'clock, where its rail starts. A short tie-in tail
sticks out past the outer edge. It is the same with the rail broken at that
node.

No builder change, so no re-baseline. `tests/test_reference_designs.py::
test_engine_warnings_are_the_accepted_set` pins this set: any new warning
fails the test until it has been judged the same way.
