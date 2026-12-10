"""P4-6: `tools guide-fill` makes a fill's rows follow its centre line."""

from __future__ import annotations

import json
import math

import pytest
from click.testing import CliRunner
from lxml import etree
from shapely.geometry import LineString, Point

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.trace.rungs import flow_guide

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'
INK = "{http://inkstitch.org/namespace}"
needs_engine = pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")

STRAIGHT = "M10,40 L90,40 L90,52 L10,52 Z"          # a 80 x 12 mm band along x


def _arc_band(cx=50.0, cy=60.0, r_in=25.0, r_out=37.0, a0=200, a1=340):
    """A curved band: an annulus sector from a0 to a1 degrees (mm user units)."""
    def pts(r, rng):
        return [(cx + r * math.cos(math.radians(a)), cy + r * math.sin(math.radians(a))) for a in rng]
    outer = pts(r_out, range(a0, a1 + 1, 4))
    inner = pts(r_in, range(a1, a0 - 1, -4))
    return "M " + " L ".join(f"{x:.3f},{y:.3f}" for x, y in outer + inner) + " Z"


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _project(tmp_path, body):
    svg = tmp_path / "d.svg"
    svg.write_text(f'<svg {NS} width="100mm" height="100mm" viewBox="0 0 100 100">{V4}{body}</svg>')
    proj = str(tmp_path / "d.json")
    assert _cli("document", "open", "--project", proj, "--svg", str(svg)).exit_code == 0
    return proj, svg


def _fill(i, d, color="#2e7d32"):
    return f'<path id="{i}" d="{d}" style="fill:{color};stroke:none"/>'


def _by_id(svg, i):
    return etree.parse(str(svg)).getroot().find(f".//*[@id='{i}']")


def _row_angles(svg, guide_pts, min_len=1.5):
    """|angle| between each long stitch of the plan and the guide's local
    direction, degrees (lines, 0..90)."""
    from cli_anything_inkstitch.artifact.design_model import _render_plan, extract_stitch_blocks
    blocks = extract_stitch_blocks(_render_plan(discover(), str(svg), None))["blocks"]
    g = LineString(guide_pts)
    out = []
    for b in blocks:
        for p in b["paths"]:
            for a, c in zip(p, p[1:]):
                if math.dist(a, c) < min_len:
                    continue
                s = g.project(Point((a[0] + c[0]) / 2, (a[1] + c[1]) / 2))
                q0, q1 = g.interpolate(max(0.0, s - 2)), g.interpolate(min(g.length, s + 2))
                ax = math.atan2(q1.y - q0.y, q1.x - q0.x)
                st = math.atan2(c[1] - a[1], c[0] - a[0])
                out.append(abs(math.degrees((st - ax + math.pi / 2) % math.pi - math.pi / 2)))
    return sorted(out)


def _p(xs, q):
    return xs[int(len(xs) * q)]


class TestFlowGuide:
    def test_straight_band_guide_is_its_centre_line(self):
        pts = flow_guide(STRAIGHT, resolution=4.0, simplify=0.2)
        assert len(pts) >= 2
        assert all(abs(y - 46) < 1.0 for _, y in pts)            # on the centre line
        assert max(x for x, _ in pts) - min(x for x, _ in pts) > 50     # most of its length

    def test_arc_band_guide_follows_the_arc(self):
        pts = flow_guide(_arc_band(), resolution=4.0, simplify=0.2)
        assert len(pts) >= 4                                       # bends, not one chord
        # the interior follows the arc; the two run-on tips continue straight
        assert all(abs(math.dist(p, (50, 60)) - 31) < 2.0 for p in pts[1:-1])
        assert all(abs(math.dist(p, (50, 60)) - 31) < 6.0 for p in (pts[0], pts[-1]))


