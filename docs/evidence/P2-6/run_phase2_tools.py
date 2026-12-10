"""P2-6 gate: run every Phase 2 tool on the five reference designs.

For each tests/fixtures/reference/*.svg (in a scratch copy):
  validate lint, preview density, tools cleanup --dry-run, the editor gate,
  export DST + PES, validate decode of both, preview stitch-sim of the DST,
  and tools/evidence_compare.py of the design against itself (zero diff).
Writes summary.json and <design>_sim.png next to this script.

  python docs/evidence/P2-6/run_phase2_tools.py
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


def cli(*args):
    r = subprocess.run([*CLI, *map(str, args)], capture_output=True, text=True, cwd=REPO)
    try:
        out = json.loads(r.stdout)
    except json.JSONDecodeError:
        out = {"raw": r.stdout[-400:], "stderr": r.stderr[-400:]}
    return r.returncode, out


def one(name: str, work: Path) -> dict:
    from cli_anything_inkstitch.artifact.gate import run_gate
    svg = work / f"{name}.svg"
    shutil.copy(REF / f"{name}.svg", svg)
    proj = work / f"{name}.json"
    rc, _ = cli("document", "open", "--project", proj, "--svg", svg)
    assert rc == 0, name
    res = {}
    rc, lint = cli("validate", "lint", "--project", proj)
    res["lint"] = {"exit": rc, "ok": lint.get("ok"),
                   "errors": sorted({(f["object"], f["check"]) for f in lint.get("errors", [])}),
                   "warnings": sorted({f["check"] for f in lint.get("warnings", [])})}
    rc, dens = cli("preview", "density", "--project", proj, "--out", work / f"{name}_density.png")
    cov = dens.get("coverage", {})
    res["density"] = {"exit": rc, "low_cells": cov.get("low_cells"),
                      "high": len(dens.get("high", []))}
    rc, cl = cli("tools", "cleanup", "--project", proj, "--dry-run")
    res["cleanup_dry_run"] = {"exit": rc, "would_remove": cl.get("would_remove")}
    g = run_gate(str(proj))
    res["gate"] = {"ok": g["ok"], "errors": sorted({(f["object"], f["check"]) for f in g["errors"]}),
                   "warnings": sorted({f["check"] for f in g["warnings"]})}
    for fmt in ("dst", "pes"):
        out = work / f"{name}.{fmt}"
        rc, _ = cli("export", "file", "--project", proj, "--format", fmt, "--out", out,
                    "--no-engine-check")
        assert rc == 0, (name, fmt)
        rc, dec = cli("validate", "decode", out)
        res[f"decode_{fmt}"] = {k: dec.get(k) for k in (
            "stitches", "jumps", "trims", "color_changes", "longest_stitch_mm",
            "longest_thread_mm")}
    rc, sim = cli("preview", "stitch-sim", "--dst", work / f"{name}.dst",
                  "--out", HERE / f"{name}_sim.png", "--width", "800", "--height", "700")
    res["stitch_sim"] = {k: sim.get(k) for k in (
        "color_blocks", "split_stitches", "untrimmed_travel", "trims")}
    r = subprocess.run([sys.executable, str(REPO / "tools" / "evidence_compare.py"),
                        "--task", "x", "--before", svg, "--after", svg,
                        "--out-dir", work / "cmp"], capture_output=True, text=True)
    res["evidence_compare_self_diff"] = json.loads(r.stdout)["difference"] if r.returncode == 0 \
        else r.stderr[-300:]
    return res


def main():
    summary = {}
    for svg in sorted(REF.glob("*.svg")):
        with tempfile.TemporaryDirectory() as d:
            summary[svg.stem] = one(svg.stem, Path(d))
            print(svg.stem, "done", file=sys.stderr)
    (HERE / "summary.json").write_text(json.dumps(summary, indent=1, sort_keys=True) + "\n")
    print(json.dumps(summary, indent=1, sort_keys=True))


if __name__ == "__main__":
    main()
