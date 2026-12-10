# P5-3 — simplify nodes, remove specks below stitchable size

`python docs/evidence/P5-3/make_evidence.py` regenerates this (needs
Inkscape and the Ink/Stitch binary).

## Specks

"Too small to stitch" is the engine's call, not ours: a fill under 20 px²
(1.40 mm²) raises its Small Fill warning — it cannot fill it and sews a
running stitch round the outline instead (lib/elements/fill_stitch.py,
SmallShapeWarning). A region thinner everywhere than the narrowest satin
the gate accepts (0.5 mm, artifact/gate.py SATIN_MIN_WIDTH_MM) cannot be
filled either. `merge_specks` gives every such region — of any color,
background and transparency included — the color most of its border has,
so specks on fabric vanish and pinholes in a fill close.

Known-answer input (`specks.png`, 0.2 mm/px at 100 mm; see
`tests/test_image_import.py _specks_png`): 8 red dots of ~0.8 mm², 3 white
pinholes in a red square, a 0.4 mm red hairline, a 1 × 1 mm blue square
(all specks); a 5 × 5 mm red square and a 2 × 2 mm blue square (keep).

| | shapes | engine Small Fill warnings |
|---|---|---|
| merge off (`--min-area-mm2 0 --min-width-mm 0`) | 13 | 9 (the 8 dots + the 1 mm square) |
| merge on (default) | 3 | 0 |

The kept 2 × 2 mm blue square (3.8 mm² after the median filter) gets no
warning, so the threshold sits where the engine's does. The hairline is not
an engine warning (11.9 mm²); it is removed for width.
`specks_off_preview.png` / `specks_on_preview.png`: source | reduced | traced.

Also: the P5-1 rule that folded colors covering < 0.2 % of the image into
their nearest color is off by default now. It judged by share of the image,
not size: it turned the 2 × 2 mm blue square red.

## Nodes

Each traced outline is flattened and refit with svg/curvefit.py (corners
kept as corners, error bounded both ways) within FIT_TOL_MM, 0.05 mm, or
0.75 source pixels if that is larger (`QUANT_PX`, added in P5-4: below
that the refit keeps the pixel quantisation noise, and stair notches on
45° slopes made cap underlay hammer). Numbers after the P5-4 tracer (with corner sharpening):

| input | anchors before | after | largest outline shift |
|---|---|---|---|
| badge.png | 8566 | 198 | 0.112 mm |
| badge.jpg | 8583 | 199 | 0.114 mm |
| ring.jpg | 1971 | 30 | 0.149 mm |

("Before" is the raw marching-squares polygon, one vertex per pixel edge.
The shift is under one source pixel: 0.17 mm for the badge, 0.2 mm for
the ring.) At P5-3 time, with vtracer, the badge went 1200 → 474 at
0.05 mm; 0.1 mm bowed straight lettering edges visibly in a 4× render.
`simplify_off_vs_on.png`: badge lettering at 4×, before | after.
