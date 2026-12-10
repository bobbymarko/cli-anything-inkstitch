"""P1-23: troubleshoot issues name the element they belong to.

Known answer: troubleshoot on one element alone reports only that element's
issues (lib/extensions/base.py get_nodes walks the selection). The whole-
document run's positions are mapped to elements by svg/issue_owner.py and
must agree. docs/evidence/P1-23/ground_truth.py runs the same comparison on
every reference design (21/21).
"""

from __future__ import annotations

import json
import shutil

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover, run_extension_full
from cli_anything_inkstitch.cli import root as main
from cli_anything_inkstitch.svg import issue_owner
from cli_anything_inkstitch.svg.geometry import PIXELS_PER_MM, apply_matrix
from cli_anything_inkstitch.svg.validation import parse_validation_layer

NS = ('xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace" '
      'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"')

# mm-unit document (1 user unit = 1 mm = 3.78 px) with a translated, scaled
# group: the engine's positions are px after both transforms (rule 5).
MM_DOC = f"""<svg {NS} width="60mm" height="40mm" viewBox="0 0 60 40">
  <metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>
  <path id="bg" d="M2,2 H58 V38 H2 Z" fill="#336699"/>
  <g transform="translate(10,5) scale(2)">
    <path id="a" d="M2,2 L12,2 M2,4 L12,4" fill="none" stroke="#000000" stroke-width="0.1"
          inkstitch:satin_column="True"/>
    <path id="b" d="M2,8 L12,8 M2,10 L12,10" fill="none" stroke="#000000" stroke-width="0.1"
          inkstitch:satin_column="True"/>
  </g>
</svg>"""


def _root(text=MM_DOC):
    return etree.fromstring(text.encode())


class TestViewbox:
    def test_mm_document_scales_to_px(self):
        m = issue_owner.viewbox_matrix(_root())
        assert apply_matrix(m, 10, 0)[0] == pytest.approx(10 * PIXELS_PER_MM, rel=1e-6)

    def test_offset_viewbox_translates_first(self):
        r = _root(f'<svg {NS} width="100" height="100" viewBox="50 50 100 100"/>')
        assert apply_matrix(issue_owner.viewbox_matrix(r), 50, 50) == pytest.approx((0, 0))

    def test_meet_uses_the_smaller_scale(self):
        r = _root(f'<svg {NS} width="200" height="100" viewBox="0 0 100 100"/>')
        assert apply_matrix(issue_owner.viewbox_matrix(r), 100, 100) == pytest.approx((100, 100))


class TestNear:
    def _px(self, ux, uy):
        # a point given in group-local units -> engine px
        return ((10 + 2 * ux) * PIXELS_PER_MM, (5 + 2 * uy) * PIXELS_PER_MM)

    def test_point_on_a_transformed_rail_finds_it(self):
        x, y = self._px(7, 4)      # on a's second rail
        assert "a" in issue_owner.near(_root(), x, y)
        assert "b" not in issue_owner.near(_root(), x, y)

    def test_fill_area_also_contains_it(self):
        x, y = self._px(7, 4)
        assert set(issue_owner.near(_root(), x, y)) == {"a", "bg"}

    def test_control_ignoring_the_transforms_finds_nothing_there(self):
        # the same coordinates read as raw user units land elsewhere
        x, y = 7 * PIXELS_PER_MM, 4 * PIXELS_PER_MM
        assert "a" not in issue_owner.near(_root(), x, y)

    def test_selection_limits_candidates(self):
        x, y = self._px(7, 4)
        assert issue_owner.near(_root(), x, y, ids=["bg"]) == ["bg"]


class TestAttribute:
    def _issue(self, ux, uy, name="Satin has no rungs"):
        x, y = TestNear()._px(ux, uy)
        return {"name": name, "x": x, "y": y}

    def test_unique_hit_needs_no_engine(self):
        issues = [self._issue(7, 4)]
        issue_owner.attribute(_root(), issues, ids=["a", "b"])
        assert issues[0]["id"] == "a"

    def test_tie_settled_by_the_engine(self):
        issue = self._issue(7, 4)
        asked = []

        def confirm(eid):
            asked.append(eid)
            return [dict(issue)] if eid == "a" else []
        issues = [issue]
        issue_owner.attribute(_root(), issues, confirm=confirm, narrow=False)
        assert issues[0]["id"] == "a" and "id_candidates" not in issues[0]
        assert sorted(asked) == ["a", "bg"]

    def test_unconfirmed_tie_lists_candidates(self):
        issues = [self._issue(7, 4)]
        issue_owner.attribute(_root(), issues, narrow=False)
        assert issues[0]["id"] is None
        assert set(issues[0]["id_candidates"]) == {"a", "bg"}

    def test_nowhere_near_anything(self):
        issues = [{"name": "x", "x": -500.0, "y": -500.0}]
        issue_owner.attribute(_root(), issues)
        assert issues[0]["id"] is None and "id_candidates" not in issues[0]


