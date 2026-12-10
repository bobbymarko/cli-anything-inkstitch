"""P5-4 gate: a PNG cap logo goes all the way to DST with lint passing.

Run from the repo root:  python docs/evidence/P5-4/run_gate.py
Needs Inkscape (to draw the stand-in client PNG) and the Ink/Stitch binary.

The input is what a customer sends: a flat-color PNG with a transparent
background, anti-aliased, at screen resolution (800 px wide). Its source
SVG is kept beside it so the result can be judged against the true art.

Steps (skills/cap-digitizing/SKILL.md workflow, with P5-1..P5-3 in front):
  document import-image   --width-mm 85 --palette "Madeira Polyneon"
  document set-context    --cap-style structured --cap-frame standard
  tools shapes-to-satin   --fabric cap   (lettering and the rule become satin
                          columns; shapes too wide for satin stay fills)
  params apply-preset     --preset cap   (the fills)
  params set --angle      (a different fill angle per adjacent colour)
  tools sequence --cap ; tools optimize-trims
  validate lint           (must be ok: the gate)
  artifact gate --engine  (reported)
  export file --format dst ; validate decode ; preview stitch-sim
  preview generate --render-mode realistic-300 (how the thread will look)
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from click.testing import CliRunner

from cli_anything_inkstitch.cli import root

HERE = Path(__file__).parent
OUT = HERE / "out"

LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="580" height="380" viewBox="95 0 580 380">
<circle cx="572" cy="120" r="85" fill="#f08a24"/>
<polygon points="112,250 282,70 372,165 452,95 612,250" fill="#1f3a68"/>
<polygon points="282,70 320,110 297,102 280,118 264,100 248,108" fill="#ffffff"/>
<polygon points="452,95 492,130 472,124 454,138 438,124 424,126" fill="#ffffff"/>
<rect x="112" y="262" width="545" height="14" fill="#1f3a68"/>
<text x="384.5" y="365" font-family="DejaVu Sans" font-weight="bold" font-size="92"
      text-anchor="middle" fill="#1f3a68" letter-spacing="22">SUMMIT</text>
</svg>"""


def cli(*a, ok=True):
    res = CliRunner().invoke(root, ["--json", *a])
    if ok and res.exit_code != 0:
        sys.exit(f"FAILED: {' '.join(a)}\n{res.output}")
    try:
        return json.loads(res.output)
    except json.JSONDecodeError:
        return {"exit_code": res.exit_code, "output": res.output}


def save_plan_png(render_svg: Path, out_png: Path):
    """The realistic render is a PNG embedded in the preview SVG, placed beside
    the page (lib/extensions/stitch_plan_preview.py StitchPlanPreview.translate), so rasterizing the page
    shows only the design layers.  Take the embedded image itself."""
    import base64
    import io

    from lxml import etree
    from PIL import Image
    root_el = etree.parse(str(render_svg)).getroot()
    img = root_el.find(".//{http://www.w3.org/2000/svg}image[@id='__inkstitch_stitch_plan__']")
    data = img.get("{http://www.w3.org/1999/xlink}href").split(",", 1)[1]
    im = Image.open(io.BytesIO(base64.b64decode(data))).convert("RGBA")
    bg = Image.new("RGB", im.size, "white")
    bg.paste(im, mask=im.split()[-1])
    bg.save(out_png)


def main():
    OUT.mkdir(exist_ok=True)
    svg = OUT / "summit_source.svg"
    png = OUT / "summit.png"
    svg.write_text(LOGO_SVG, encoding="utf-8")
    subprocess.run(["inkscape", str(svg), "-o", str(png), "-w", "800"],
                   check=True, capture_output=True)
    proj = (OUT / "summit.json").resolve()
    for stale in (proj, proj.with_suffix(".svg")):
        if stale.exists():
            stale.unlink()
    summary = {}

    imp = cli("document", "import-image", "--project", str(proj), "--image", str(png),
              "--width-mm", "85", "--palette", "Madeira Polyneon",
              "--sew-first", "#f08a24",          # the sun is behind the mountain
              "--preview", str(OUT / "import_preview.png"))
    summary["import"] = {k: imp[k] for k in ("background", "layers", "fidelity",
                                             "specks", "nodes", "collisions")}
    cli("document", "set-context", "--project", str(proj),
        "--cap-style", "structured", "--cap-frame", "standard")
    # Lettering and the rule are narrow strokes: satin columns sew them crisper
    # than tatami.  The mountain, the sun and the snow caps stay fills (the
    # planner can't cover them, or they are too wide and uneven for satin).
    sts = cli("tools", "shapes-to-satin", "--project", str(proj), "--fabric", "cap")
    summary["shapes_to_satin"] = [{k: s.get(k) for k in ("shape", "stitch", "columns",
                                                         "column_widths_mm", "wide_as_fill")}
                                  for s in sts["shapes"]]
    fills = {s["shape"]: s["thread"] for s in sts["shapes"] if s["stitch"] == "fill"}
    # One fill angle per colour so light catches adjacent shapes differently:
    # never +-45 (the cap preset's underlay angles, skills/cap-digitizing
    # SKILL.md) or 90 (parallel to the cap's centre seam), and adjacent
    # colours at least 45 degrees apart.
    by_thread = {"Royal Blue": "15", "Honeydew": "-60", "Blanc de Blanc": "60"}
    angle_of = {layer["color"]: by_thread[layer["thread"]["name"]] for layer in imp["layers"]}
    summary["fill_angles"] = {}
    for i, thread in fills.items():
        cli("params", "apply-preset", "--project", str(proj), "--id", i, "--preset", "cap")
        cli("params", "set", "--project", str(proj), "--id", i, f"--angle={angle_of[thread]}")
        summary["fill_angles"][i] = angle_of[thread]
    summary["sequence"] = cli("tools", "sequence", "--project", str(proj), "--cap")
    summary["trims"] = cli("tools", "optimize-trims", "--project", str(proj))
    lint = cli("validate", "lint", "--project", str(proj), ok=False)
    summary["lint"] = lint
    summary["gate"] = cli("artifact", "gate", "--project", str(proj), "--engine",
                          ok=False)
    dst = (OUT / "summit.dst").resolve()
    summary["export"] = cli("export", "file", "--project", str(proj),
                            "--format", "dst", "--out", str(dst))
    summary["decode"] = cli("validate", "decode", str(dst))
    cli("preview", "stitch-sim", "--dst", str(dst), "--out", str(OUT / "summit_sim.png"))
    render_svg = OUT / "summit_render.svg"
    cli("preview", "generate", "--project", str(proj), "--out", str(render_svg),
        "--render-mode", "realistic-300")
    save_plan_png(render_svg, OUT / "summit_render.png")
    render_svg.unlink()
    (HERE / "summary.json").write_text(json.dumps(summary, indent=2, default=str) + "\n",
                                       encoding="utf-8")
    print(json.dumps({"lint_ok": lint.get("ok"), "lint": lint.get("errors"),
                      "warnings": lint.get("warnings"),
                      "gate": {k: summary["gate"].get(k) for k in ("ok", "counts")},
                      "decode": {k: summary["decode"].get(k) for k in
                                 ("stitches", "colors", "color_changes", "trims",
                                  "jumps", "extent_mm")}}, indent=1, default=str))


if __name__ == "__main__":
    main()
