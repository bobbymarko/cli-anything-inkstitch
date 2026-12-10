"""P1-22: is each reference-design engine warning a real defect?

For every warned element, rewrite it into the form the warning asks for and
render both versions with the engine. When the warning is only a style hint,
the plans are identical; when it points to a real problem, they differ.

  * "Satin has no rungs": add explicit rungs at the paired rail nodes, which
    is what the engine itself does for a rung-less satin
    (lib/elements/satin_column.py SatinColumn._synthesize_rungs).
  * "Rail is a closed path" (any 'Z', validation_warnings): replace each 'Z'
    with an explicit line back to the subpath's first point.
  * "Rung doesn't intersect rails": handled in render_compare.py (rung
    removed / extended to cross, whole design).
  * "Satin has exactly two rungs": the engine guesses the two longest
    subpaths are the rails (SatinColumn.rail_indices); checked directly.

The control: the same rewrite with one rung moved must change the plan
(otherwise "identical" would prove nothing).

Usage: python docs/evidence/P1-22/differential.py > docs/evidence/P1-22/differential.txt
"""
import hashlib
import json
import math
import re
import shutil
import sys
import tempfile
from pathlib import Path

import shapely.geometry as sg
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.artifact.design_model import extract_stitch_blocks, stitch_plan_svg
from cli_anything_inkstitch.artifact.gate import flatten_path
from cli_anything_inkstitch.cli import root

REF = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "reference"


def subpaths(d):
    return [s for s in re.split(r"(?=[Mm])", d.strip()) if s.strip()]


def poly(s):
    return flatten_path(s)


def fmt(pts):
    return "M " + " L ".join(f"{x:.3f},{y:.3f}" for x, y in pts)


def plan_hash(fixture, elem_id, new_d=None):
    with tempfile.TemporaryDirectory() as d:
        svg = Path(d) / "d.svg"
        shutil.copy(REF / f"{fixture}.svg", svg)
        if new_d is not None:
            t = etree.parse(str(svg))
            t.getroot().find(f".//*[@id='{elem_id}']").set("d", new_d)
            t.write(str(svg))
        proj = str(Path(d) / "p.json")
        r = CliRunner().invoke(root, ["--json", "document", "open", "--project", proj, "--svg", str(svg)])
        assert r.exit_code == 0, r.output
        blocks = extract_stitch_blocks(stitch_plan_svg(proj, ids=[elem_id]))
        assert blocks["total_stitches"] > 0
        return hashlib.sha256(json.dumps(blocks["blocks"]).encode()).hexdigest()[:12], blocks["total_stitches"]


def original_d(fixture, elem_id):
    t = etree.parse(str(REF / f"{fixture}.svg"))
    return t.getroot().find(f".//*[@id='{elem_id}']").get("d")


def explicit_rungs(d, shift=0.0):
    """Rung-less satin -> same satin with the engine's implied rungs drawn in."""
    a, b = [poly(s) for s in subpaths(d)]
    assert len(a) == len(b), "unequal points: the engine would warn differently"
    if math.dist(a[0], b[0]) > math.dist(a[0], b[-1]):
        b = b[::-1]
    pairs = list(zip(a, b))[1:-1] if len(a) > 2 else \
        [(sg.LineString(a).interpolate(0.2).coords[0], sg.LineString(b).interpolate(0.2).coords[0])]
    rungs = []
    for k, (p, q) in enumerate(pairs):
        if shift and k == 0:     # control: slide the first rung along rail b
            line_b = sg.LineString(b)
            q = line_b.interpolate(line_b.project(sg.Point(q)) + shift).coords[0]
        mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
        rungs.append([(mx + (p[0] - mx) * 1.1, my + (p[1] - my) * 1.1),
                      (mx + (q[0] - mx) * 1.1, my + (q[1] - my) * 1.1)])
    return " ".join(subpaths(d)) + " " + " ".join(fmt(r) for r in rungs)


