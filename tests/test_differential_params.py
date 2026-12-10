"""Differential stitch-plan tests: prove params actually reach the engine.

The engine fails silent — a wrong-format value produces a valid plan that
just ignores it (the join_style="miter" bug shipped this way). Success
signals prove nothing; these tests drive a param two ways and assert the
plans DIFFER, and that a known-invalid value matches the default's plan
(proving it was ignored). Binary-backed; skipped when Ink/Stitch isn't
installed.
"""

from __future__ import annotations

import hashlib
import json

import pytest
from lxml import etree

from cli_anything_inkstitch.artifact.design_model import (
    apply_edits,
    extract_stitch_blocks,
    stitch_plan_svg,
)
from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.project import ProjectFile
from cli_anything_inkstitch.svg.document import sha256_of

pytestmark = pytest.mark.skipif(discover() is None,
                                reason="Ink/Stitch binary not installed")


@pytest.fixture(autouse=True)
def real_schema():
    """conftest isolates the cache dir per test, which falls back to the
    bootstrap schema — but these tests exercise the mined read contracts
    (value_kind, dropdown indexes), so extract the real schema from the
    in-repo engine checkout into the isolated cache."""
    import pathlib
    src = pathlib.Path(__file__).parent.parent / "inkstitch"
    if not (src / "lib" / "elements").exists():
        pytest.skip("inkstitch source checkout not present")
    from cli_anything_inkstitch.schema.extract import extract_schema, write_cache
    write_cache(extract_schema(src))

SVG_TMPL = """<svg xmlns="http://www.w3.org/2000/svg"
     xmlns:inkstitch="http://inkstitch.org/namespace"
     xmlns:xlink="http://www.w3.org/1999/xlink"
     width="40mm" height="40mm" viewBox="0 0 40 40">
  <metadata><inkstitch_svg_version>3</inkstitch_svg_version></metadata>
  {body}
</svg>
"""

FILL_SQUARE = ('<path id="e" d="M5,5 L35,5 L35,35 L5,35 Z" fill="#ff0000" '
               'inkstitch:fill_method="auto_fill" inkstitch:angle="0"/>')

# ring: contour fill exercises join_style / contour_strategy
CONTOUR_RING = ('<path id="e" d="M5,5 L35,5 L35,35 L5,35 Z M12,12 L28,12 '
                'L28,28 L12,28 Z" fill="#ff0000" '
                'inkstitch:fill_method="contour_fill"/>')

SATIN = ('<path id="e" fill="none" stroke="#000" inkstitch:satin_column="True" '
         'd="M8,15 C16,11 24,11 32,15 M8,25 C16,29 24,29 32,25 '
         'M8,14 L8,26 M20,10 L20,30 M32,14 L32,26"/>')


def make_project(tmp_path, body):
    svg = tmp_path / "design.svg"
    svg.write_text(SVG_TMPL.format(body=body))
    proj_path = tmp_path / "design.inkstitch-cli.json"
    proj, _ = ProjectFile.load_or_create(str(proj_path))
    proj.svg_path = str(svg)
    proj.svg_sha256 = sha256_of(svg)
    proj.save()
    return str(proj_path)


def plan_hash(project) -> str:
    blocks = extract_stitch_blocks(stitch_plan_svg(project))
    return hashlib.sha256(json.dumps(blocks).encode()).hexdigest()


def set_param(project, name, value):
    apply_edits(project, [{"op": "set_attr", "id": "e",
                           "name": name, "value": value}])


def write_raw_attr(project, name, value):
    """Bypass validation — for planting known-INVALID values the way old
    sessions did, to prove the engine ignores them."""
    proj = ProjectFile.load(project)
    tree = etree.parse(proj.svg_path)
    elem = tree.getroot().find(".//*[@id='e']")
    elem.set(f"{{http://inkstitch.org/namespace}}{name}", value)
    tree.write(proj.svg_path)
    proj.svg_sha256 = sha256_of(proj.svg_path)
    proj.save()


class TestFillAngleDifferential:
    def test_angle_changes_plan(self, tmp_path):
        p = make_project(tmp_path, FILL_SQUARE)
        a = plan_hash(p)
        set_param(p, "angle", "90")
        assert plan_hash(p) != a


