"""P4-7 gate: Phase 4 tools on the five reference designs, before and after.

For each tests/fixtures/reference/*.svg (in a scratch copy):
  before = the design as committed;
  after  = the Phase 4 satin/fill pass, in the order the skills give it:
           params auto-split (P4-2), params auto-spacing (P4-1),
           params auto-short-stitch (P4-5), and tools guide-fill (P4-6) on
           every fill whose centre line is at least 3x its mean width (a
           band; a round patch's disc has no flow to follow).
Each side gets validate lint, the editor gate, preview density and a DST
decode; tools/evidence_compare.py draws both sides of the whole design into
<design>/compare.png (+ compare.json).

The P4-3 width advice and the P4-4 rungs are advice/review tools with their
own evidence (docs/evidence/P4-3.., P4-4/); the P4-6 end style changes how
text-to-satin and shapes-to-satin build letters, and the committed fixtures
are not rebuilt (P1-7), so its evidence is docs/evidence/P4-6/.

  python docs/evidence/P4-7/run_phase4.py
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
REF = REPO / "tests" / "fixtures" / "reference"
CLI = [sys.executable, "-m", "cli_anything_inkstitch", "--json"]
FLOW_RATIO = 3.0


def cli(*args):
    r = subprocess.run([*CLI, *map(str, args)], capture_output=True, text=True, cwd=REPO)
    try:
        out = json.loads(r.stdout)
    except json.JSONDecodeError:
        out = {"raw": r.stdout[-400:], "stderr": r.stderr[-400:]}
    return r.returncode, out


def band_fills(proj: Path) -> list[str]:
    """Fills whose centre line is >= FLOW_RATIO x their mean width."""
    from lxml import etree
    from shapely.geometry import LineString

    from cli_anything_inkstitch.artifact.design_model import _uu_per_mm, read_design
    from cli_anything_inkstitch.trace.rungs import (SUGGEST_RESOLUTION_PER_MM, _flatten_subpaths,
                                                    _ring_area, flow_guide)
    design = read_design(str(proj))
    root = etree.parse(json.loads(proj.read_text())["svg_path"]).getroot()
    uu = _uu_per_mm(root)
    out = []
    for o in design["objects"]:
        if o["kind"] != "fill":
            continue
        e = root.find(f".//*[@id='{o['id']}']")
        d = e.get("d") if e is not None else None
        if not d:
            continue
        pts = flow_guide(d, resolution=SUGGEST_RESOLUTION_PER_MM / uu, simplify=0.2 * uu)
        if len(pts) < 2:
            continue
        length = LineString(pts).length
        rings = _flatten_subpaths(d)
        area = abs(_ring_area(rings[0])) - sum(abs(_ring_area(r)) for r in rings[1:])
        if length > 0 and length / (area / length) >= FLOW_RATIO:
            out.append(o["id"])
    return out


def measure(name: str, proj: Path, work: Path, tag: str) -> dict:
    from cli_anything_inkstitch.artifact.gate import run_gate
    res = {}
    rc, lint = cli("validate", "lint", "--project", proj)
    res["lint"] = {"ok": lint.get("ok"),
                   "errors": sorted({f"{f['object']}:{f['check']}" for f in lint.get("errors", [])}),
                   "warnings": sorted({f["check"] for f in lint.get("warnings", [])})}
    g = run_gate(str(proj))
    res["gate"] = {"ok": g["ok"], "errors": sorted({f"{f['object']}:{f['check']}" for f in g["errors"]}),
                   "warnings": sorted({f["check"] for f in g["warnings"]})}
    rc, dens = cli("preview", "density", "--project", proj, "--out", work / f"{name}_{tag}_density.png")
    cov = dens.get("coverage", {})
    res["density"] = {"low_cells": cov.get("low_cells"), "high": len(dens.get("high", []))}
    dst = work / f"{name}_{tag}.dst"
    rc, _ = cli("export", "file", "--project", proj, "--format", "dst", "--out", dst, "--no-engine-check")
    assert rc == 0, (name, tag)
    rc, dec = cli("validate", "decode", dst)
    res["dst"] = {k: dec.get(k) for k in ("stitches", "jumps", "trims", "color_changes",
                                          "longest_stitch_mm", "longest_thread_mm")}
    return res, dst


def one(name: str, work: Path) -> dict:
    svg = work / f"{name}.svg"
    shutil.copy(REF / f"{name}.svg", svg)
    proj = work / f"{name}.json"
    rc, _ = cli("document", "open", "--project", proj, "--svg", svg)
    assert rc == 0, name
    res = {}
    res["before"], dst_before = measure(name, proj, work, "before")
    steps = {}
    for cmd in (("params", "auto-split"), ("params", "auto-spacing"), ("params", "auto-short-stitch")):
        rc, out = cli(*cmd, "--project", proj)
        assert rc == 0, (name, cmd, out)
        key = cmd[1]
        if key == "auto-split":
            steps[key] = {e["id"]: e["set"]["max_stitch_length_mm"] for e in out["elements"] if e.get("split")}
        elif key == "auto-spacing":
            steps[key] = {e["id"]: f"{e['old']} -> {e['new']} ({e['band']})"
                          for e in out["elements"] if e.get("changed")}
        else:
            steps[key] = {e["id"]: f"{e['before']['crowded']} -> {e['after']['crowded']} ({e['new']})"
                          for e in out["elements"] if e.get("changed")}
    bands = band_fills(proj)
    if bands:
        rc, out = cli("tools", "guide-fill", "--project", proj, "--ids", ",".join(bands))
        assert rc == 0, (name, out)
        steps["guide-fill"] = [f["id"] for f in out["fills"] if "guide" in f]
    res["steps"] = steps
    res["after"], dst_after = measure(name, proj, work, "after")
    out_dir = HERE / name
    r = subprocess.run([sys.executable, str(REPO / "tools" / "evidence_compare.py"), "--task", "P4-7",
                        "--before", dst_before, "--after", dst_after, "--out-dir", out_dir],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-500:]
    res["difference"] = json.loads(r.stdout)["difference"]
    return res


def main():
    summary = {}
    names = sys.argv[1:] or [p.stem for p in sorted(REF.glob("*.svg"))]
    for name in names:
        with tempfile.TemporaryDirectory() as d:
            summary[name] = one(name, Path(d))
            print(name, "done", file=sys.stderr)
    (HERE / "summary.json").write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n",
                                       encoding="utf-8")
    print(json.dumps(summary, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