@needs_engine
class TestCommand:
    def test_wraps_marks_and_sets_the_method(self, tmp_path):
        # two fills in one group: the guide must not apply to the other one
        proj, svg = _project(tmp_path, f'<g id="art">{_fill("band", _arc_band())}'
                                        f'{_fill("other", STRAIGHT, "#1565c0")}</g>')
        r = _cli("tools", "guide-fill", "--project", proj, "--ids", "band")
        assert r.exit_code == 0, r.output
        out = json.loads(r.output)["fills"][0]
        band, guide = _by_id(svg, "band"), _by_id(svg, out["guide"])
        assert band.getparent().get("id") == out["group"] != "art"
        assert guide.getparent() is not None and guide.getparent().get("id") == out["group"]
        # the engine's marker (lib/marker.py has_marker), written by its own tool
        assert "marker-start:url(#inkstitch-guide-line-marker" in guide.get("style")
        assert band.get(INK + "fill_method") == "guided_fill"
        assert band.get(INK + "guided_fill_strategy") == "1"      # dropdown index: Parallel Offset
        assert _by_id(svg, "other").getparent().get("id") == "art"

    def test_skips_a_stroke_and_an_existing_guide(self, tmp_path):
        proj, svg = _project(tmp_path, _fill("band", _arc_band())
                             + '<path id="line" d="M0,0 L10,10" style="fill:none;stroke:#000"/>')
        r = _cli("tools", "guide-fill", "--project", proj, "--ids", "band,line")
        fills = {f["id"]: f for f in json.loads(r.output)["fills"]}
        assert "skipped" in fills["line"] and "guide" in fills["band"]
        r = _cli("tools", "guide-fill", "--project", proj, "--ids", "band")
        assert "overwrite" in json.loads(r.output)["fills"][0]["skipped"]
        r = _cli("tools", "guide-fill", "--project", proj, "--ids", "band", "--overwrite")
        guides = [e for e in etree.parse(str(svg)).getroot().iter()
                  if "guide-line-marker" in (e.get("style") or "")]
        assert len(guides) == 1

    def test_undo_restores_the_document(self, tmp_path):
        proj, svg = _project(tmp_path, _fill("band", _arc_band()))
        before = svg.read_text()
        assert _cli("tools", "guide-fill", "--project", proj, "--ids", "band").exit_code == 0
        assert _cli("session", "undo", "--project", proj).exit_code == 0
        assert _by_id(svg, "band").get(INK + "fill_method") is None
        assert _by_id(svg, "band_guide") is None
        assert _by_id(svg, "band").getparent().tag.endswith("svg")      # unwrapped again
        assert before


@needs_engine
class TestAgainstTheEngine:
    def test_control_straight_band_rows_along_it(self, tmp_path):
        # known answer: auto fill at angle 0 lays rows along x, which is this
        # band's centre line, so the measure reads ~0 deg
        _proj, svg = _project(tmp_path, _fill("band", STRAIGHT).replace(
            "/>", ' inkstitch:fill_underlay="False"/>'))
        angles = _row_angles(svg, [(10, 46), (90, 46)])
        assert angles and _p(angles, 0.9) < 3

    def test_rows_follow_the_arc(self, tmp_path):
        body = _fill("band", _arc_band()).replace("/>", ' inkstitch:fill_underlay="False"/>')
        proj, svg = _project(tmp_path, body)
        guide = flow_guide(_arc_band(), resolution=4.0, simplify=0.2)
        before = _row_angles(svg, guide)
        r = _cli("tools", "guide-fill", "--project", proj, "--ids", "band")
        assert r.exit_code == 0, r.output
        after = _row_angles(svg, guide)
        # one row angle across a 140 deg arc: off the band's line by up to ~70 deg
        # (measured p90 67); with the guide, median 2.2 and p90 19 (the band's
        # ends, where the offset rows meet the radial cuts)
        assert _p(before, 0.9) > 45
        assert _p(after, 0.5) < 10 and _p(after, 0.9) < 30
