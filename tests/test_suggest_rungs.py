"""tools suggest-rungs (task #53): machine-placed rungs that imitate the
hand placement that made the celtic patch work — sparse on straights,
clustered at turns, perpendicular to the local axis, always crossing both
edges. The binary-backed test at the bottom is the behavioral proof: the
suggested rungs must actually drive a successful engine fill_to_satin.
"""

from __future__ import annotations

import json
import math

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.project import ProjectFile
from cli_anything_inkstitch.svg.document import sha256_of
from cli_anything_inkstitch.trace.rungs import suggest_rungs
from engine_fakes import stdout_only


def _bar_d(x0=10, y0=40, length=120, width=12):
    x1, y1 = x0 + length, y0 + width
    return f"M{x0},{y0} L{x1},{y0} L{x1},{y1} L{x0},{y1} Z"


def _arc_band_d(cx=80, cy=90, r_in=40, r_out=56, n=64):
    """Half-annulus band (a fat 180° curve)."""
    outer = [(cx + r_out * math.cos(math.pi * k / n),
              cy - r_out * math.sin(math.pi * k / n)) for k in range(n + 1)]
    inner = [(cx + r_in * math.cos(math.pi * (n - k) / n),
              cy - r_in * math.sin(math.pi * (n - k) / n)) for k in range(n + 1)]
    pts = outer + inner
    return "M" + " ".join(f"{x:.2f},{y:.2f}" for x, y in pts) + "Z"


def _crossings(seg, d):
    """How many times segment crosses the path's boundary polylines."""
    from cli_anything_inkstitch.trace.rungs import _flatten_subpaths
    (p1, p2) = seg

    def orient(p, q, r):
        v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return 0 if abs(v) < 1e-12 else (1 if v > 0 else -1)

    count = 0
    for ring in _flatten_subpaths(d):
        for a, b in zip(ring, ring[1:]):
            if orient(p1, p2, a) != orient(p1, p2, b) and \
               orient(a, b, p1) != orient(a, b, p2):
                count += 1
    return count


class TestPlacement:
    def test_straight_bar_gets_few_perpendicular_rungs(self):
        d = _bar_d()
        rungs = suggest_rungs(d)
        assert 1 <= len(rungs) <= 5          # sparse on a straight
        for (p1, p2) in rungs:
            dx, dy = p2[0] - p1[0], p2[1] - p1[1]
            # bar axis is horizontal — rungs must be near-vertical
            assert abs(dx) < abs(dy) * 0.3, (dx, dy)
            assert _crossings((p1, p2), d) == 2

    def test_curve_gets_denser_rungs_than_straight_of_same_length(self):
        band = _arc_band_d()                  # centerline arc ≈ 150 units
        bar = _bar_d(length=150, width=16)
        n_band = len(suggest_rungs(band))
        n_bar = len(suggest_rungs(bar))
        # P4-4: the 180 deg arc gets about one rung per turn_deg (20) of bend
        # less its trimmed ends, the bar one per spacing. The old "more than
        # twice the bar" held only because pixel jitter fired a rung at
        # nearly every min_spacing (48 on a 40 mm half ring).
        assert n_band > n_bar, (n_band, n_bar)
        assert 180 / n_band <= 30, n_band

    def test_every_curve_rung_crosses_the_band(self):
        band = _arc_band_d()
        rungs = suggest_rungs(band)
        assert rungs
        good = sum(1 for seg in rungs if _crossings(seg, band) == 2)
        # tangent smoothing near branch ends can graze; the overwhelming
        # majority must cross cleanly
        assert good >= len(rungs) * 0.85, (good, len(rungs))


SVG_TMPL = """<svg xmlns="http://www.w3.org/2000/svg"
     xmlns:inkstitch="http://inkstitch.org/namespace"
     width="30mm" height="30mm" viewBox="0 0 113.386 113.386">
  <metadata><inkstitch_svg_version>3</inkstitch_svg_version></metadata>
  {body}
</svg>
"""


def _project(tmp_path, body):
    tmp_path.mkdir(parents=True, exist_ok=True)
    svg = tmp_path / "design.svg"
    svg.write_text(SVG_TMPL.format(body=body))
    p = tmp_path / "design.inkstitch-cli.json"
    proj, _ = ProjectFile.load_or_create(str(p))
    proj.svg_path = str(svg)
    proj.svg_sha256 = sha256_of(svg)
    proj.save()
    return str(p), svg


