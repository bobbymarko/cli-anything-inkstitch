"""P1-6b evidence: list the mined engine clamps, and show the engine really
applies them (a value past the bound stitches like the bound).

    python docs/evidence/P1-6b/measure_clamps.py > docs/evidence/P1-6b/measurements.txt
"""
import json
import pathlib
import sys
import tempfile

from lxml import etree

from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks, stitch_plan_svg
from cli_anything_inkstitch.project import ProjectFile
from cli_anything_inkstitch.schema.extract import extract_schema
from cli_anything_inkstitch.svg.document import sha256_of

ROOT = pathlib.Path(__file__).resolve().parents[3]
schema = extract_schema(ROOT / "inkstitch")

print("## Mined engine clamps (schema/extract.py _engine_clamps)\n")
print("| param | engine_min | engine_max | reader |")
print("|---|---|---|---|")
seen = set()
for st in schema["stitch_types"].values():
    for name, spec in sorted(st["params"].items()):
        src = spec.get("engine_clamp_source")
        if src and (name, src) not in seen:
            seen.add((name, src))
            print(f"| {name} | {spec.get('engine_min', '')} | {spec.get('engine_max', '')} | {src} |")

SVG = """<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"
 width="40mm" height="40mm" viewBox="0 0 40 40">
 <path id="e" d="M5,5 L35,5 L35,35 L5,35 Z" fill="#ff0000" inkstitch:fill_method="tatami_fill" {a}/>
</svg>"""


def stitches(attr, value):
    with tempfile.TemporaryDirectory() as d:
        svg = pathlib.Path(d) / "d.svg"
        svg.write_text(SVG.format(a=f'inkstitch:{attr}="{value}"'))
        proj, _ = ProjectFile.load_or_create(str(pathlib.Path(d) / "d.inkstitch-cli.json"))
        proj.svg_path, proj.svg_sha256 = str(svg), sha256_of(svg)
        proj.save()
        plan = extract_stitch_blocks(stitch_plan_svg(str(pathlib.Path(d) / "d.inkstitch-cli.json")))
        xs = [pt[0] for b in plan["blocks"] for path in b["paths"] for pt in path]
        return plan["total_stitches"], round(max(xs) - min(xs), 3), json.dumps(plan)


print("\n## Engine behaviour at the bound (30x30 mm tatami square)\n")
print("| attr | value | stitches | x extent (mm) | same plan as bound? |")
print("|---|---|---|---|---|")
for attr, vals, bound in (("row_spacing_mm", ["-1", "0", "0.05", "0.1", "0.25"], "0.1"),
                          ("pull_compensation_mm", ["-0.5", "0", "0.5"], "0"),
                          ("max_stitch_length_mm", ["-3", "0.1", "4"], "0.1")):
    ref = stitches(attr, bound)[2]
    for v in vals:
        n, w, h = stitches(attr, v)
        print(f"| {attr} | {v} | {n} | {w} | {'yes' if h == ref else 'no'} |")
    sys.stdout.flush()
