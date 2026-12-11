# P6-5 colorways: the SUMMIT cap logo in three thread schemes

`run_colorways.py` rebuilds everything here from `docs/evidence/P5-4/out/summit.svg`
(copied to a scratch project; the evidence file is not changed):

1. `colorway slots`: 3 slots in sewing order, `#0f4678` (mountains, rule,
   lettering), `#f38b1c` (sun), `#ecece6` (snow caps).
2. `brand create` + three `colorway add`: **Original**, **On navy cap**
   (Madeira Polyneon 1801 white mountains and lettering, sky-blue snow) and
   **Tone on tone** (one stone thread for slots 1 and 2, bone for 3).
3. `colorway export --formats dst,pes --threadlist`.

`colorways.png` draws each DST's stitches in the colours the engine's own
threadlist gives each colour block (DST carries none), on a cap-coloured
background. `summary.json` is the export payload plus those block colours.

| Colorway | Stitches (DST / PES) | Colour changes | Blocks named by the engine |
|---|---|---|---|
| Original | 5846 / 5846 | 3 | Summit Navy, Summit Orange, Summit Navy, Snow |
| On navy cap | 5846 / 5846 | 3 | White 1801, Summit Orange, White 1801, Sky |
| Tone on tone | 5846 / 5846 | 1 | Stone, Bone (slots 1 and 2 merged) |

Same stitch count in every colorway, and the engine's block order matches
the slot order. In tone on tone the merged slots sew as one block: two
fewer colour changes, and the sun no longer reads against the mountain
(lesson 18 in the digitizing skill, section 16).
