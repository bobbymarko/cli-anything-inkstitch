"""P5-3 evidence: specks merged, nodes cut.

Run from the repo root:  python docs/evidence/P5-3/make_evidence.py
Needs Inkscape (P5-1's badge input) and the Ink/Stitch binary (the
engine's own Small Fill check is the control for "too small to stitch").
"""

from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

from click.testing import CliRunner
from PIL import Image
from shapely.geometry import Polygon

from cli_anything_inkstitch.artifact.design_model import split_subpaths
from cli_anything_inkstitch.artifact.gate import flatten_path
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.trace import image_import as ii

HERE = Path(__file__).parent
REPO = HERE.parent.parent.parent


def _load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def cli(*a):
    res = CliRunner().invoke(root, ["--json", *a])
    assert res.exit_code == 0, res.output
    return json.loads(res.output)


def rings(tree):
    out = []
    for p in tree.getroot().iter(f"{{{ii.SVG_NS}}}path"):
        for sub in split_subpaths(p.get("d")):
            out.append(Polygon(flatten_path(sub, per_curve=24)).exterior)
    return out


def main():
    sys.path.insert(0, str(REPO / "tests"))
    tests = _load(REPO / "tests" / "test_image_import.py", "t_ii")
    p51 = _load(HERE.parent / "P5-1" / "make_evidence.py", "p51")
    out = {}
    with tempfile.TemporaryDirectory() as t:
        tmp = Path(t)
        # 1. specks: engine Small Fill warnings with the merge off vs on
        png = tmp / "specks.png"
        tests._specks_png(png)
        runs = {}
        for label, extra in (("off", ["--min-area-mm2", "0", "--min-width-mm", "0"]),
                             ("on", [])):
            proj = tmp / f"s_{label}.json"
            imp = cli("document", "import-image", "--project", str(proj),
                      "--image", str(png), "--width-mm", "100",
                      "--preview", str(HERE / f"specks_{label}_preview.png"), *extra)
            run = cli("validate", "run", "--project", str(proj))
            runs[label] = {
                "shapes": sum(len(x["elements"]) for x in imp["layers"]),
                "layers": [x["color"] for x in imp["layers"]],
                "specks": imp["specks"]["by_color"],
                "engine_small_fill": sum(1 for w in run["warnings"]
                                         if w.get("name") == "Small Fill"),
            }
        out["specks"] = runs
        # 2. nodes: the P5-1 inputs, simplify off vs 0.1 mm
        p51.make_inputs(tmp)
        rows = {}
        for name, width in (("badge.png", 90), ("badge.jpg", 90), ("ring.jpg", 80)):
            raw, _k, _r = ii.import_image(tmp / name, colors=6, width_mm=width,
                                          overlap_mm=0.3, simplify_mm=0)
            simp, _k, r = ii.import_image(tmp / name, colors=6, width_mm=width,
                                          overlap_mm=0.3)
            worst = max(a.hausdorff_distance(b) for a, b in
                        zip(rings(raw), rings(simp))) / ii.PX_PER_MM
            rows[name] = dict(r.nodes, max_shift_mm=round(worst, 3))
            if name == "badge.png":
                for tag, tree in (("raw", raw), ("simplified", simp)):
                    svg = tmp / f"{tag}.svg"
                    tree.write(str(svg))
                    subprocess.run(["inkscape", str(svg), "-o", str(tmp / f"{tag}.png"),
                                    "-w", "2400", "-b", "white"],
                                   check=True, capture_output=True)
                crops = [Image.open(tmp / f"{tag}.png").crop((600, 920, 1320, 1280))
                         for tag in ("raw", "simplified")]
                sheet = Image.new("RGB", (1450, 360), (128, 128, 128))
                for k, c in enumerate(crops):
                    sheet.paste(c, (k * 730, 0))
                sheet.save(HERE / "simplify_off_vs_on.png")
        out["nodes"] = rows
    (HERE / "summary.json").write_text(json.dumps(out, indent=2) + "\n",
                                       encoding="utf-8")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
