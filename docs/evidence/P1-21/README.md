# P1-21 — usual ranges reviewed

The plain `min`/`max` in `schema/bootstrap.py` only warn ("double-check").
Each was compared with `skills/embroidery-digitization/SKILL.md`. Where the
skill has no number, the engine's output was measured (`measure.py` →
`measure.json`: stitch count and stitch-length percentiles per value).

**Controls first.** An unset fill sews 4.0 mm stitches and an unset running
line about 2.5 mm, the engine defaults. The first run declared
`inkstitch_svg_version` 3 and the "default" control measured 3.0 mm: the
engine's `lib/update.py _update_to_four` stamps `max_stitch_length_mm=3` on
older documents. That was caught and fixed before any number below was used.

| Param (type) | Old | New | Why |
|---|---|---|---|
| `max_stitch_length_mm` (fill) | 0.1–10 | 1.5–7.0 | 30 mm square: 4 mm → 1531 stitches, 1.5 → 3571, 1 → 5131, 0.1 → 24388. Over 7 mm is a loose float. |
| `row_spacing_mm` (fill) | 0.05–5 | 0.2–0.6 | Skill: heavy 0.20–0.25 … light 0.4–0.6. 0.15 → 1.6× the stitches of 0.25. |
| `staggers` (fill, legacy fill) | 1–20 | 3–8 | Skill: default 4, 5–8 for dense fabric, 2–3 "almost never useful". |
| `running_stitch_length_mm` (running) | 0.1–10 | 0.8–5.0 | Skill beans lettering at ~0.9. 0.5 → 3.3× stitches. On a 5 mm-radius curve the engine caps stitches at 2.8 mm whatever is set; only straight runs get long. |
| `repeats` (running, bean, zigzag) | 1–20 | 1–4 | Each pass re-enters the same holes. No sew-out behind the 4. |
| `bean_stitch_repeats` | 0/1–20 | 0/1–2 | 1 = skill's 3-pass bean, 2 = 5 threads per hole. |
| `zigzag_spacing_mm` (satin) | 0.1–5 | 0.3–0.6 | Skill: <0.3 builds up, >0.6 gaps. 4 mm column: 0.4 → 109, 0.1 → 409. |
| `zigzag_spacing_mm` (zigzag stroke) | 0.1–5 | 0.3–5.0 | Same build-up floor; open decorative zigzags are normal, so no 0.6 cap. |
| `pull_compensation_mm` (satin) | −10–10 | 0–1.0 | Skill fabric table 0–0.6 (towel 0.5+), plus 0.1–0.2 for wide satins. Negative is legal but not a skill starting point. |
| `fill_coverage` (cross) | 0.1–1.0 | none | Wrong unit: the engine reads an int percent, default 50. |
| ripple `line_count`, `exponent`, `skip_*` | — | unchanged | Marked UNREVIEWED: no skill numbers, not measured (P1-32). |

None of the five reference designs gets a new `unusual_param_value` warning.
No stitch output changes (warnings only).

Found along the way (P1-32): the bootstrap's hand-written defaults
(`running_stitch_length_mm` 1.5 vs engine 2.5, fill `max_stitch_length_mm`
3.0 vs 4.0) and `fill_coverage` type are wrong.
