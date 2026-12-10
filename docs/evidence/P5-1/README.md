# P5-1 — `document import-image` (color raster → traced SVG)

`python docs/evidence/P5-1/make_evidence.py` regenerates everything here
(needs Inkscape, used as the independent renderer).

Three inputs with known answers (numbers from the P5-4 tracer with corner sharpening):

| input | background | layers (color, area, shapes) | agreement | control |
|---|---|---|---|---|
| badge.png (Inkscape render, transparent, anti-aliased) | transparent | yellow 2753 mm² ×2, navy 1062 mm² ×5, red 147 mm² ×1 | 99.81 % | 99.92 % |
| badge.jpg (same, JPEG q60) | #feffff | yellow ×2, navy ×5, red ×1 | 99.79 % | 99.90 % |
| ring.jpg (red ring + blue box, JPEG q70) | #fefdfd | red 1570 mm² ×1, blue 510 mm² ×1 | 99.78 % | 99.94 % |

The shape counts are the true ones: yellow = the field plus the A's counter,
navy = the frame plus A, C, M, E. The blue box is 130 × 100 px at 0.2 mm/px
= 520 mm² drawn; 510 mm² is its anti-aliased edge going half to the ring
and half to the white (`tests/test_image_import.py` checks 520 ± 3 %).

*Agreement* is the payload's `fidelity`: traced layers painted back onto the
source grid vs the color-reduced source, pixel by pixel. *Control* checks
that measuring stick: the same SVG rendered by Inkscape, each pixel given
its nearest layer color, vs our rasterizer. The first version of the
rasterizer (PIL polygon fill) bloated a known 10 × 20 px square to 231 px,
because it also paints the outline; it is now an even-odd scanline fill of
pixel centres, and the known square paints exactly 200 px (unit test).

## What went wrong on the way (each is now a test)

- **Median-cut quantizing** split a JPG's white into four near-identical
  whites and averaged the blue box into the red ring (#a23955). Now
  weighted k-means in Lab, then centers closer than ΔE 12 merge.
- **Anti-aliased edges** became their own colors: a pink fringe of 850 px
  around the ring, an off-navy band around the letters (20 specks of
  #3d4d50 traced as their own layer). A cluster that is small, sits where
  two bigger colors meet and is close to their blend is folded into them
  (`edge_mixtures`); a real orange between red and yellow, and a real 4 px
  black rule between yellow and white, are kept (tests).
- **A mode filter** cleaned the edges but rounded a rectangle's corners;
  replaced by a 3 × 3 opening that only folds slivers lying between two
  other colors, which also stopped it blunting star tips by ~3 px.
- **Transparent PNGs**: semi-transparent edge pixels flattened onto white
  made a pink layer round the red ring. Transparency now takes part in the
  blend test as its own "color".
- **vtracer at 1×** joined the outer corners of the pixel staircase: a
  145 px star came back 4 % too big (IoU 0.957). P5-1 first traced a 2–4×
  upscaled mask; P5-4 replaced vtracer entirely (it left stair notches on
  45° slopes that broke cap underlay into hammering stitches). Each colour
  region is now blurred by `smooth_px` (default 1 px) and its 0.5 iso-line
  taken with marching squares, then refit (P5-3). IoU > 0.97 against the
  analytic star (test). `smoothing_off_vs_on.png` is the badge's lettering
  at 4×: left `--smooth-px 0` (faceted), right the default (clean).

Previews: `*_preview.png` are source | color-reduced | traced. The traced
SVGs are kept (`*.svg`). Engine: tests check the engine stitches one color
block per layer, in layer order, and the blue box's stitches lie inside the
box; `--background none` adds exactly one block. `validate lint` passes on
the badge (8 objects).
