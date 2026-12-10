"""P1-21: the hand-picked usual ranges, reviewed.

They warn, never refuse (schema/validate.py range_warnings). The reasons and
measurements sit beside each bound in schema/bootstrap.py and in
docs/evidence/P1-21/.
"""

from __future__ import annotations

import pathlib

import pytest

from cli_anything_inkstitch.schema.bootstrap import STITCH_TYPES, bootstrap_schema
from cli_anything_inkstitch.schema.validate import range_warnings

ENGINE = pathlib.Path(__file__).parent.parent / "inkstitch"


def _warns(st, name, value):
    return bool(range_warnings(bootstrap_schema()["stitch_types"][st], name, value))


@pytest.mark.parametrize("st,name,value,warns", [
    # the task's own example: 0.1 mm sewed 24388 stitches on a 30 mm square
    ("auto_fill", "max_stitch_length_mm", "0.1", True),
    ("auto_fill", "max_stitch_length_mm", "4", False),     # engine default
    ("auto_fill", "max_stitch_length_mm", "10", True),     # loose floats
    ("auto_fill", "row_spacing_mm", "0.15", True),
    ("auto_fill", "row_spacing_mm", "0.25", False),
    ("auto_fill", "row_spacing_mm", "1", True),
    ("auto_fill", "staggers", "1", True),
    ("auto_fill", "staggers", "6", False),
    ("running_stitch", "running_stitch_length_mm", "0.9", False),  # beaned lettering
    ("running_stitch", "running_stitch_length_mm", "0.3", True),
    ("running_stitch", "running_stitch_length_mm", "2.5", False),
    ("running_stitch", "repeats", "8", True),
    ("bean_stitch", "bean_stitch_repeats", "1", False),
    ("bean_stitch", "bean_stitch_repeats", "4", True),
    ("satin_column", "zigzag_spacing_mm", "0.2", True),
    ("satin_column", "zigzag_spacing_mm", "0.4", False),
    ("satin_column", "zigzag_spacing_mm", "1", True),
    ("zigzag_stitch", "zigzag_spacing_mm", "2", False),     # open decorative zigzag
    ("satin_column", "pull_compensation_mm", "0.4", False),
    ("satin_column", "pull_compensation_mm", "3", True),
    ("satin_column", "pull_compensation_mm", "-0.2", True),
])
def test_reviewed_range(st, name, value, warns):
    assert _warns(st, name, value) is warns


def test_fill_coverage_has_no_range_in_the_wrong_unit():
    spec = STITCH_TYPES["cross_stitch"]["params"]["fill_coverage"]
    assert "min" not in spec and "max" not in spec


def test_every_usual_range_sits_inside_the_engine_clamps():
    # a usual bound past an engine clamp would describe values that are refused
    s = bootstrap_schema()["stitch_types"]
    for st, body in s.items():
        for name, spec in body["params"].items():
            if "engine_min" in spec and "min" in spec:
                assert spec["min"] >= spec["engine_min"], (st, name)
            if "engine_max" in spec and "max" in spec:
                assert spec["max"] <= spec["engine_max"], (st, name)


# bean_stitch's 1–2 excludes the engine's param default 0 (which, on a bean
# stroke, means "not beaned"), so the extractor drops it; the bootstrap keeps it
# to warn about exactly that.
DROPPED_ON_PURPOSE = {("bean_stitch", "bean_stitch_repeats")}


@pytest.mark.skipif(not (ENGINE / "lib" / "elements").exists(),
                    reason="inkstitch source checkout not present")
def test_every_reviewed_range_contains_the_engine_default():
    # extract.py drops a usual range that excludes the mined default, so a
    # range failing this would silently vanish from the extracted schema
    from cli_anything_inkstitch.schema.extract import extract_schema
    mined = extract_schema(ENGINE)["stitch_types"]
    for st, body in STITCH_TYPES.items():
        target = st if st in mined else next(
            (n for n, m in mined.items() if m.get("legacy_alias_of") == st), None)
        if target is None:
            continue
        for name, bp in body["params"].items():
            if "min" not in bp and "max" not in bp:
                continue
            got = mined[target]["params"].get(name, {})
            if (st, name) in DROPPED_ON_PURPOSE:
                assert "min" not in got and "max" not in got
                continue
            assert got.get("min") == bp.get("min") and got.get("max") == bp.get("max"), (st, name)
