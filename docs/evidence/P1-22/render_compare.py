"""Render small_lettering and cap_logo twice: as committed (rung-less satins)
and with every rung-less satin's implied rungs drawn in (differential.py
explicit_rungs). Stitch lines are drawn from the engine's plan, one image per
design, both versions stacked, so the whole design can be judged by eye.

Usage: python docs/evidence/P1-22/render_compare.py
"""
import importlib.util
import shutil
import tempfile
from pathlib import Path

from click.testing import CliRunner
from lxml import etree
from PIL import Image, ImageDraw

from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks, stitch_plan_svg
from cli_anything_inkstitch.cli import root

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("diff", HERE / "differential.py")
diff = importlib.util.module_from_spec(spec)
spec.loader.exec_module(diff)


def plan(fixture, rewrite):
    with tempfile.TemporaryDirectory() as d:
        svg = Path(d) / "d.svg"
        shutil.copy(diff.REF / f"{fixture}.svg", svg)
        if rewrite:
            t = etree.parse(str(svg))
            for eid in rewrite:
                e = t.getroot().find(f".//*[@id='{eid}']")
                e.set("d", diff.explicit_rungs(e.get("d")))
            t.write(str(svg))
        proj = str(Path(d) / "p.json")
        CliRunner().invoke(root, ["--json", "document", "open", "--project", proj, "--svg", str(svg)])
        return extract_stitch_blocks(stitch_plan_svg(proj))


def draw(blocks, box, scale):
    x0, y0, x1, y1 = box
    img = Image.new("RGB", (int((x1 - x0) * scale), int((y1 - y0) * scale)), "white")
    g = ImageDraw.Draw(img)
    for b in blocks["blocks"]:
        for p in b["paths"]:
            g.line([((x - x0) * scale, (y - y0) * scale) for x, y in p], fill=b["color"], width=2)
    return img



CASES = {
    "small_lettering": ["text0_l1_c0", "text0_l1_c1", "text0_l4_c0", "text0_l5_c0", "text0_l7_c0",
                        "text0_l7_c1", "text0_l7_c2", "text0_l8_c0", "text0_l8_c2", "autosatin7195",
                        "text1_l2_c0", "text1_l2_c1", "text1_l3_c0", "text1_l5_c0"],
    "cap_logo": ["text0_l1_c0", "text0_l2_c0"],
}
for fixture, ids in CASES.items():
    a, b = plan(fixture, None), plan(fixture, ids)
    pts = [pt for bl in a["blocks"] for p in bl["paths"] for pt in p]
    box = (min(x for x, _ in pts) - 2, min(y for _, y in pts) - 2,
           max(x for x, _ in pts) + 2, max(y for _, y in pts) + 2)
    scale = 1800 / (box[2] - box[0])
    ia, ib = draw(a, box, scale), draw(b, box, scale)
    out = Image.new("RGB", (ia.width, ia.height * 2 + 20), "#888")
    out.paste(ia, (0, 0))
    out.paste(ib, (0, ia.height + 20))
    out.save(HERE / f"{fixture}_committed_vs_explicit_rungs.png")
    print(fixture, a["total_stitches"], b["total_stitches"])

# Point-by-point: the plans have the same stitch count and path structure;
# report how far any needle penetration moves (document px; 3.7795 px = 1 mm).
import math  # noqa: E402
for fixture, ids in CASES.items():
    a, b = plan(fixture, None), plan(fixture, ids)
    worst, moved = 0.0, 0
    for ba, bb in zip(a["blocks"], b["blocks"]):
        for pa, pb in zip(ba["paths"], bb["paths"]):
            assert len(pa) == len(pb)
            for p, q in zip(pa, pb):
                dist = math.dist(p, q)
                moved += dist > 1e-6
                worst = max(worst, dist)
    print(f"{fixture}: {moved} penetrations move, the farthest by {worst / 3.7795:.3f} mm")

# The dangling rung of the "6" (text1_l6_c0 subpath 7, midpoint = the engine's
# warning point). Whole design as built vs rung removed vs rung extended 1.3x
# about its midpoint so it clearly crosses both rails.
def plan_with(fixture, eid, d_new):
    with tempfile.TemporaryDirectory() as d:
        svg = Path(d) / "d.svg"
        shutil.copy(diff.REF / f"{fixture}.svg", svg)
        t = etree.parse(str(svg))
        t.getroot().find(f".//*[@id='{eid}']").set("d", d_new)
        t.write(str(svg))
        proj = str(Path(d) / "p.json")
        CliRunner().invoke(root, ["--json", "document", "open", "--project", proj, "--svg", str(svg)])
        return extract_stitch_blocks(stitch_plan_svg(proj))


def worst_move(a, b):
    if [len(p) for bl in a["blocks"] for p in bl["paths"]] != \
            [len(p) for bl in b["blocks"] for p in bl["paths"]]:
        return None
    return max(math.dist(p, q) for ba, bb in zip(a["blocks"], b["blocks"])
               for pa, pb in zip(ba["paths"], bb["paths"]) for p, q in zip(pa, pb)) / 3.7795


fx, eid = "small_lettering", "text1_l6_c0"
subs = diff.subpaths(diff.original_d(fx, eid))
(p, q) = diff.poly(subs[7])
mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
longer = diff.fmt([(mx + (p[0] - mx) * 1.3, my + (p[1] - my) * 1.3),
                   (mx + (q[0] - mx) * 1.3, my + (q[1] - my) * 1.3)])
base = plan(fx, None)
removed = plan_with(fx, eid, " ".join(s for i, s in enumerate(subs) if i != 7))
extended = plan_with(fx, eid, " ".join(longer if i == 7 else s for i, s in enumerate(subs)))
for name, other in [("rung 7 removed", removed), ("rung 7 extended 1.3x", extended)]:
    w = worst_move(base, other)
    print(f"{fx}/{eid} as built vs {name}: stitches {base['total_stitches']} vs "
          f"{other['total_stitches']}, " + ("structure differs" if w is None else f"farthest move {w:.3f} mm"))
