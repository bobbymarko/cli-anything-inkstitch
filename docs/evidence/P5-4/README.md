# P5-4 gate: a PNG cap logo goes all the way to DST with lint passing

`run_gate.py` rebuilds everything here. It draws a three-colour cap logo
(mountains, sun, snow caps, a rule and the word SUMMIT) with Inkscape,
exports it as an 800 px transparent PNG, and then uses only the CLI:

1. `document import-image --width-mm 85 --palette "Madeira Polyneon" --sew-first "#f08a24"`
2. `document set-context --cap-style structured --cap-frame standard`
3. `tools shapes-to-satin --fabric cap`: the lettering and the rule become
   satin columns; the mountain, sun and snow caps stay fills
4. `params apply-preset --preset cap` on the fills, then one fill angle per
   colour (`--angle` 15 / -60 / 60)
5. `tools sequence --cap`, `tools optimize-trims`
6. `validate lint`, `artifact gate --engine`
7. `export --format dst`, decode the DST, `preview stitch-sim`, and the
   engine's realistic render

## Result (summary.json)

| Step | Result |
|---|---|
| Import | 3 colour layers; pixel agreement 99.84 % (layer IoU 0.996 / 0.996 / 0.979) |
| Threads | Royal Blue 1843 (ΔE94 3.4), 1955 (ΔE94 0.8), Blanc de Blanc 1804 (ΔE94 4.1) |
| Lint | **ok, 0 warnings, 0 errors** (cap limits 114.3 × 53.3 mm) |
| Gate (engine) | **ok**; 5846 stitches, 16 trims, 0 untrimmed moves, longest stitch 3.91 mm |
| DST decode | 5846 stitches, 2 colour changes, 80.0 × 49.2 mm |

`source_vs_thread.png` is the source art beside the engine's realistic
render. `out/summit_sim.png` is the needle path (DST carries no thread
colours, so the sim uses its default palette; it draws every stitch as a
1 px line, so fills look open there; the top rows are the engine's default
0.25 mm apart, `lib/elements/fill_stitch.py row_spacing`).

## Review round (Ruky, 2026-12-10)

The first version sewed everything as tatami at one angle. After review:

- **Lettering as satin.** `shapes-to-satin --fabric cap` plans each letter
  as satin columns. New `--wide-as-fill` (on by default): a shape with a
  column over 7 mm whose width at least doubles along it stays a fill (the
  `element describe` width_advice rule, embroidery/wide_shapes.py). Without
  it the sun was planned as one 17 mm satin column.
  The second M then failed the planner's outline check and fell back to
  fill (fixed in round three, below).
- **Fill angles.** Mountain 15°, sun -60°, snow caps 60°: adjacent colours
  at least 45° apart, none at ±45° (the cap preset's underlay) or 90°
  (parallel to the cap's centre seam).
- **Layout.** The stand-in art now has the rule running from the mountain's
  left edge to the sun's right edge, SUMMIT centred under it.
- **Overlap and pull.** Unchanged and already in place: each colour runs
  0.3 mm under the colours sewn after it (import `--overlap-mm`), fills
  carry 0.15 mm pull compensation and the cap satins 0.4 mm per side
  (shapes-to-satin FABRICS["cap"]).
- **Engine warnings.** The export's engine check lists "Satin has no rungs"
  and "Satin has exactly two rungs" on some columns: both shown harmless in
  P1-22 (docs/evidence/P1-22): the engine pairs the same points either way.

## Second review round (Ruky, 2026-12-10)

- **Sun behind the mountain.** The sun sewed after the mountain (import
  order was largest area first), so its row ends beaded over the navy
  slope. New `import-image --sew-first`: the sun sews first, runs 0.3 mm
  under the mountain, and the mountain's slope is the edge you see.
- **Letter spacing.** The stand-in art's letter spacing went from 12 to
  22 px: satin with cap pull compensation sews bolder than the vector.
- **Bar height.** The rule is a 2 mm satin; the 7 mm split rule
  (`params auto-split`, wide_shapes.py) covers it if the logo is scaled up.
- **M junctions: fixed.** Joint overlap and mitre options did nothing
  because the cause was upstream: the trace's blur rounded every corner,
  and the refit turned each corner into a curve running several px down
  the edge, so the planner cut the Ms in the wrong places (diagonals fanned
  into the stems, 2.0–2.6 mm² of column overlap; the vector M has 0.98).
  New `sharpen_corners` (trace/image_import.py) puts each rounded corner
  back at the intersection of the straight runs either side. Both Ms now
  plan as satin with 1.5 mm² overlap (`tests/test_image_import.py
  TestCorners`, fixture `dejavu_bold_mm.png`), and the mountain and snow
  cap corners are sharper too. `m_before_after_vector.png`: traced MM
  before | after | the same MM as vectors.

All of these, written as rules for a future auto-digitizer: skills/embroidery-digitization/SKILL.md §16.

## Control: the same logo as vectors

The first version of the source, converted text-to-path and run through
the same presets (all tatami), lints clean (gate ok, 4783 stitches). The imported design must do
as well; at first it did not.

## What the gate caught

The first import lint-warned `stitch_short` three times. The vector control
had none. Cause: the old vtracer outlines kept small stair notches on 45°
slopes (the mountain sides), and the 45° cap underlay rows broke into
0.18 mm stitches along them. Fixes:

- **Tracer.** vtracer was replaced by a per-component Gaussian blur
  (`smooth_px`) and the 0.5 iso-line by marching squares
  (`trace_layers`, `iso_contours`, `nest_rings`). Shells and holes are
  wound in opposite directions so nonzero renderers keep the holes
  (an even-odd fidelity check did not catch that; the render did).
- **Simplify floor.** Outlines are simplified to at least 0.75 source
  pixels (`QUANT_PX`), the size of the quantisation noise, so a slope
  traced from pixels comes back straight.
- **Lint.** The last warning was one 0.23 mm stitch before a half-stitch
  lock. Locks are already exempt from `stitch_short`; a short run that
  only reached 4 steps by counting the lock is now exempt too
  (`lint._hammering`).