class TestNarrowing:
    """P1-34: settle ties without the engine where its own code decides."""

    def _issue(self, name):
        return TestAttribute()._issue(7, 4, name)

    def _never(self, eid):
        raise AssertionError(f"confirming run for {eid}: the tie should be settled already")

    def test_satin_message_drops_the_fill_under_it(self):
        # "Satin has no rungs" is raised only by SatinColumn (mined table)
        issues = [self._issue("Satin has no rungs")]
        issue_owner.attribute(_root(), issues, confirm=self._never)
        assert issues[0]["id"] == "a"

    def test_fill_message_drops_the_satin_on_it(self):
        # the control: the same point, a FillStitch-only message -> the fill,
        # though the satin's outline carries the point and (b) would pick it
        issues = [self._issue("Small Fill")]
        issue_owner.attribute(_root(), issues, confirm=self._never)
        assert issues[0]["id"] == "bg"

    def test_unknown_message_falls_back_to_outline_over_area(self):
        issues = [self._issue("Some message the table does not know")]
        issue_owner.attribute(_root(), issues, confirm=self._never)
        assert issues[0]["id"] == "a"

    def test_engine_classes_follow_node_to_elements(self):
        r = _root()
        el = {e.get("id"): e for e in r.iter() if isinstance(e.tag, str)}
        assert "FillStitch" in issue_owner.engine_classes(el["bg"])
        a = issue_owner.engine_classes(el["a"])
        assert "SatinColumn" in a and "FillStitch" not in a
        # an element with no fill set gets SVG's default black fill
        bare = etree.fromstring(f'<svg {NS}><path id="p" d="M0,0 L1,1"/></svg>'.encode())[0]
        assert "FillStitch" in issue_owner.engine_classes(bare)

    @pytest.mark.skipif(not (__import__("pathlib").Path(__file__).parent.parent
                             / "inkstitch" / "lib" / "elements").exists(),
                        reason="inkstitch source checkout not present")
    def test_shipped_table_matches_a_fresh_extraction(self):
        import pathlib
        from cli_anything_inkstitch.schema.bootstrap import WARNING_OWNERS_PATH
        from cli_anything_inkstitch.schema.extract import warning_owner_table
        engine = pathlib.Path(__file__).parent.parent / "inkstitch"
        assert json.loads(WARNING_OWNERS_PATH.read_text()) == warning_owner_table(engine), (
            "schema/engine_warnings.json is stale: run `schema extract --write-clamp-table`")

    def test_table_knows_the_satin_messages(self):
        from cli_anything_inkstitch.schema.bootstrap import load_warning_owners
        owners = load_warning_owners()
        for name in ("Satin has no rungs", "Rail is a closed path",
                     "Satin has exactly two rungs", "Rung doesn't intersect rails"):
            assert owners[name] == ["SatinColumn"]
        assert owners["Small Fill"] == ["FillStitch"]


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestAgainstTheEngine:
    def _ground_truth(self, svg):
        binary = discover()
        truth = {}
        for eid in ("bg", "a", "b"):
            out, _ = run_extension_full(binary, "troubleshoot", str(svg), ids=[eid],
                                        capture_stdout=True)
            for i in parse_validation_layer(out)["issues"]:
                truth[(i["name"], round(i["x"], 2), round(i["y"], 2))] = eid
        return truth

    def test_validate_run_ids_match_per_element_runs(self, tmp_path):
        svg = tmp_path / "d.svg"
        svg.write_text(MM_DOC)
        truth = self._ground_truth(svg)
        assert len(truth) >= 2       # both rung-less satins warn
        proj = str(tmp_path / "p.json")
        CliRunner().invoke(main, ["--json", "document", "open", "--project", proj, "--svg", str(svg)])
        r = CliRunner().invoke(main, ["--json", "validate", "run", "--project", proj])
        assert r.exit_code == 0, r.output
        issues = json.loads(r.stdout)["issues"]
        assert issues
        for i in issues:
            assert i["id"] == truth[(i["name"], round(i["x"], 2), round(i["y"], 2))], i

    def test_export_engine_check_carries_ids(self, tmp_path):
        import tools_path  # noqa: F401
        import reference_designs as rd
        svg = tmp_path / "cap_logo.svg"
        shutil.copy(rd.FIXTURES / "cap_logo.svg", svg)
        proj = str(tmp_path / "p.json")
        CliRunner().invoke(main, ["--json", "document", "open", "--project", proj, "--svg", str(svg)])
        r = CliRunner().invoke(main, ["--json", "export", "file", "--project", proj, "--format", "dst",
                                      "--out", str(tmp_path / "x.dst")])
        assert r.exit_code == 0, r.output
        ids = sorted(i["id"] for i in json.loads(r.stdout)["engine_check"]["issues"])
        # ground truth from docs/evidence/P1-23/ground_truth.txt
        assert ids == ["logo_border", "text0_l1_c0", "text0_l2_c0"]
