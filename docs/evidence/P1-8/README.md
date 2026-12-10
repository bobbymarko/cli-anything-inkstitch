# P1-8 — vtracer 1.0 support (Ruky's choice: port the code, don't pin)

## Problem

vtracer 1.0.0 removed `convert_image_to_svg_py`. A fresh install gets 1.0, so
`tools digitize-lineart` crashed with
`AttributeError: module 'vtracer' has no attribute 'convert_image_to_svg_py'`.
The old code fails `tests/test_lineart.py::TestDigitizeLineartEndToEnd` under
1.0; this was confirmed from a worktree of the pre-change commit.

## Change

`trace/lineart.py trace_to_svg` uses the 1.0 API when it is present:
`vtracer.convert_file(in, out, vtracer.Config(clustering="bw", mode="spline"))`.
Otherwise it falls back to the 0.6 call. The version range is unchanged
(`vtracer>=0.6`), so **no dependency change**: both versions work.

Two 1.0 output differences mattered for our code:

* **Relative path commands with compact numbers** (`c.55,.01`, `-.99,.66-1.98`).
  `svg/geometry.py transform_d` already resolves these to absolute `M/C/Z`
  (checked on the real 1.0 output).
* **No `translate()` on each path.** `build_px_document` already treats a
  missing transform as the identity.

New 1.0 defaults (`optimize=1`, `binary_threshold=128`) are left alone. The input
is already binarized, and `optimize` 0/1/2 traced identically on the test image.

## Measurement (`make_test_image.py`, `trace_variant.py`, `compare_to_ink.py`)

The test image (`test_image.png`) has thick and thin lines, an isolated 2 px
tick, an ellipse, a blob with a hole, an arc, a triangle and small text. Each
version's trace was rasterized two ways:

* **svgelements**, an independent parser;
* **our pipeline**: `build_px_document` + `gate.flatten_path`.

Both were scored by IoU against the source ink. Controls passed: ink vs itself
= 1.0; ink vs itself shifted 3 px = 0.524. The first version of this script
mixed PIL's 0/255 pixel sums with 0/1 counts and reported 2.7 M traced pixels
on a 96 k-pixel image; that was caught by the controls and fixed.

| | IoU vs ink (svgelements) | IoU vs ink (our pipeline) |
|---|---|---|
| vtracer 0.6.15 | 0.7074 | 0.7414 |
| vtracer 1.0.0 | 0.7061 | 0.7417 |
| **0.6 vs 1.0 directly** | 0.9865 | **0.9990: 11 px differ out of ~10.5 k** |

See `trace_overlay_0.6_vs_1.0.png`: black = both, red = 0.6 only, blue = 1.0
only, grey = ink neither traced.

## End to end (`tools digitize-lineart --width-mm 80` on the same image)

| | fills | strokes | routed tops | gate | export `stitches` | engine_check |
|---|---|---|---|---|---|---|
| 0.6.15 | 7 | 12 | 20 | ok | 684 | 0 / 0 |
| 1.0.0 | 7 | 12 | 20 | ok | 684 | 0 / 0 |

The decoded DSTs (711 records, including jumps and trims) differ in **11 records, each by 0.1 mm** (one DST
unit), with identical commands. The digitizing overlays differ in 1 pixel
(`digitize_overlay_0.6_left_1.0_right.png`).

## Pre-existing problem seen along the way (same in both versions)

In the small "Ruky" text (about 6 mm tall at 80 mm width), the R, k and y got
no centerline. The command still reported `gate_ok: true`
(`text_zoom_both_versions.png`). It was not fixed here; it is ROADMAP P1-24.
