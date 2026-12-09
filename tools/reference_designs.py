#!/usr/bin/env python3
"""Reference test designs (WHITEPAPER §6, ROADMAP P0-2).

A small fixed set of designs that every later task renders before and after
its change, so results are comparable across tasks.

    python tools/reference_designs.py build            # regenerate tests/fixtures/reference/*.svg
    python tools/reference_designs.py render [--out D] # DST + CSV + previews + decoded stats for each
    python tools/reference_designs.py list

`build` is only needed when the designs themselves change: the committed SVGs
are the reference, already digitized (inkstitch:* params set), so `render`
needs no fonts and never re-plans anything. Changing a fixture invalidates
every baseline taken from it (docs/evidence/baseline/), so don't rebuild
casually -- add a new design instead.

Everything goes through the public CLI (subprocess), the same way an agent
drives it: geometry is written here, every engine param through
`params set` / `tools text-to-satin`, which validate against the mined schema.

All documents are px-unit (viewBox == width/height at 96 px/in) so the
engine's correction transform is identity (CLAUDE.md rule 5).

Numbers below (sizes, widths, overlaps) are starting points chosen to make each
design exercise one known problem, not recommendations; the reasoning sits
next to each.
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
FIXTURES = REPO / "tests" / "fixtures" / "reference"
DEFAULT_OUT = REPO / "build" / "reference"

MM = 96 / 25.4  # px per mm

# Text is set with `tools text-to-satin` from this TTF at build time only; the
# resulting satin columns are stored in the fixture. DejaVu Sans Bold: a plain
# heavy sans, the kind of block lettering caps are usually ordered in, and a
# freely licensed font present on most Linux systems.
TEXT_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

# Rungs stick out past each rail by this much so they cross both rails
# unambiguously (engine: a rung is a subpath intersecting exactly the 2 rails,
# lib/elements/satin_column.py SatinColumn.rail_indices).
RUNG_OVERHANG_MM = 0.6


# --------------------------------------------------------------------------- CLI

def cli(*args: str, check: bool = True) -> dict:
    """Run the CLI with --json; return the parsed payload."""
    cmd = [sys.executable, "-m", "cli_anything_inkstitch", "--json", *args]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if check and r.returncode != 0:
        raise SystemExit(f"CLI failed: {' '.join(args)}\n{r.stdout}\n{r.stderr}")
    try:
        return json.loads(r.stdout) if r.stdout.strip() else {}
    except json.JSONDecodeError:
        return {"raw": r.stdout}


# ---------------------------------------------------------------------- geometry

def _fmt(p):
    return f"{p[0]:.3f},{p[1]:.3f}"


def circle_d(cx, cy, r):
    """Closed circle as two arcs (px)."""
    return (f"M {cx - r:.3f},{cy:.3f} A {r:.3f},{r:.3f} 0 1 0 {cx + r:.3f},{cy:.3f} "
            f"A {r:.3f},{r:.3f} 0 1 0 {cx - r:.3f},{cy:.3f} Z")


def polygon_d(pts):
    return "M " + " L ".join(_fmt(p) for p in pts) + " Z"


def _normals(pts, closed):
    n = len(pts)
    out = []
    for i in range(n):
        if closed:
            a, b = pts[i - 1], pts[(i + 1) % n]
        else:
            a, b = pts[max(i - 1, 0)], pts[min(i + 1, n - 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy) or 1.0
        out.append((-dy / L, dx / L))
    return out


def satin_d(center, width_px, rung_every, closed=False):
    """Satin column path data from a centerline polyline (px).

    Structure the engine reads (lib/elements/satin_column.py rails /
    rail_indices): one <path>, two rail subpaths running the same direction,
    plus rung subpaths that each cross both rails. Rails are the centerline
    offset by +-width/2 along the local normal; rungs are perpendicular at
    every `rung_every`-th centerline point. >= 3 rungs keeps rail detection
    out of the ambiguous '#' (2 rails + 2 rungs) case.
    """
    nrm = _normals(center, closed)
    h = width_px / 2
    left = [(p[0] + n[0] * h, p[1] + n[1] * h) for p, n in zip(center, nrm)]
    right = [(p[0] - n[0] * h, p[1] - n[1] * h) for p, n in zip(center, nrm)]
    z = " Z" if closed else ""
    parts = ["M " + " L ".join(_fmt(p) for p in left) + z,
             "M " + " L ".join(_fmt(p) for p in right) + z]
    r = h + RUNG_OVERHANG_MM * MM
    idx = list(range(0, len(center), rung_every))
    if not closed and idx[-1] != len(center) - 1:
        idx.append(len(center) - 1)
    for i in idx:
        p, n = center[i], nrm[i]
        # Open columns: pull end rungs slightly inside so they cross the rails.
        if not closed and i in (0, len(center) - 1):
            q = center[1] if i == 0 else center[-2]
            p = (p[0] + (q[0] - p[0]) * 0.5, p[1] + (q[1] - p[1]) * 0.5)
        parts.append(f"M {_fmt((p[0] + n[0] * r, p[1] + n[1] * r))} "
                     f"L {_fmt((p[0] - n[0] * r, p[1] - n[1] * r))}")
    return " ".join(parts)


def circle_pts(cx, cy, r, n):
    return [(cx + r * math.cos(2 * math.pi * i / n), cy + r * math.sin(2 * math.pi * i / n))
            for i in range(n)]


def svg_doc(w_mm, h_mm, body):
    w, h = w_mm * MM, h_mm * MM
    return (f'<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" '
            f'xmlns:inkstitch="http://inkstitch.org/namespace" '
            f'width="{w:.3f}" height="{h:.3f}" viewBox="0 0 {w:.3f} {h:.3f}">\n'
            f'{body}\n</svg>\n')


def fill_el(id_, d, color):
    return f'<path id="{id_}" d="{d}" style="fill:{color};stroke:none"/>'


def satin_el(id_, d, color):
    return f'<path id="{id_}" d="{d}" style="fill:none;stroke:{color};stroke-width:0.5"/>'


# ----------------------------------------------------------------------- designs
#
# Each design: doc size (mm), SVG body, then CLI steps run against the project.
# Steps are (args...) tuples; "{P}" is replaced by the project path.

def _cap_logo():
    # ~50 x 50 mm cap-front logo: tatami disc, satin ring border, satin text.
    c = 30 * MM
    fill_r = 22.3 * MM          # disc reaches 0.3 mm under the ring's inner rail: no gap at the seam
    ring_r, ring_w = 23.5 * MM, 3.0 * MM   # ring 22.0-25.0 mm radius -> 50 mm outer diameter
    body = "\n".join([
        fill_el("logo_fill", circle_d(c, c, fill_r), "#1f3a68"),
        satin_el("logo_border", satin_d(circle_pts(c, c, ring_r, 96), ring_w, 8, closed=True), "#d4a017"),
    ])
    steps = [
        ("params", "set", "--project", "{P}", "--id", "logo_fill", "--stitch-type", "tatami_fill"),
        ("params", "set", "--project", "{P}", "--id", "logo_border", "--stitch-type", "satin_column",
         "--contour-underlay", "true"),  # 3 mm column: edge-walk underlay is the usual choice
        # Text last: it sews on top of the fill. 9 mm caps fit inside the 44 mm disc.
        ("tools", "text-to-satin", "--project", "{P}", "--font", TEXT_FONT, "--text", "CAPS",
         "--height-mm", "9", "--cx-mm", "30", "--cy-mm", "30", "--color", "#ffffff"),
    ]
    return 60, 60, body, steps


def _small_lettering():
    # The two sizes cap lettering fails at first: 6 mm (small but normal) and
    # 4 mm (about the floor for a satin face on a structured cap).
    steps = [
        ("tools", "text-to-satin", "--project", "{P}", "--font", TEXT_FONT, "--text", "Brooklyn NY",
         "--height-mm", "6", "--cx-mm", "45", "--cy-mm", "11", "--color", "#222222"),
        ("tools", "text-to-satin", "--project", "{P}", "--font", TEXT_FONT, "--text", "EST 2026",
         "--height-mm", "4", "--cx-mm", "45", "--cy-mm", "23", "--color", "#222222"),
    ]
    return 90, 32, "", steps


def _round_patch():
    # 75 mm patch: tatami background, 4 mm satin edge (a typical patch border is 3-5 mm).
    c = 42.5 * MM
    ring_r, ring_w = 35.5 * MM, 4.0 * MM   # ring 33.5-37.5 mm radius -> 75 mm outer diameter
    fill_r = 34.5 * MM                     # background runs 1 mm under the border
    body = "\n".join([
        fill_el("patch_fill", circle_d(c, c, fill_r), "#2e7d32"),
        satin_el("patch_border", satin_d(circle_pts(c, c, ring_r, 128), ring_w, 8, closed=True), "#111111"),
    ])
    steps = [
        ("params", "set", "--project", "{P}", "--id", "patch_fill", "--stitch-type", "tatami_fill"),
        ("params", "set", "--project", "{P}", "--id", "patch_border", "--stitch-type", "satin_column",
         "--contour-underlay", "true", "--zigzag-underlay", "true"),  # 4 mm: edge walk + zigzag
    ]
    return 85, 85, body, steps


def _band(cx_mm, top_mm, length_mm, bow_mm, n=40):
    """Gently bowed vertical centerline (px)."""
    pts = []
    for i in range(n + 1):
        t = i / n
        y = top_mm + t * length_mm
        x = cx_mm + bow_mm * math.sin(math.pi * t)
        pts.append((x * MM, y * MM))
    return pts


def _band_outline(center, width_px):
    nrm = _normals(center, False)
    h = width_px / 2
    left = [(p[0] + n[0] * h, p[1] + n[1] * h) for p, n in zip(center, nrm)]
    right = [(p[0] - n[0] * h, p[1] - n[1] * h) for p, n in zip(center, nrm)]
    return left + right[::-1]


def _wide_shape():
    # One 14 mm-wide band three ways: plain satin (stitches far past the
    # ~7 mm where satins snag), engine split satin, and tatami fill.
    w = 14 * MM
    a, b, c = _band(20, 10, 40, 4), _band(55, 10, 40, 4), _band(90, 10, 40, 4)
    body = "\n".join([
        satin_el("wide_satin", satin_d(a, w, 5), "#c62828"),
        satin_el("wide_split", satin_d(b, w, 5), "#1565c0"),
        fill_el("wide_fill", polygon_d(_band_outline(c, w)), "#2e7d32"),
    ])
    steps = [
        ("params", "set", "--project", "{P}", "--id", "wide_satin", "--stitch-type", "satin_column",
         "--contour-underlay", "true", "--zigzag-underlay", "true"),
        # Engine split satin: max_stitch_length_mm splits the top zigzags; 7 mm
        # is the common starting point (WHITEPAPER §3.4). It does NOT reach the
        # zigzag underlay, which has its own limit
        # (lib/elements/satin_column.py zigzag_underlay_max_stitch_length) --
        # measured: without it the underlay still sews 13.7 mm stitches here.
        # Same pairing as text-to-satin's lettering params (commands/tools.py).
        ("params", "set", "--project", "{P}", "--id", "wide_split", "--stitch-type", "satin_column",
         "--contour-underlay", "true", "--zigzag-underlay", "true", "--max-stitch-length-mm", "7",
         "--zigzag-underlay-max-stitch-length-mm", "7"),
        ("params", "set", "--project", "{P}", "--id", "wide_fill", "--stitch-type", "tatami_fill"),
    ]
    return 110, 60, body, steps


def _tight_curves():
    # Satin snake of semicircles: centerline radius 4 mm, column 3.5 mm wide,
    # so the inner rail turns on a 2.25 mm radius -- where satins bunch up.
    R, w = 4.0, 3.5
    pts = []
    x0, y0 = 10.0, 25.0
    for k in range(9):                      # 9 alternating half turns
        cx = x0 + R + 2 * R * k
        sgn = -1 if k % 2 == 0 else 1
        for j in range(24 if k < 8 else 25):
            t = math.pi * j / 24
            pts.append(((cx - R * math.cos(t)) * MM, (y0 + sgn * R * math.sin(t)) * MM))
    # Fill with tight concave curves: a six-petal rose outline, 22 mm across.
    fc = (45.0, 48.0)
    rose = []
    for i in range(360):
        t = 2 * math.pi * i / 360
        r = 8.0 + 3.0 * math.cos(6 * t)
        rose.append(((fc[0] + r * math.cos(t)) * MM, (fc[1] + r * math.sin(t)) * MM))
    body = "\n".join([
        satin_el("snake_satin", satin_d(pts, w * MM, 6), "#6a1b9a"),
        fill_el("rose_fill", polygon_d(rose), "#ef6c00"),
    ])
    steps = [
        ("params", "set", "--project", "{P}", "--id", "snake_satin", "--stitch-type", "satin_column",
         "--contour-underlay", "true"),
        ("params", "set", "--project", "{P}", "--id", "rose_fill", "--stitch-type", "tatami_fill"),
    ]
    return 90, 62, body, steps


DESIGNS = {
    "cap_logo": ("Cap-front logo ~50x50 mm: tatami fill, 3 mm satin ring, 9 mm satin text", _cap_logo),
    "small_lettering": ("Cap lettering at 6 mm and 4 mm cap height", _small_lettering),
    "round_patch": ("Round patch 75 mm: tatami background, 4 mm satin border", _round_patch),
    "wide_shape": ("14 mm band as plain satin / engine split satin (7 mm) / tatami fill", _wide_shape),
    "tight_curves": ("3.5 mm satin through 4 mm-radius turns; fill with tight concave curves", _tight_curves),
}


# ------------------------------------------------------------------------- build

def build(names):
    FIXTURES.mkdir(parents=True, exist_ok=True)
    for name in names:
        w, h, body, steps = DESIGNS[name][1]()
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            svg, proj = td / f"{name}.svg", td / f"{name}.json"
            svg.write_text(svg_doc(w, h, body))
            cli("document", "open", "--svg", str(svg), "--project", str(proj))
            for step in steps:
                out = cli(*[str(proj) if a == "{P}" else a for a in step])
                failed = out.get("failed_plans") if isinstance(out, dict) else None
                if failed:
                    print(f"  {name}: text-to-satin fell back on {failed}", file=sys.stderr)
            cli("document", "save", "--project", str(proj), "--svg-out", str(FIXTURES / f"{name}.svg"))
        print(f"built {FIXTURES / (name + '.svg')}")


# ------------------------------------------------------------------------ render

def decode(path: Path) -> dict:
    """Counts decoded from an exported file itself, not from the engine's report.

    Command values are pyembroidery's (EmbConstant); the low byte is the
    command, higher bits carry thread/needle data.

    Read the two sources differently (measured on wide_shape, P0-2):
    * CSV is the engine's stitch plan with no format limits: the 14 mm satin
      has 14 mm stitches and the design has 3 jumps.
    * DST caps a stitch at ~12.1 mm, so the writer encodes each longer stitch
      as JUMP-to-midpoint + STITCH: 360 "jumps" and a 7 mm "longest stitch"
      for the same design, though the machine still lays one 14 mm span of
      thread. So DST jump/longest numbers mix travel with split long stitches.
    """
    import pyembroidery as pe
    pat = pe.read(str(path))
    cmds = Counter(s[2] & pe.COMMAND_MASK for s in pat.stitches)
    prev = None
    longest = 0.0
    for x, y, c in pat.stitches:
        c &= pe.COMMAND_MASK
        if c == pe.STITCH and prev is not None:
            longest = max(longest, math.hypot(x - prev[0], y - prev[1]))
        # Any non-stitch record breaks the run: a JUMP is travel, not a stitch.
        prev = (x, y) if c == pe.STITCH else None
    x0, y0, x1, y1 = pat.bounds()
    return {
        "stitches": cmds[pe.STITCH],
        "jumps": cmds[pe.JUMP],
        "trims": cmds[pe.TRIM],
        "color_changes": cmds[pe.COLOR_CHANGE],
        "longest_stitch_mm": round(longest / 10, 2),   # file units are 0.1 mm
        "width_mm": round((x1 - x0) / 10, 1),
        "height_mm": round((y1 - y0) / 10, 1),
    }


def fixture_sha256(name: str) -> str:
    import hashlib
    return hashlib.sha256((FIXTURES / f"{name}.svg").read_bytes()).hexdigest()


def environment() -> dict:
    """What produced a render: a baseline is only comparable under the same versions."""
    import pyembroidery
    from cli_anything_inkstitch.binary import detect_binary_version, discover
    try:
        commit = subprocess.run(["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],
                                capture_output=True, text=True).stdout.strip() or None
    except OSError:
        commit = None
    return {
        "inkstitch_version": detect_binary_version(discover()),
        "pyembroidery_version": getattr(pyembroidery, "__version__", None)
        or _dist_version("pyembroidery"),
        "cli_version": _dist_version("cli-anything-inkstitch"),
        "cli_commit": commit,
        "python": sys.version.split()[0],
    }


def _dist_version(dist: str):
    from importlib.metadata import PackageNotFoundError, version
    try:
        return version(dist)
    except PackageNotFoundError:
        return None


_GENERATED_ID = None


def normalize_ids(svg_text: str) -> str:
    """Renumber ids the engine/inkex generate at random (object7309, path123, use45...).

    Without this the stitch-plan SVG differs on every run though the stitches are
    identical, and before/after diffs drown in id noise. References (#id,
    url(#id)) are rewritten with their targets. Ids from the fixture itself
    keep their names unless they match the generated pattern.
    """
    import re
    global _GENERATED_ID
    if _GENERATED_ID is None:
        _GENERATED_ID = re.compile(r'\bid="((?:object|path|use|g|text|title|tspan|defs|svg)\d+)"')
    mapping = {}
    for m in _GENERATED_ID.finditer(svg_text):
        old = m.group(1)
        if old not in mapping:
            prefix = re.match(r"[a-z]+", old).group(0)
            mapping[old] = f"{prefix}-n{len(mapping) + 1}"
    if not mapping:
        return svg_text
    pat = re.compile(r'(?<=id=")(' + "|".join(map(re.escape, mapping)) + r')(?=")'
                     r'|(?<=#)(' + "|".join(map(re.escape, mapping)) + r')(?=[")\s])')
    return pat.sub(lambda m: mapping[m.group(1) or m.group(2)], svg_text)


# Files `render` keeps per design. The project JSON and the copy of the fixture
# stay in a temp dir: they hold absolute paths and add nothing to the evidence.
OUTPUTS = ("{n}.dst", "{n}.csv", "{n}.plan.svg", "{n}.sim.png", "stats.json")


def render(names, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    summary = {}
    for name in names:
        src = FIXTURES / f"{name}.svg"
        if not src.exists():
            raise SystemExit(f"missing fixture {src}; run `build` first")
        d = out / name
        if d.exists():
            shutil.rmtree(d)
        d.mkdir()
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            svg, proj = td / f"{name}.svg", td / f"{name}.json"
            shutil.copy(src, svg)
            cli("document", "open", "--svg", str(svg), "--project", str(proj))
            dst, csv = d / f"{name}.dst", d / f"{name}.csv"
            for f in (dst, csv):
                cli("export", "file", "--project", str(proj), "--format", f.suffix[1:], "--out", str(f))
                # Exit codes prove nothing (WHITEPAPER §3.2): check the file is there and decodes.
                if not f.exists() or f.stat().st_size == 0:
                    raise SystemExit(f"{name}: export produced no {f.suffix}")
            # Previews: the engine's stitch plan as SVG (real thread colors, vector),
            # and the needle path as PNG. The PNG is drawn from the CSV, not the
            # DST: the DST splits stitches over ~12 mm and stitch-sim draws those
            # halves as dashed jumps, which made the plain 14 mm satin look like
            # bare travel. (stitch-sim draws every thread in the first color.)
            plan_svg = d / f"{name}.plan.svg"
            cli("preview", "generate", "--project", str(proj), "--out", str(plan_svg))
            plan_svg.write_text(normalize_ids(plan_svg.read_text()))
        cli("preview", "stitch-sim", "--dst", str(csv), "--out", str(d / f"{name}.sim.png"))
        stats = {"plan": decode(csv), "dst": decode(dst)}
        if stats["plan"]["stitches"] == 0:
            raise SystemExit(f"{name}: engine plan has no stitches")
        (d / "stats.json").write_text(json.dumps(stats, indent=2) + "\n")
        summary[name] = stats
        for src_name, st in stats.items():
            print(f"{name:16s} {src_name:4s} " + "  ".join(f"{k}={v}" for k, v in st.items()))
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
    manifest = {"environment": environment(),
                "fixtures": {n: fixture_sha256(n) for n in names}}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    (out / "summary.md").write_text(summary_md(summary, manifest))
    print(f"wrote {out}")


def summary_md(summary: dict, manifest: dict) -> str:
    env = manifest["environment"]
    lines = [
        "# Reference design stats",
        "",
        f"Ink/Stitch {env['inkstitch_version']}, CLI {env['cli_version']} @ {env['cli_commit']}, "
        f"pyembroidery {env['pyembroidery_version']}. Generated by `tools/reference_designs.py render`.",
        "",
        "**plan** = the engine's stitch plan (CSV export). **dst** = the machine file, where every",
        "stitch over ~12.1 mm is stored as jump + stitch, so its jump count and longest stitch",
        "are not the engine's (see `tests/fixtures/reference/README.md`).",
        "",
        "| design | source | stitches | jumps | trims | color changes | longest stitch mm | size mm |",
        "|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for name, by_src in summary.items():
        for src, st in by_src.items():
            lines.append(f"| {name} | {src} | {st['stitches']} | {st['jumps']} | {st['trims']} | "
                         f"{st['color_changes']} | {st['longest_stitch_mm']} | "
                         f"{st['width_mm']} × {st['height_mm']} |")
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("build", "render", "list"):
        p = sub.add_parser(c)
        p.add_argument("names", nargs="*", help="design names (default: all)")
        if c == "render":
            p.add_argument("--out", type=Path, default=DEFAULT_OUT)
    a = ap.parse_args(argv)
    names = a.names or list(DESIGNS)
    unknown = [n for n in names if n not in DESIGNS]
    if unknown:
        ap.error(f"unknown design(s): {unknown}; known: {list(DESIGNS)}")
    if a.cmd == "list":
        for n in names:
            print(f"{n:16s} {DESIGNS[n][0]}")
    elif a.cmd == "build":
        build(names)
    else:
        render(names, a.out.resolve())


if __name__ == "__main__":
    main()
