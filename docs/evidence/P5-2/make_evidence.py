"""P5-2 evidence: nearest thread the engine's way.

Run from the repo root:  python docs/evidence/P5-2/make_evidence.py
Needs colormath2 (the engine's color library) and the engine's palettes.

1. Agreement with the engine's library: for every palette the engine
   ships, 10 random colors; our nearest thread vs colormath2's
   delta_e_cie1994(thread, color, K_L=2) minimum (lib/threads/palette.py).
2. The P5-1 badge imported with --palette for three thread lines: which
   thread each layer became, delta E94, and a swatch sheet.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from click.testing import CliRunner
from colormath2.color_conversions import convert_color
from colormath2.color_diff import delta_e_cie1994
from colormath2.color_objects import LabColor, sRGBColor
from PIL import Image, ImageDraw

from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery.palettes import list_palettes, read_palette
from cli_anything_inkstitch.embroidery.thread_match import nearest_threads

HERE = Path(__file__).parent
BADGE = HERE.parent / "P5-1" / "make_evidence.py"


def rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def agreement():
    rng = np.random.default_rng(2026)
    total = same = 0
    worst = 0.0
    for name in list_palettes():
        threads = read_palette(name)["threads"]
        t_lab = [convert_color(sRGBColor(*rgb(t["hex"]), is_upscaled=True), LabColor)
                 for t in threads]
        colors = [tuple(int(v) for v in rng.integers(0, 256, 3)) for _ in range(10)]
        for c, (i, de) in zip(colors, nearest_threads(colors, threads)):
            target = convert_color(sRGBColor(*c, is_upscaled=True), LabColor)
            des = [delta_e_cie1994(t, target, K_L=2) for t in t_lab]
            j = int(np.argmin(des))
            total += 1
            same += i == j
            worst = max(worst, abs(de - des[j]))
    return {"palettes": len(list_palettes()), "colors": total,
            "same_thread": same, "max_delta_e_difference": worst}


def main():
    out = {"engine_agreement": agreement()}
    print(out["engine_agreement"])
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        import importlib.util
        spec = importlib.util.spec_from_file_location("p51_evidence", BADGE)
        p51 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(p51)
        (tmp / "badge.svg").write_text(p51.BADGE_SVG, encoding="utf-8")
        subprocess.run(["inkscape", str(tmp / "badge.svg"), "-o",
                        str(tmp / "badge.png"), "-w", "600"],
                       check=True, capture_output=True)
        rows = []
        for pal in ("Madeira Polyneon", "Isacord Polyester", "Brother Embroidery"):
            res = CliRunner().invoke(root, [
                "--json", "document", "import-image", "--project",
                str(tmp / f"{pal}.json"), "--image", str(tmp / "badge.png"),
                "--width-mm", "90", "--palette", pal])
            assert res.exit_code == 0, res.output
            p = json.loads(res.output)
            rows.append({"palette": pal, "collisions": p["collisions"],
                         "layers": [{k: lay[k] for k in
                                     ("source_color", "color", "thread")}
                                    for lay in p["layers"]]})
        out["badge"] = rows
    # swatch sheet: per palette, source | thread for each layer
    sw, gap = 60, 8
    sheet = Image.new("RGB", (3 * (2 * sw + gap) + 4 * gap,
                              len(rows) * (sw + 30) + gap), "white")
    d = ImageDraw.Draw(sheet)
    for r, row in enumerate(rows):
        y = gap + r * (sw + 30)
        d.text((gap, y), row["palette"], fill="black")
        for k, lay in enumerate(row["layers"]):
            x = gap + k * (2 * sw + 2 * gap)
            d.rectangle((x, y + 14, x + sw, y + 14 + sw), fill=lay["source_color"])
            d.rectangle((x + sw, y + 14, x + 2 * sw, y + 14 + sw), fill=lay["color"])
            d.text((x, y + 16 + sw), f"{lay['thread']['number']} "
                   f"dE {lay['thread']['delta_e94']}", fill="black")
    sheet.save(HERE / "badge_swatches.png")
    (HERE / "summary.json").write_text(json.dumps(out, indent=2) + "\n",
                                       encoding="utf-8")
    print(json.dumps(out["badge"], indent=1))


if __name__ == "__main__":
    main()