def unclose(d):
    out = []
    for s in subpaths(d):
        if re.search(r"[Zz]\s*$", s):
            first = poly(s)[0]
            s = re.sub(r"[Zz]\s*$", f" L {first[0]:.3f},{first[1]:.3f}", s)
        out.append(s)
    return " ".join(out)


def split_rails_rungs(d):
    subs = subpaths(d)
    lines = [sg.LineString(poly(s)) for s in subs]
    longest = sorted(range(len(subs)), key=lambda i: lines[i].length, reverse=True)[:2]
    return subs, lines, longest


def drop_dangling(d):
    subs, lines, rails = split_rails_rungs(d)
    keep, dropped = [], []
    for i, s in enumerate(subs):
        if i in rails or all(lines[i].intersects(lines[r]) for r in rails):
            keep.append(s)
        else:
            dropped.append(i)
    return " ".join(keep), dropped


def main():
    out = []

    def row(label, a, b, expect_same=True):
        same = a[0] == b[0]
        out.append(f"{label:58s} {a[0]} ({a[1]:4d})  {b[0]} ({b[1]:4d})  "
                   f"{'IDENTICAL' if same else 'DIFFERENT'}"
                   f"{'' if expect_same is None or same == expect_same else '   <-- unexpected'}")

    norung = {"cap_logo": ["text0_l1_c0", "text0_l2_c0"],
              "small_lettering": ["text0_l1_c0", "text0_l1_c1", "text0_l4_c0", "text0_l5_c0",
                                  "text0_l7_c0", "text0_l7_c1", "text0_l7_c2", "text0_l8_c0",
                                  "text0_l8_c2", "autosatin7195", "text1_l2_c0", "text1_l2_c1",
                                  "text1_l3_c0", "text1_l5_c0"]}
    out.append("== Satin has no rungs: original vs engine-implied rungs drawn in (element rendered ALONE)")
    out.append("   Rendered alone, some differ only in the opening tie-in (first ~5 stitches; the")
    out.append("   endings match). In the whole design both forms are identical to <0.001 mm:")
    out.append("   see render_compare.txt. So these rows are informative, not a verdict.")
    for fx, ids in norung.items():
        for i in ids:
            d = original_d(fx, i)
            row(f"{fx}/{i}", plan_hash(fx, i), plan_hash(fx, i, explicit_rungs(d)), expect_same=None)
    fx, i = "small_lettering", "text0_l7_c0"
    d = original_d(fx, i)
    row(f"CONTROL {fx}/{i} rungs drawn in vs first rung moved 1 px",
        plan_hash(fx, i, explicit_rungs(d)), plan_hash(fx, i, explicit_rungs(d, shift=1.0)),
        expect_same=False)

    out.append("\n== Rail is a closed path: 'Z' vs explicit line back to the start")
    for fx, i in [("cap_logo", "logo_border"), ("round_patch", "patch_border")]:
        row(f"{fx}/{i}", plan_hash(fx, i), plan_hash(fx, i, unclose(original_d(fx, i))))

    out.append("\n== Rung doesn't intersect rails: see render_compare.txt (subpath 7 of")
    out.append("   small_lettering/text1_l6_c0 ends exactly on a rail node; shapely here calls")
    out.append("   that an intersection, the engine's validation does not)")

    out.append("\n== Satin has exactly two rungs: engine takes the 2 longest subpaths as rails")
    for i in ["text0_l4_c1", "text0_l4_c2"]:
        subs, lines, longest = split_rails_rungs(original_d("small_lettering", i))
        out.append(f"small_lettering/{i}: lengths {[round(l.length, 2) for l in lines]} "
                   f"-> rails {sorted(longest)} (written as rails: [0, 1]) "
                   f"{'OK' if sorted(longest) == [0, 1] else 'WRONG'}")
    print("\n".join(out))


if __name__ == "__main__":
    sys.exit(main())
