"""P1-6b: param range checks come from the engine's own clamps.

`@param` declares no min/max (lib/elements/element.py Param). The engine's real
limits are the clamps in each reading property, e.g. lib/elements/
fill_stitch.py FillStitch.row_spacing:
    return max(self.get_float_param("row_spacing_mm", 0.25), 0.1 * PIXELS_PER_MM)
A value past one is silently stitched as the bound. schema/extract.py
_engine_clamps mines them as engine_min / engine_max; `params set` and
`validate static` refuse values past them and only warn outside the
hand-picked usual range (min / max).
"""

from __future__ import annotations

import ast
import json
import pathlib

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root as main
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.schema.extract import _engine_clamps
from cli_anything_inkstitch.schema.validate import range_warnings, validate_param

ENGINE = pathlib.Path(__file__).parent.parent / "inkstitch"
needs_source = pytest.mark.skipif(not (ENGINE / "lib" / "elements").exists(),
                                  reason="inkstitch source checkout not present")


def _clamps(src: str, name: str) -> dict:
    fn = ast.parse(src).body[0]
    return _engine_clamps(fn, name)


class TestClampMining:
    """The AST shapes the engine uses, on synthetic source (no engine needed)."""

    def test_max_with_px_constant_is_converted_back_to_mm(self):
        src = ("def row_spacing(self):\n"
               "    return max(self.get_float_param('row_spacing_mm', 0.25),"
               " 0.1 * PIXELS_PER_MM)\n")
        assert _clamps(src, "row_spacing_mm") == {"engine_min": 0.1}

    def test_bare_px_constant_on_mm_param_is_tiny_in_mm(self):
        # max(get_float_param('zigzag_spacing_mm'), 0.01): the getter already
        # returns px, so the bound is 0.01 px, not 0.01 mm
        src = ("def z(self):\n"
               "    return max(self.get_float_param('zigzag_spacing_mm', 0.4), 0.01)\n")
        assert _clamps(src, "zigzag_spacing_mm") == {"engine_min": 0.00264583}

    def test_unitless_param_is_not_scaled(self):
        src = "def r(self):\n    return max(1, self.get_int_param('repeats', 1))\n"
        assert _clamps(src, "repeats") == {"engine_min": 1.0}

    def test_nested_min_max_gives_both_bounds(self):
        src = ("def p(self):\n"
               "    return min(100, max(0, self.get_float_param('pos', 50)))\n")
        assert _clamps(src, "pos") == {"engine_min": 0.0, "engine_max": 100.0}

    def test_clamp_through_a_local_name(self):
        src = ("def a(self):\n"
               "    angle = self.get_float_param('zigzag_angle', 0)\n"
               "    return max(-89, min(89, angle))\n")
        assert _clamps(src, "zigzag_angle") == {"engine_min": -89.0, "engine_max": 89.0}

    def test_comprehension_clamp_applies_per_value(self):
        src = ("def l(self):\n"
               "    return [max(value, 0.01) for value in "
               "self.get_multiple_float_param('running_stitch_length_mm', '2.5')]\n")
        assert _clamps(src, "running_stitch_length_mm") == {"engine_min": 0.00264583}

    def test_np_maximum_with_tuple_bound(self):
        src = ("def m(self):\n"
               "    return np.maximum(self.get_split_float_param('meander_scale_percent',"
               " (100, 100)), (1, 1)) / 100\n")
        assert _clamps(src, "meander_scale_percent") == {"engine_min": 1.0}

    def test_non_constant_bound_is_not_a_clamp(self):
        # satin_column.py min_random_split_length: bounded by another param
        src = ("def s(self):\n"
               "    return min(self.max_stitch_length_px,"
               " self.get_float_param('min_random_split_length_mm', 1))\n")
        assert _clamps(src, "min_random_split_length_mm") == {}

    def test_unclamped_getter_has_no_bounds(self):
        src = "def a(self):\n    return self.get_float_param('angle', 0)\n"
        assert _clamps(src, "angle") == {}


