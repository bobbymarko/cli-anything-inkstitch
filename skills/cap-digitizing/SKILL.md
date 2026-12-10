---
name: "cap-digitizing"
description: >-
  How to digitize a design for a cap or beanie with cli-anything-inkstitch: record the cap style and frame, check size and bill-seam placement, apply the cap presets, fix small lettering, sequence bottom-up and centre-out, then verify the machine file. Use whenever the design will be sewn on a cap (structured, unstructured, trucker) or a beanie cuff. Every number is a starting point with its source; confirm on a sew-out.
---

# Cap digitizing

A cap is the hardest common substrate: the front is curved, only held at the
bill, and on a cap frame the needle works against a moving, half-supported
panel. Designs that sew cleanly flat pucker, gap or drift on a cap. This skill
is the cap-specific layer on top of `embroidery-digitization` (parameter
wisdom) and `cli-anything-inkstitch` (command reference). Read those for
anything not cap-specific.

Ink/Stitch itself has no notion of caps. Everything here is this CLI's own
context, checks and presets, written onto ordinary Ink/Stitch params.

## The workflow

```bash
PROJ=/abs/path/logo.json

# 1. Say it is a cap. Style decides height limits and presets; frame decides width.
cli-anything-inkstitch document set-context --project $PROJ \
    --cap-style structured --cap-frame standard \
    --set cap_bill_gap_mm=12          # where the operator will place it (optional)

# 2. Assign stitch types as usual, then the cap preset per element.
cli-anything-inkstitch params apply-preset --project $PROJ --id logo_fill --preset cap
cli-anything-inkstitch params apply-preset --project $PROJ --id border    --preset cap
# small lettering columns (under ~2 mm wide):
cli-anything-inkstitch params apply-preset --project $PROJ --id text0_l3_c0 --preset cap-small-text-satin

# 3. Sequence for the cap, then drop the trims nobody needs.
cli-anything-inkstitch tools sequence --project $PROJ --cap --dry-run   # read the runs first
cli-anything-inkstitch tools sequence --project $PROJ --cap
cli-anything-inkstitch tools optimize-trims --project $PROJ

# 4. Check, export, look.
cli-anything-inkstitch --json validate lint --project $PROJ             # cap_* findings
cli-anything-inkstitch --json artifact gate --project $PROJ --engine     # satin passes, seams
# satin_multi_pass on a closed ring (the engine sewed it in two passes, two seams):
#   cli-anything-inkstitch params set --project $PROJ --id border --end_at_nearest_point=False
cli-anything-inkstitch export file --project $PROJ --format dst --out /abs/logo.dst
cli-anything-inkstitch --json validate decode /abs/logo.dst
cli-anything-inkstitch preview stitch-sim --dst /abs/logo.dst --out /abs/logo-sim.png
```

Steps 2 and 3 can be repeated in either order. Sequencing never changes
params, and presets never change order.

## 1. Context

| `--cap-style` | What it is | Preset family | Max height |
|---|---|---|---|
| `structured` | stiff buckram front (most 6-panel baseball caps) | structured | 53.3 mm (2.1 in) |
| `trucker` | structured foam front, mesh back | structured | 53.3 mm |
| `unstructured` | soft front, no buckram (dad caps, usually low profile) | unstructured | 50.8 mm (2.0 in) |
| `beanie` | knit cuff | beanie (knit numbers) | 50.8 mm (assumption, tune it) |

| `--cap-frame` | What it is | Max width |
|---|---|---|
| `standard` | ~180° cap frame, front only | 114.3 mm (4.5 in) |
| `wide-angle` | ~270° commercial cap driver | 139.7 mm (5.5 in) front only; wrapping to the sides needs the machine's own field spec |
| `flat` | hooped flat (sticky backing, beanie hoop) | the hoop (`document set-hoop`, `hoop` lint check) |

Height rule behind the numbers (BERNINA cap guide, Melco): measure from the
bill seam to where the crown starts curving away, then subtract 1 in. Override
any limit with `--set cap_max_height_mm=…`, `cap_max_width_mm`,
`cap_min_bill_gap_mm`, `cap_min_text_mm`, `cap_fabric_pull_comp_mm`.

## 2. Size and placement (`validate lint`)

- `cap_height`, `cap_width`: the plan's needle extent (pull comp and underlay
  included) against the limits above. Over the height, the design wraps over
  the crown curve and distorts.
- `cap_bill_gap`: the design's bottom under 9.5 mm (3/8 in) above the seam
  between front and bill. The presser foot rides that seam. BERNINA advises
  3/8–1/2 in. The gap is the operator's placement, so lint only knows it when
  you set `cap_bill_gap_mm`.
- All cap findings are warnings. They never fail `ok`.

## 3. Presets (`params apply-preset --preset cap`)