class TestDropdownIndexDifferential:
    def test_join_style_indexes_differ(self, tmp_path):
        # dropdowns store option INDEXES (get_int_param) — 0=Round, 2=Beveled
        p = make_project(tmp_path, CONTOUR_RING)
        set_param(p, "join_style", "0")
        round_plan = plan_hash(p)
        set_param(p, "join_style", "2")
        assert plan_hash(p) != round_plan

    def test_invalid_legacy_value_is_ignored(self, tmp_path):
        # the historical bug: "miter" parses as no int → engine uses the
        # default, byte-identical to writing nothing at all
        p = make_project(tmp_path, CONTOUR_RING)
        default_plan = plan_hash(p)
        write_raw_attr(p, "join_style", "miter")
        assert plan_hash(p) == default_plan


class TestComboValueDifferential:
    """fill_method is a combo: the engine stores the ParamOption id STRING
    (fill_stitch.py: get_param('fill_method', 'auto_fill')) and branches on
    it in to_stitch_groups; anything unrecognized falls through the elif
    chain into the auto-fill else — silently."""

    def test_fill_method_value_string_changes_plan(self, tmp_path):
        p = make_project(tmp_path, FILL_SQUARE)
        auto = plan_hash(p)
        set_param(p, "fill_method", "contour_fill")
        assert plan_hash(p) != auto

    def test_index_value_is_ignored(self, tmp_path):
        # writing '2' (the dropdown index convention) matches no method —
        # plan comes out byte-identical to the default, proving the engine
        # ignored it; this is why the validator rejects indexes for combos
        p = make_project(tmp_path, FILL_SQUARE)
        default_plan = plan_hash(p)
        write_raw_attr(p, "fill_method", "2")
        assert plan_hash(p) == default_plan

    def test_validated_write_stores_id_not_label(self, tmp_path):
        p = make_project(tmp_path, FILL_SQUARE)
        set_param(p, "fill_method", "Contour Fill")   # GUI label in
        proj = ProjectFile.load(p)
        tree = etree.parse(proj.svg_path)
        elem = tree.getroot().find(".//*[@id='e']")
        stored = elem.get("{http://inkstitch.org/namespace}fill_method")
        assert stored == "contour_fill"               # id string out


RUN_LINE = ('<path id="e" d="M5,20 C15,10 25,30 35,20" fill="none" '
            'stroke="#000" stroke-width="0.8"/>')


class TestSatinStartEndCommands:
    """SatinColumn reads starting_point/ending_point commands
    (satin_column.py start_point()/end_point() → _get_command_point('...')
    .target_point; the command wins over nearest-point routing) — so
    moving the marker between the column's ends must change the plan."""

    def test_moving_starting_point_changes_plan(self, tmp_path):
        p = make_project(tmp_path, SATIN)
        r = apply_edits(p, [{"op": "attach_command", "id": "e",
                             "command": "starting_point", "x": 8, "y": 15}])
        use_id = r["results"][0]["use_id"]
        left_start = plan_hash(p)
        apply_edits(p, [{"op": "move_command", "use_id": use_id,
                         "x": 32, "y": 25}])
        assert plan_hash(p) != left_start


class TestConvertElementEngine:
    """Engine-backed conversions: design_model convert_element shells out to
    the real extension and records a document_replace history entry."""

    def test_run_to_satin_and_undo(self, tmp_path):
        from cli_anything_inkstitch.artifact.design_model import (
            apply_history_step,
            read_design,
        )
        p = make_project(tmp_path, RUN_LINE)
        apply_edits(p, [{"op": "convert_element", "id": "e", "to": "satin"}])
        objs = read_design(p)["objects"]
        satins = [o for o in objs if o["kind"] == "satin"]
        assert satins, f"no satin after conversion: {[(o['id'], o['kind']) for o in objs]}"
        assert len(satins[0]["rails"]) == 2
        apply_history_step(p)   # undo the whole-document replace
        kinds = [o["kind"] for o in read_design(p)["objects"]]
        assert kinds == ["run"]


