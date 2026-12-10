"""P6-2 evidence: font_fit.estimate_mm against the engine on shipped fonts.

Sample (each font takes ~15 s of engine time): every font whose font.json
has no horiz_adv_x_default (advances come from the SVG), plus every 10th
other font. For each, Batch Lettering sews five names
at 100 % and the decoded DST width is compared with the estimate. Writes
estimate_vs_engine.json beside this script. Needs the Ink/Stitch binary.

    python docs/evidence/P6-2/measure_estimate.py
"""
import json
import sys
from pathlib import Path

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.embroidery import batch as bl
from cli_anything_inkstitch.embroidery import font_fit as ff

NAMES = ["BO", "Jo Ann", "McKenzie", "ALEXANDER", "Christopher"]


def main():
    b = discover()
    b = getattr(b, "path", b)
    rows = []
    cat = ff.catalog(b)
    svg = [m for m in cat if m.get("horiz_adv_x_default") is None]
    table = [m for m in cat if m.get("horiz_adv_x_default") is not None][::10]
    for m in svg + table:
        texts = [n for n in NAMES if not ff.missing_glyphs(m, n)]
        if not texts:
            continue
        try:
            res = bl.run_engine(b, texts, m["name"], 100, ["dst"], "left", "off")
        except Exception as e:  # noqa: BLE001 - record and go on
            rows.append({"font": m["_id"], "error": str(e)[:200]})
            continue
        for i, n in enumerate(texts):
            if i not in res:
                continue
            eng = bl.extents_mm(res[i]["dst"], "dst")["width_mm"]
            est = ff.estimate_mm(m, n)[0]
            rows.append({"font": m["_id"], "name": n, "engine_mm": round(eng, 1),
                         "estimate_mm": round(est, 1), "diff_mm": round(est - eng, 1),
                         "advance_source": "horiz_adv_x_default" if m.get("horiz_adv_x_default")
                         is not None else "svg_or_table"})
        print(m["_id"], file=sys.stderr)
    out = Path(__file__).with_name("estimate_vs_engine.json")
    out.write_text(json.dumps(rows, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