@needs_source
class TestMinedFromEngine:
    @pytest.fixture
    def schema(self):
        from cli_anything_inkstitch.schema.extract import extract_schema
        return extract_schema(ENGINE)

    def test_row_spacing_minimum_cites_its_reader(self, schema):
        spec = schema["stitch_types"]["auto_fill"]["params"]["row_spacing_mm"]
        assert spec["engine_min"] == 0.1
        assert spec["engine_clamp_source"].startswith("lib/elements/fill_stitch.py:")
        assert spec["engine_clamp_source"].endswith("FillStitch.row_spacing")

    def test_fill_pull_comp_is_clamped_but_satin_is_not(self, schema):
        # fill: np.maximum(..., 0) (FillStitch.pull_compensation_px);
        # satin: negative pull comp narrows the column — legal
        fill = schema["stitch_types"]["auto_fill"]["params"]["pull_compensation_mm"]
        satin = schema["stitch_types"]["satin_column"]["params"]["pull_compensation_mm"]
        assert fill["engine_min"] == 0.0
        assert "engine_min" not in satin

    def test_zigzag_angle_both_bounds(self, schema):
        spec = schema["stitch_types"]["zigzag_stitch"]["params"]["zigzag_angle"]
        assert (spec["engine_min"], spec["engine_max"]) == (-89.0, 89.0)

    def test_bootstrap_range_that_excludes_the_engine_default_is_dropped(self, schema):
        # bootstrap had cross_stitch fill_coverage 0.1–1.0; the engine reads an
        # int percent, default 50 — that range refused the engine's own default
        spec = schema["stitch_types"]["cross_stitch"]["params"]["fill_coverage"]
        assert spec["default"] == 50
        assert "max" not in spec
        assert validate_param(schema["stitch_types"]["cross_stitch"],
                              "fill_coverage", "50") == "50"

    def test_renamed_type_gets_its_legacy_names_usual_range(self, schema):
        # v3.3.0 renamed auto_fill -> tatami_fill; the hand-picked ranges were
        # keyed by the old name, so tatami_fill used to get none at all
        a = schema["stitch_types"]["auto_fill"]["params"]["row_spacing_mm"]
        t = schema["stitch_types"]["tatami_fill"]["params"]["row_spacing_mm"]
        assert (t["min"], t["max"]) == (a["min"], a["max"])
        assert range_warnings(schema["stitch_types"]["tatami_fill"], "row_spacing_mm", "6")

    def test_every_mined_bound_is_numeric_and_cited(self, schema):
        n = 0
        for st in schema["stitch_types"].values():
            for spec in st["params"].values():
                for key in ("engine_min", "engine_max"):
                    if key in spec:
                        n += 1
                        assert isinstance(spec[key], float)
                        assert spec["engine_clamp_source"].startswith("lib/elements/")
        assert n > 20


class TestValidateParam:
    ST = {"params": {
        "row_spacing_mm": {"type": "float", "value_kind": "float",
                           "min": 0.05, "max": 5.0, "engine_min": 0.1,
                           "engine_clamp_source": "lib/elements/fill_stitch.py:378 "
                                                  "FillStitch.row_spacing"},
        "pull_compensation_mm": {"type": "float", "value_kind": "multi_float",
                                 "engine_min": 0.0},
        "zigzag_angle": {"type": "float", "engine_min": -89.0, "engine_max": 89.0},
    }}

    def test_below_engine_min_refused_with_citation(self):
        with pytest.raises(UserError) as exc:
            validate_param(self.ST, "row_spacing_mm", "-1")
        msg = str(exc.value)
        assert "engine's minimum 0.1" in msg and "FillStitch.row_spacing" in msg

    def test_at_engine_min_accepted(self):
        assert validate_param(self.ST, "row_spacing_mm", "0.1") == "0.1"

    def test_above_engine_max_refused(self):
        with pytest.raises(UserError, match="engine's maximum 89"):
            validate_param(self.ST, "zigzag_angle", "120")

    def test_per_side_value_checked_individually(self):
        with pytest.raises(UserError):
            validate_param(self.ST, "pull_compensation_mm", "0.2 -0.1")

    def test_outside_usual_range_is_written_with_warning(self):
        assert validate_param(self.ST, "row_spacing_mm", "6") == "6"
        (w,) = range_warnings(self.ST, "row_spacing_mm", "6")
        assert "usual range 0.05–5" in w and "not an engine limit" in w

    def test_inside_usual_range_no_warning(self):
        assert range_warnings(self.ST, "row_spacing_mm", "0.3") == []


# ---- CLI surface ------------------------------------------------------------------

SVG = """<svg xmlns="http://www.w3.org/2000/svg"
     xmlns:inkstitch="http://inkstitch.org/namespace"
     width="40mm" height="40mm" viewBox="0 0 40 40">
  <path id="e" d="M5,5 L35,5 L35,35 L5,35 Z" fill="#ff0000"
        inkstitch:fill_method="auto_fill" {attrs}/>
</svg>
"""


@pytest.fixture
def mined_schema():
    if not (ENGINE / "lib" / "elements").exists():
        pytest.skip("inkstitch source checkout not present")
    from cli_anything_inkstitch.schema.extract import extract_schema, write_cache
    write_cache(extract_schema(ENGINE))