`--preset cap` picks `cap-<family>-<satin|fill>` from the cap style and the
element (satin column or tatami fill). Each preset JSON carries its `why` and
`sources`.

| Preset | Params | Why |
|---|---|---|
| `cap-structured-satin` | contour + zigzag underlay, pull comp 0.25 mm | German underlay anchors the column on the stiff, curved panel; structured fronts want tighter pull comp |
| `cap-structured-fill` | underlay at `45 -45`, 1.0 mm rows, pull comp 0.15 mm | Melco: light, crossed, diagonal underlay. Fill pull comp at the low end; the engine's row rebuild adds ~0.13 mm |
| `cap-unstructured-satin` | contour underlay, pull comp 0.2 mm | a softer balance: no stiffening, no edge build-up |
| `cap-unstructured-fill` | one default underlay layer, pull comp 0.1 mm | |
| `cap-beanie-satin` / `-fill` | German / cross-hatch underlay, pull comp 0.35 / 0.3 mm | knit numbers from the fabric table |
| `cap-small-text-satin` | center-walk underlay only, pull comp 0.2 mm | small lettering, see §4 |

Notes:
- The fill underlay angles `45 -45` are absolute. If the top fill also runs
  at 45° or -45°, one underlay layer is parallel to it; set
  `fill_underlay_angle` by hand then.
- Melco: don't run fill rows parallel to the centre seam (a vertical fill on
  a cap front opens up along the seam). Pick `angle` across it.
- Narrow satin columns (< 2 mm) should not get zigzag underlay: use
  `cap-small-text-satin` instead of `cap-structured-satin`.
- A user preset of the same name in `~/.config/cli-anything-inkstitch/presets/`
  wins, so tune them per shop.

## 4. Small lettering (`validate lint` on `text-to-satin` groups)

- `cap_text_small`: capitals under 6.35 mm (0.25 in, Printful's hat guide).
  Enlarge the text, or switch to an Ink/Stitch font digitized for small
  sizes (`font compose` with `small_font`, `glacial_tiny`, `caffeine_tiny`;
  see the digitization skill's lettering Q&A).
- `cap_text_underlay`: columns under 2 mm without center-walk underlay, or
  with zigzag. Apply `cap-small-text-satin` to the listed `ids`.
- `cap_text_narrow`: columns under 1 mm sewn. Each column comes with
  `suggest_pull_compensation_mm`: the fabric's share (0.2 mm, 0.35 on a
  beanie) plus half the missing width. Satin pull comp is per side, and the
  fabric's share only gets the column back to its drawn width. Setting the
  suggestion clears the warning. If the suggestion is large (> 0.4 mm),
  enlarge the text instead: wide pull comp on a tiny letter fills its counters.

## 5. Sequence (`tools sequence --cap`)

Sew from the bill up and from the centre seam out, so the fabric is pushed
toward the free edges instead of into a bubble.
- Only units inside a run of one colour move. Colour changes and
  fill-under-outline layering stay as you set them, so set the colour order
  yourself first.
- Rows go bottom first. Inside a row: the unit nearest the centre line, then
  outward to the left, then outward to the right.
- Letters of a `text-to-satin` word move as units. Their columns, and the
  engine's Auto-Route groups, keep their own order.
- Every reordered unit except a run's last now ends in a trim. Run
  `tools optimize-trims` after, to strip the ones that walk short or covered.
- Melco also advises sewing lettering last. The tool does not move lettering
  across colours, so put lettering in its own (last) colour where you can.

## 6. Verify

- Check `validate decode` on the DST, not only PES. PES readers turn long
  jumps into trims; DST shows untrimmed travel (`longest_thread_mm`).
- `preview stitch-sim` on the DST: each colour block in its own colour, and
  dark-grey dashes are thread lying on the cap. Look at the whole design.
- `tools/evidence_compare.py --before old.svg --after new.svg` for any change
  you want to justify.
- Then sew it. Every number here is a starting point (roadmap P3-7: Ruky
  test-stitches the cap reference design).

## Not covered yet

- 3D puff (foam, denser satins, capping stitches at column ends).
- Side and back panels, and the wrap a 270° driver allows.
- Automatic fill-angle choice relative to the seam.

## Sources

- BERNINA, "JEI E 16 Cap Embroidery" (height rule, 2.10–2.25 in standard,
  2.0 in low profile, 3/8–1/2 in above the seam; width depends on frame and
  machine).
- Melco cap digitizing guide (same height rule; light, crossed, diagonal
  underlay; fill direction not parallel to the seam; start at the bill).
- OTTO Cap decoration specs (cap front max 4.5 in wide × 2.25 in high).
- Printful hat logo size and placement guide (structured caps 4–5 in wide;
  letters at least 0.25 in).
- `skills/embroidery-digitization/SKILL.md` (fabric pull-comp table, underlay
  strategy, satin > 1 mm).