def _run(*args):
    result = CliRunner().invoke(root, ["--json", *args], catch_exceptions=False)
    assert result.exit_code == 0, result.output
    return json.loads(result.output[result.output.index("{"):])


class TestCli:
    def test_appends_red_guides_and_records_history(self, tmp_path):
        body = f'<path id="f1" d="{_bar_d()}" fill="#336699"/>'
        proj_path, svg = _project(tmp_path, body)
        out = _run("tools", "suggest-rungs", "--project", proj_path,
                   "--ids", "f1")
        rung_ids = out["fills"][0]["rungs"]
        assert rung_ids
        tree = etree.parse(str(svg))
        by_id = {e.get("id"): e for e in tree.getroot().iter() if e.get("id")}
        for rid in rung_ids:
            assert by_id[rid].get("stroke") == "#ed2024"
        # one undoable history entry
        proj = ProjectFile.load(proj_path)
        assert proj.history["entries"][-1]["command"].startswith(
            "tools suggest-rungs")


class TestArcFlattening:
    def test_arc_semicircle_has_curvature_not_a_chord(self):
        """flatten_path used to collapse A commands to endpoints — every
        ellipse-derived shape became a degenerate sliver, suggest-rungs
        skeletonized garbage, and the engine silently ate the fill."""
        from cli_anything_inkstitch.artifact.gate import flatten_path, poly_length
        pts = flatten_path("M0,0 A50,50 0 0 1 100,0")
        assert len(pts) > 10
        # a real semicircle is ~pi*r long, the old chord was 100
        assert math.isclose(poly_length(pts), math.pi * 50, rel_tol=0.01)
        assert any(abs(y) > 45 for _, y in pts)   # reaches the apex

    def test_arc_band_rungs_cross_like_the_polyline_version(self):
        band = ("M240,180 A60,60 0 0 1 360,180 L342,180 "
                "A42,42 0 0 0 258,180 Z")
        rungs = suggest_rungs(band)
        assert len(rungs) >= 8                    # was 5 on the degenerate mask
        good = sum(1 for seg in rungs if _crossings(seg, band) == 2)
        assert good >= len(rungs) * 0.85


needs_binary = pytest.mark.skipif(discover() is None,
                                  reason="Ink/Stitch binary not installed")


class TestEngineDialogPrevention:
    """The compiled engine reports unrunged fills with a GUI DIALOG on the
    user's desktop — twice observed live ('None (band2)', 'None (f1)') and
    invisible to the headless caller. These tests never touch the real
    binary: the pre-check must refuse BEFORE the engine could pop anything.
    """

    def test_unrunged_fill_refused_before_engine_runs(self, tmp_path,
                                                      monkeypatch):
        from cli_anything_inkstitch.commands import tools as tools_mod
        band = _arc_band_d()
        body = (f'<path id="f1" d="{band}" fill="#336699"/>'
                '<path id="r1" d="M5,5 L15,5" stroke="#ed2024" fill="none"/>')
        proj_path, svg = _project(tmp_path, body)
        invoked = []
        monkeypatch.setattr(tools_mod, "require", lambda *a, **k: "/fake")
        monkeypatch.setattr(tools_mod, "run_extension_full", stdout_only(lambda *a, **k: invoked.append(1) or b""))
        result = CliRunner().invoke(
            root, ["--json", "tools", "fill-to-satin", "--project", proj_path,
                   "--ids", "f1,r1"])
        assert result.exit_code != 0
        assert "no selected rung crossing" in result.output
        assert not invoked, "engine was invoked — it would have popped a dialog"
        assert 'id="f1"' in svg.read_text()

    def test_silent_consumption_rolls_back(self, tmp_path, monkeypatch):
        """Backstop: rungs cross (pre-check passes) but the engine consumes
        everything and emits no satin — measured on a mis-runged arc band.
        The wrapper must refuse the emptier document."""
        from cli_anything_inkstitch.commands import tools as tools_mod
        band = _arc_band_d()
        rungs = suggest_rungs(band)
        rung_body = "".join(
            f'<path id="rr{i}" d="M{a[0]:.2f},{a[1]:.2f} L{b[0]:.2f},{b[1]:.2f}" '
            f'stroke="#ed2024" fill="none"/>'
            for i, (a, b) in enumerate(rungs))
        body = f'<path id="f1" d="{band}" fill="#336699"/>' + rung_body
        proj_path, svg = _project(tmp_path, body)
        empty_out = SVG_TMPL.format(body="").encode()
        monkeypatch.setattr(tools_mod, "require", lambda *a, **k: "/fake")
        monkeypatch.setattr(tools_mod, "run_extension_full", stdout_only(lambda *a, **k: empty_out))
        result = CliRunner().invoke(
            root, ["--json", "tools", "fill-to-satin", "--project", proj_path,
                   "--ids", ",".join(["f1"] + [f"rr{i}" for i in range(len(rungs))])])
        assert result.exit_code != 0
        assert "consumed the selection" in result.output
        assert 'id="f1"' in svg.read_text()


