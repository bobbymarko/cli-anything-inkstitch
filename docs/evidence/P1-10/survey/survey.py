"""P1-10 survey: stacked-column share per glyph plan (A-Z a-z 0-9).

    python docs/evidence/P1-10/survey/survey.py out.json FONT [FONT ...]

Writes {font, h, ch, ok, share, pair:[column, under, overlap_mm2]} per glyph.
share: the highest share of a column covered by another, crossings excluded
(trace/glyph_columns.py stacked_columns, without its 0.5 mm2 overlap gate, so
the gate can be studied: apply it as pair[2] >= 0.5). Ran on the fonts listed
in README.md; results in stack_*.json beside this file."""
import json, string, sys

from cli_anything_inkstitch.trace import glyph_columns as gc

gc.STACKED_MIN_OVERLAP_MM2 = 1e-9      # measure every overlap; the gate is applied afterwards
out = []
for font in sys.argv[2:]:
    f = gc.static_font(font, None)
    for h in (6.0, 4.0):
        for ch in string.ascii_uppercase + string.ascii_lowercase + string.digits:
            try:
                lt = gc.plan_text(f, ch, h)[0]
            except Exception:  # noqa: BLE001 - a glyph the planner cannot plan
                continue
            w = gc.stacked_columns(lt) if len(lt.columns) > 1 else None
            out.append({"font": font.split("/")[-1], "h": h, "ch": ch, "ok": lt.ok,
                        "share": w["share"] if w else 0.0,
                        "pair": [w["column"], w["under"], w["overlap_mm2"]] if w else None})
json.dump(out, open(sys.argv[1], "w"))
