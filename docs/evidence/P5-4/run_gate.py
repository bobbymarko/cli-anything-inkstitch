"""P5-4 gate: a PNG cap logo goes all the way to DST with lint passing.

Run from the repo root:  python docs/evidence/P5-4/run_gate.py
Needs Inkscape (to draw the stand-in client PNG) and the Ink/Stitch binary.

The input is what a customer sends: a flat-color PNG with a transparent
background, anti-aliased, at screen resolution (800 px wide). Its source
SVG is kept beside it so the result can be judged against the true art.

Steps (skills/cap-digitizing/SKILL.md workflow, with P5-1..P5-3 in front):
  document import-image   --width-mm 100 --palette "Madeira Polyneon"
  document set-context    --cap-style structured --cap-frame standard
  params apply-preset     --preset cap            (every element)
  tools sequence --cap ; tools optimize-trims
  validate lint           (must be ok: the gate)
  artifact gate --engine  (reported)
  export file --format dst ; validate decode ; preview stitch-sim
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

LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" width="800" height="380" viewBox="0 0 800 380">
<circle cx="520" cy="120" r="85" fill="#f08a24"/>
<polygon points="60,250 230,70 320,165 400,95 560,250" fill="#1f3a68"/>
<polygon points="230,70 268,110 245,102 228,118 212,100 196,108" fill="#ffffff"/>
<polygon points="400,95 440,130 420,124 402,138 386,124 372,126" fill="#ffffff"/>
<rect x="40" y="262" width="720" height="14" fill="#1f3a68"/>
<text x="400" y="365" font-family="DejaVu Sans" font-weight="bold" font-size="92"
      text-anchor="middle" fill="#1f3a68" letter-spacing="12">SUMMIT</text>
</svg>"""


def cli(*a, ok=True):
    res = CliRunner().invoke(root, ["--json", *a])
    if ok and res.exit_code != 0:
        sys.exit(f"FAILED: {' '.join(a)}\n{res.output}")
    try:
        return json.loads(res.output)
    except json.JSONDecodeError:
        return {"exit_code": res.exit_code, "output": res.output}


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
              "--width-mm", "100", "--palette", "Madeira Polyneon",
              "--preview", str(OUT / "import_preview.png"))
    summary["import"] = {k: imp[k] for k in ("background", "layers", "fidelity",
                                             "specks", "nodes", "collisions")}
    cli("document", "set-context", "--project", str(proj),
        "--cap-style", "structured", "--cap-frame", "standard")
    ids = [e for layer in imp["layers"] for e in layer["elements"]]
    for i in ids:
        cli("params", "apply-preset", "--project", str(proj), "--id", i,
            "--preset", "cap")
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
