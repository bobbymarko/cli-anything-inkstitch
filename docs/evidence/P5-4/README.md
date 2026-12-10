# P5-4 gate: a PNG cap logo goes all the way to DST with lint passing

`run_gate.py` rebuilds everything here. It draws a three-colour cap logo
(mountains, sun, snow caps, a rule and the word SUMMIT) with Inkscape,
exports it as an 800 px transparent PNG, and then uses only the CLI:

1. `document import-image --width-mm 100 --palette "Madeira Polyneon"`
2. `document set-context --cap-style structured --cap-frame standard`
3. `params apply-preset --preset cap` on every element
4. `tools sequence --cap`, `tools optimize-trims`
5. `validate lint`, `artifact gate --engine`
6. `export --format dst`, decode the DST, `preview stitch-sim`

## Result (summary.json)

| Step | Result |
|---|---|
| Import | 3 colour layers, 11 elements; pixel agreement 99.84 % (layer IoU 0.995 / 0.993 / 0.974) |
| Threads | Royal Blue 1843 (ΔE94 3.5), 1955 (ΔE94 0.9), Blanc de Blanc 1804 (ΔE94 4.4) |
| Lint | **ok, 0 warnings, 0 errors** (cap limits 114.3 × 53.3 mm) |
| Gate (engine) | **ok**; 5603 stitches, 8 trims, 0 untrimmed moves, longest stitch 3.09 mm |
| Export | DST, engine check 0 errors / 0 warnings |
| DST decode | 5603 stitches, 2 colour changes, 8 trims, 90.6 × 41.4 mm |

`out/import_preview.png` is source | reduced | traced and `out/summit_sim.png`
is the whole design as sewn. (DST carries no thread colours, so the sim uses
its default palette.) Both were checked by eye on the whole design.

## Control: the same logo as vectors

The same Inkscape source, converted text-to-path and run through the same
presets, lints clean (gate ok, 4783 stitches). The imported design must do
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