@needs_binary
class TestEndToEnd:
    def test_suggested_rungs_drive_fill_to_satin(self, tmp_path):
        """The whole loop: suggest → convert. The engine must produce a
        satin column from the machine-placed rungs (keep=none deletes any
        section the rungs failed to bound, so a satin with sane extent IS
        the proof the placement worked)."""
        band = _arc_band_d()
        body = f'<path id="f1" d="{band}" fill="#336699"/>'
        proj_path, svg = _project(tmp_path, body)
        out = _run("tools", "suggest-rungs", "--project", proj_path,
                   "--ids", "f1")
        rung_ids = out["fills"][0]["rungs"]
        _run("tools", "fill-to-satin", "--project", proj_path,
             "--ids", ",".join(["f1"] + rung_ids))
        tree = etree.parse(str(svg))
        ink = "{http://inkstitch.org/namespace}satin_column"
        satins = [e for e in tree.getroot().iter()
                  if (e.get(ink) or "").lower() == "true"]
        assert satins, "engine produced no satin from suggested rungs"
        from cli_anything_inkstitch.artifact.gate import flatten_path
        pts = [p for s in satins for p in flatten_path(s.get("d") or "")]
        xs = [p[0] for p in pts]
        # the band spans x ≈ 24..136; the satin must cover most of it
        assert max(xs) - min(xs) > 90, (min(xs), max(xs))


class TestUnitsAndPreview:
    """P4-4: rungs are placed in mm whatever the document unit, and --preview
    draws the proposal for approval before fill-to-satin."""

    MM_TMPL = """<svg xmlns="http://www.w3.org/2000/svg"
     xmlns:inkstitch="http://inkstitch.org/namespace"
     width="60mm" height="60mm" viewBox="0 0 60 60">
  <metadata><inkstitch_svg_version>3</inkstitch_svg_version></metadata>
  {body}
</svg>
"""

    def _rungs_mm(self, tmp_path, tmpl, d, uu_per_mm):
        tmp_path.mkdir(parents=True, exist_ok=True)
        svg = tmp_path / "design.svg"
        svg.write_text(tmpl.format(body=f'<path id="f1" d="{d}" fill="#336699"/>'))
        p = tmp_path / "design.inkstitch-cli.json"
        proj, _ = ProjectFile.load_or_create(str(p))
        proj.svg_path, proj.svg_sha256 = str(svg), sha256_of(svg)
        proj.save()
        out = _run("tools", "suggest-rungs", "--project", str(p), "--ids", "f1")
        by_id = {e.get("id"): e for e in etree.parse(str(svg)).getroot().iter() if e.get("id")}
        mids = []
        for rid in out["fills"][0]["rungs"]:
            nums = [float(v) for v in by_id[rid].get("d")[1:].replace("L", " ").replace(",", " ").split()]
            mids.append(((nums[0] + nums[2]) / 2 / uu_per_mm, (nums[1] + nums[3]) / 2 / uu_per_mm))
        return sorted(mids), out

    def test_same_band_in_px_and_mm_documents_gets_the_same_rungs(self, tmp_path):
        # one arc band, 40 mm across, drawn once in px units and once in mm
        k = 96 / 25.4
        px_d = _arc_band_d(cx=30 * k, cy=40 * k, r_in=15 * k, r_out=21 * k)
        mm_d = _arc_band_d(cx=30, cy=40, r_in=15, r_out=21)
        px, out_px = self._rungs_mm(tmp_path / "px", SVG_TMPL, px_d, k)
        mm, out_mm = self._rungs_mm(tmp_path / "mm", self.MM_TMPL, mm_d, 1.0)
        assert out_px["spacing_mm"] == out_mm["spacing_mm"] == 7.94
        # the skeleton grid falls differently on the two, and where a bend
        # crosses 20 deg moves with it, so compare density, not positions:
        # one rung more or less. Before P4-4 the mm document got 30 mm
        # spacing and a 3.78x coarser skeleton.
        assert abs(len(px) - len(mm)) <= 1 and min(len(px), len(mm)) >= 5

    def test_preview_draws_the_whole_fill_and_its_rungs(self, tmp_path):
        from PIL import Image
        body = f'<path id="f1" d="{_arc_band_d()}" fill="#336699"/>'
        proj_path, _ = _project(tmp_path, body)
        png = tmp_path / "rungs.png"
        out = _run("tools", "suggest-rungs", "--project", proj_path, "--ids", "f1",
                   "--preview", str(png))
        assert out["preview"] == str(png)
        img = Image.open(png).convert("RGB")
        counts = {c: n for n, c in img.getcolors(maxcolors=1 << 20)}
        red, grey = counts.get((237, 32, 36), 0), counts.get((200, 200, 200), 0)
        assert red > 100 and grey > 1000
        # whole band: 32 mm across (2 x 56 px outer radius) + 2 x 2 mm margin, at 12 px/mm
        assert abs(img.width - (112 * 25.4 / 96 + 4) * 12) < 30


