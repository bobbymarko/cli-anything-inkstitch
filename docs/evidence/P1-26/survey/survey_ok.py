"""Per glyph: ok + reason. python survey_ok.py out.json FONT..."""
import json, string, sys
from cli_anything_inkstitch.trace import glyph_columns as gc
out = []
for font in sys.argv[2:]:
    f = gc.static_font(font, None)
    for h in (6.0, 4.0):
        for ch in string.ascii_uppercase + string.ascii_lowercase + string.digits:
            try:
                lt = gc.plan_text(f, ch, h)[0]
            except Exception as e:
                out.append({"font": font.split("/")[-1], "h": h, "ch": ch, "ok": False, "err": repr(e)[:100]}); continue
            fails = [k for k, v in lt.check.items() if k.endswith("_ok") and v is False] if isinstance(lt.check, dict) else []
            out.append({"font": font.split("/")[-1], "h": h, "ch": ch, "ok": lt.ok,
                        "stacked": lt.check.get("stacked_share"), "err": lt.error, "fails": fails,
                        "ncols": len(lt.columns)})
json.dump(out, open(sys.argv[1], "w"), indent=0)
