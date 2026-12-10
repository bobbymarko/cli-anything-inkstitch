# P3-6 — cap-digitizing skill, workflow run end to end

The workflow in `skills/cap-digitizing/SKILL.md` run on `cap_logo`
(structured cap, standard frame, bill gap 12 mm):

* `--preset cap`: `logo_fill` (tatami) got `cap-structured-fill`,
  `logo_border` `cap-structured-satin`; the 7 letter columns got
  `cap-small-text-satin`.
* `tools sequence --cap`: C A P S → A C P S (2 moved, no trims changed: each
  letter but the last already ended in a trim). `optimize-trims` kept all 3.
* `validate lint`: ok, no findings; the 50 × 50 mm plan fits 53.3 × 114.3 mm.
* DST decode: 5539 stitches (4874 before the presets), 3 trims, 2 colour
  changes, longest thread 3.62 mm.
* `cap_logo_cap_workflow_sim.png`: the whole design. The crossed 45/-45 fill
  underlay and the border's zigzag underlay show; no stray travel.

Found on the way: `--preset cap` refused the tatami fill, because `classify`
reports 3.3.0's `fill_method="tatami_fill"` and the lookup only knew
`auto_fill`. It now maps every name the engine sews as the default fill
(`schema/probe.py fill_method_aliases`).