class TestMultiValueDifferential:
    def test_per_side_pull_compensation_differs(self, tmp_path):
        # engine reads a space-separated per-side list (get_split_float_param)
        p = make_project(tmp_path, SATIN)
        base = plan_hash(p)
        set_param(p, "pull_compensation_mm", "1 3")
        asym = plan_hash(p)
        assert asym != base
        set_param(p, "pull_compensation_mm", "3 1")
        assert plan_hash(p) not in (base, asym)   # sides are independent


def _fill_extent(tmp_path, attrs: dict, angle=0, method="auto_fill"):
    """(width, height, stitches) of the stitched area of a 30 x 30 mm fill (1 unit = 1 mm),
    underlay off so the extent is the top rows' ends."""
    extra = " ".join(f'inkstitch:{k}="{v}"' for k, v in attrs.items())
    body = (f'<path id="e" d="M5,5 L35,5 L35,35 L5,35 Z" fill="#ff0000" '
            f'inkstitch:fill_method="{method}" inkstitch:angle="{angle}" '
            f'inkstitch:fill_underlay="False" {extra}/>')
    p = make_project(tmp_path, body)
    blocks = extract_stitch_blocks(stitch_plan_svg(p))["blocks"]
    pts = [q for b in blocks for path in b["paths"] for q in path]
    xs, ys = [q[0] for q in pts], [q[1] for q in pts]
    return max(xs) - min(xs), max(ys) - min(ys), len(pts), min(xs), max(xs)


class TestFillPullCompensation:
    """P1-3: tatami fill pull compensation (lib/elements/fill_stitch.py pull_compensation_px /
    pull_compensation_percent -> lib/stitches/tatami_fill.py adjust_shape_for_pull_compensation)
    lengthens each ROW at both ends; expand_mm grows the whole shape. Measured on a 30 mm square;
    the default's 30.0 x 30.0 mm is the known answer that checks the measurement itself.

    Any non-zero pull comp also rebuilds the shape from its rows buffered by row_spacing/2 + 0.01
    (0.135 mm at the default 0.25 mm), so each row end moves out by about that much on top of the
    value; the bounds below allow for it."""

    def test_control_is_the_drawn_square(self, tmp_path):
        w, h, *_ = _fill_extent(tmp_path, {})
        assert abs(w - 30) < 0.05 and abs(h - 30) < 0.05

    @pytest.mark.parametrize("angle,grows", [(0, "w"), (90, "h")])
    def test_rows_lengthen_along_the_stitch_direction_only(self, tmp_path, angle, grows):
        w, h, *_ = _fill_extent(tmp_path, {"pull_compensation_mm": "0.5"}, angle=angle)
        along, across = (w, h) if grows == "w" else (h, w)
        assert 31.0 < along < 31.4          # 30 + 2 x (0.5 + ~0.135)
        assert across < 30.05               # rows don't spread sideways

    def test_two_values_are_one_per_side(self, tmp_path):
        _w, _h, _n, x0, x1 = _fill_extent(tmp_path, {"pull_compensation_mm": "1 0"})
        assert 5 - x0 > 1.0 and x1 - 35 < 0.2

    def test_negative_is_clamped_to_zero(self, tmp_path):
        # np.maximum(..., 0): a negative value can't shrink a fill -- that's expand_mm's job
        (tmp_path / "a").mkdir()
        (tmp_path / "b").mkdir()
        assert _fill_extent(tmp_path / "a", {"pull_compensation_mm": "-0.5"}) == \
            _fill_extent(tmp_path / "b", {})

    def test_percent_scales_with_row_length(self, tmp_path):
        w, *_ = _fill_extent(tmp_path, {"pull_compensation_percent": "10"})
        assert 36.0 < w < 36.5              # 30 + 2 x (10 % of 30 + ~0.135)

    def test_expand_moves_every_side(self, tmp_path):
        w, h, *_ = _fill_extent(tmp_path, {"expand_mm": "-0.5"})
        assert abs(w - 29) < 0.05 and abs(h - 29) < 0.05

    def test_contour_fill_ignores_it(self, tmp_path):
        # select_items limits it to tatami_fill; params set refuses it there, so plant it raw
        (tmp_path / "a").mkdir()
        (tmp_path / "b").mkdir()
        assert _fill_extent(tmp_path / "a", {"pull_compensation_mm": "0.5"}, method="contour_fill") == \
            _fill_extent(tmp_path / "b", {}, method="contour_fill")