class TestFatShapes:
    """P4-4: on a band about as wide as a third of its length (wide_shape's
    wide_fill, 14 x 40 mm), the skeleton runs into the end corners. The first
    preview showed 45 rungs there, crossing each other and lying along the
    corners; a usable set crosses the band square, apart, once each."""

    @staticmethod
    def _band():
        from pathlib import Path
        f = Path(__file__).parent / "fixtures" / "reference" / "wide_shape.svg"
        return next(e for e in etree.parse(str(f)).getroot().iter()
                    if e.get("id") == "wide_fill").get("d")

    def test_rungs_cross_square_and_apart(self):
        # the code before this change left two rungs meeting on one edge here
        from cli_anything_inkstitch.trace.rungs import (RUNG_EDGE_SKEW_MAX_DEG, _edge_hits,
                                                        _flatten_subpaths, _segments_cross,
                                                        _worst_edge_skew_deg)
        band = self._band()
        rings = _flatten_subpaths(band)
        rungs = suggest_rungs(band)
        assert 3 <= len(rungs) <= 8, len(rungs)
        for i, r in enumerate(rungs):
            assert _worst_edge_skew_deg(r, rings) <= RUNG_EDGE_SKEW_MAX_DEG
            assert len(_edge_hits(r, rings)) == 2          # in and out, no corner graze
            for k in rungs[:i]:
                assert not _segments_cross(r, k)
                assert min(math.dist(h, q) for h in _edge_hits(r, rings)
                           for q in _edge_hits(k, rings)) >= 4.0   # px: min_spacing

    @pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
    def test_engine_converts_the_band_with_them(self, tmp_path):
        # behavioural proof: the engine's fill_to_satin, driven by these
        # rungs, makes one satin whose only gate finding is its width
        import shutil
        from pathlib import Path
        svg = tmp_path / "wide_shape.svg"
        shutil.copy(Path(__file__).parent / "fixtures" / "reference" / "wide_shape.svg", svg)
        proj = str(tmp_path / "p.json")
        _run("document", "open", "--project", proj, "--svg", str(svg))
        rungs = _run("tools", "suggest-rungs", "--project", proj, "--ids", "wide_fill")
        ids = ",".join(["wide_fill", *rungs["fills"][0]["rungs"]])
        out = _run("tools", "fill-to-satin", "--project", proj, "--ids", ids)
        assert out["changed"]
        gate = _run("artifact", "gate", "--project", proj, "--engine")
        new = {f["check"] for f in gate["errors"] + gate["warnings"]
               if f.get("object", "").startswith("fsat")}
        assert new <= {"width_max", "width_wide"}, new
        # and the column turns with the band, not fanning: the stitch
        # direction's total turning along the satin (every second stitch,
        # so zig and zag compare alike) is about the band's own bend, ~40 deg.
        # Measured: 37 deg with these rungs, 104 with the rungs before P4-4
        # (two met on one edge and fanned the stitches); a fill gives none.
        from cli_anything_inkstitch.artifact.design_model import stitch_sequence
        pts = [p for path in stitch_sequence(proj)["blocks"][-1]["paths"] for p in path]
        long_ = [(a, b) for a, b in zip(pts, pts[1:]) if math.dist(a, b) > 3 * 96 / 25.4]
        ang = [math.atan2(b[1] - a[1], b[0] - a[0]) % math.pi for a, b in long_]
        turn = sum(min(abs(x - y), math.pi - abs(x - y)) for x, y in zip(ang[::2], ang[2::2]))
        assert math.degrees(turn) < 60, math.degrees(turn)
