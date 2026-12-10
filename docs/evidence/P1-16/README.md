# P1-16 — `export zip --png-realistic` asked for the wrong picture

## Engine reader

`lib/extensions/zip.py`:
* `Zip.__init__` declares `--format-png-realistic` (dest `png_realistic`), plus `--x-spacing` and `--y-spacing` (mm, both default 100).
* `generate_output_files` writes `<base>_realistic.png` through `render_stitch_plan(realistic=True)`, then `png_simple.generate_png`, which runs Inkscape.
* `--format-png` is a different option: pyembroidery's PNG writer, one of the `pystitch.supported_formats()` loop entries.

## What the old mapping produced (round_patch, engine run directly)

| flag sent | archive | picture |
|---|---|---|
| `--format-png=true` (old) | `embroidery.png`, 12 KB, 752² px | flat 1-px lines on a transparent background |
| `--format-png-realistic=true` (new) | `embroidery_realistic.png`, 629 KB, 887² px | the engine's realistic thread render |

`old_vs_new_png.png` shows the two side by side. On the left, the transparent background shows as black.

## Inkscape

Without `inkscape` on PATH the engine exits 1 with `inkex.command.CommandNotFound`. That line comes at the end of a long traceback, and `BinaryError` cuts its message off at 500 characters, so the cause would not appear. The command now raises a `UserError` that names Inkscape. To verify, Inkscape 1.2.2 was installed here (apt). It was not added as a project dependency.

## Tests (`tests/test_export_zip_png.py`, 9 tests)

* The archive check refuses a plain `embroidery.png` when the realistic render was requested, which is exactly the old silent result.
* Argument mapping (engine faked): `format-png-realistic=true`, no `format-png`, and spacing defaults of 100/100. Custom spacing is passed through.
* A missing Inkscape gives a named error; other engine failures are unchanged.
* Real engine, differential: `--x-repeats 2` at 30 mm vs 60 mm spacing → the DST width grows by 30 mm (±0.5).
* Real engine + Inkscape: the archive holds `*_realistic.png` and no other PNG.

On the old code, 7 of the 9 fail.

## Stitch output

Single-file export is untouched. `python tools/reference_designs.py render --out docs/evidence/P1-16/after`: every plan CSV is byte-identical to `docs/evidence/baseline/`, as expected (cap_logo, round_patch, small_lettering, tight_curves, wide_shape all identical).

## Defaults changed

`--y-spacing-mm` now defaults to 100 (it was 0). This has no effect today, because there is no `--y-repeats` (P1-25), but it matches the engine. `--x-spacing-mm` is new; the engine already used 100 when it was absent, so default behaviour is unchanged.