def _project(tmp_path, attrs=""):
    svg = tmp_path / "d.svg"
    svg.write_text(SVG.format(attrs=attrs))
    proj = str(tmp_path / "d.inkstitch-cli.json")
    r = CliRunner().invoke(main, ["--json", "document", "open", "--project", proj,
                                  "--svg", str(svg)])
    assert r.exit_code == 0, r.output
    return proj, svg


def _cli(*args):
    return CliRunner().invoke(main, ["--json", *args])


@pytest.mark.usefixtures("mined_schema")
class TestCli:
    def test_params_set_refuses_value_the_engine_would_clamp(self, tmp_path):
        proj, svg = _project(tmp_path)
        r = _cli("params", "set", "--project", proj, "--id", "e",
                 "--row-spacing-mm", "-1")
        assert r.exit_code == 1
        assert "engine's minimum 0.1" in r.output
        assert "row_spacing_mm" not in svg.read_text()

    def test_params_set_writes_unusual_value_with_warning(self, tmp_path):
        proj, svg = _project(tmp_path)
        r = _cli("params", "set", "--project", proj, "--id", "e",
                 "--row-spacing-mm", "6")
        assert r.exit_code == 0, r.output
        payload = json.loads(r.stdout)
        (w,) = payload["range_warnings"]
        assert w["param"] == "row_spacing_mm" and w["value"] == "6"
        assert 'row_spacing_mm="6"' in svg.read_text()

    def test_params_set_normal_value_has_no_warning(self, tmp_path):
        proj, _ = _project(tmp_path)
        r = _cli("params", "set", "--project", proj, "--id", "e",
                 "--row-spacing-mm", "0.3")
        assert r.exit_code == 0, r.output
        assert "range_warnings" not in json.loads(r.stdout)

    def test_validate_static_flags_hand_edited_values(self, tmp_path):
        proj, _ = _project(tmp_path, 'inkstitch:row_spacing_mm="-1" '
                                     'inkstitch:max_stitch_length_mm="12"')
        r = _cli("validate", "static", "--project", proj)
        payload = json.loads(r.stdout)
        by_param = {i.get("param"): i for i in payload["issues"] if i.get("param")}
        assert by_param["row_spacing_mm"]["severity"] == "error"
        assert by_param["row_spacing_mm"]["type"] == "invalid_param_value"
        assert by_param["max_stitch_length_mm"]["severity"] == "warning"
        assert by_param["max_stitch_length_mm"]["type"] == "unusual_param_value"
        assert payload["ok"] is False

    def test_validate_static_clean_values_ok(self, tmp_path):
        proj, _ = _project(tmp_path, 'inkstitch:row_spacing_mm="0.3"')
        payload = json.loads(_cli("validate", "static", "--project", proj).stdout)
        assert not [i for i in payload["issues"] if i.get("param")]


# ---- behavioural proof: the mined bound IS the engine's clamp -----------------------

@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
@pytest.mark.usefixtures("mined_schema")
class TestClampIsReal:
    """A value below engine_min stitches exactly like engine_min (so refusing it
    loses nothing), while engine_min vs a larger value differ (control)."""

    def _plan(self, tmp_path, name, value):
        import hashlib

        from cli_anything_inkstitch.artifact.design_model import (
            extract_stitch_blocks, stitch_plan_svg)
        d = tmp_path / f"{name}_{value}"
        d.mkdir()
        proj, svg = _project(d)
        tree = etree.parse(str(svg))
        tree.getroot().find(".//*[@id='e']").set(
            f"{{http://inkstitch.org/namespace}}{name}", value)
        tree.write(str(svg))
        from cli_anything_inkstitch.project import ProjectFile
        from cli_anything_inkstitch.svg.document import sha256_of
        p = ProjectFile.load(proj)
        p.svg_sha256 = sha256_of(svg)
        p.save()
        blocks = extract_stitch_blocks(stitch_plan_svg(proj))
        return hashlib.sha256(json.dumps(blocks).encode()).hexdigest()

    def test_row_spacing_below_minimum_stitches_as_minimum(self, tmp_path):
        below = self._plan(tmp_path, "row_spacing_mm", "-1")
        at = self._plan(tmp_path, "row_spacing_mm", "0.1")
        control = self._plan(tmp_path, "row_spacing_mm", "0.4")
        assert below == at
        assert at != control

    def test_fill_negative_pull_comp_stitches_as_zero(self, tmp_path):
        neg = self._plan(tmp_path, "pull_compensation_mm", "-0.5")
        zero = self._plan(tmp_path, "pull_compensation_mm", "0")
        control = self._plan(tmp_path, "pull_compensation_mm", "0.5")
        assert neg == zero
        assert zero != control
