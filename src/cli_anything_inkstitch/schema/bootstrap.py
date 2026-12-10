"""Hardcoded minimal stitch-type schema.

This is the v0.1 fallback used when no extracted schema cache exists.
SPEC.md §3 describes the install-time extractor that should replace this with
the full schema mined from inkstitch's element classes + INX templates.

Param values here come from inkstitch.org/namespace/ and the brief — they
are *correct for the documented set* but not exhaustive (the live element
classes have many more params).
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

# Each stitch type has:
#   defining_attribute: the inkstitch:* attr that "marks" this stitch type
#                       (None means any unmarked element with matching geometry)
#   geometry_requirements: list of strings describing what the SVG element needs
#   params: dict of param_name -> {type, default, min, max, unit, gui_text, description, enum?}

# Usual ranges ("min"/"max" below) — reviewed in P1-21, evidence in
# docs/evidence/P1-21/ (measure.py: engine stitch output at each value).
# They are NOT engine limits (those are the mined engine_min/engine_max, which
# refuse): a value outside one is written with a range_warning meaning
# "double-check this". Every bound is a tunable starting point with its
# reason beside it; "skill" = skills/embroidery-digitization/SKILL.md.

_FLOAT = "float"
_BOOL = "boolean"
_INT = "int"
_STR = "string"

STITCH_TYPES: dict[str, dict] = {
    "auto_fill": {
        "defining_attribute": {"name": "auto_fill", "value": "True"},
        "geometry_requirements": ["closed_filled_path"],
        "params": {
            "auto_fill":             {"type": _BOOL,  "default": True},
            "angle":                 {"type": _FLOAT, "default": 0.0,   "unit": "deg",
                                       "gui_text": "Angle of lines of stitches"},
            "expand_mm":             {"type": _FLOAT, "default": 0.0,   "unit": "mm",
                                       "gui_text": "Expand"},
            # 1.5–7.0: on a 30 mm square the engine default (4 mm) sews 1531
            # stitches; 1.5 mm sews 3571 (2.3x), 1 mm 5131, 0.1 mm 24388 (16x,
            # all needle holes). Above ~7 mm a stitch is a loose float that
            # snags (the skill's satin "ropes" from 8 mm for the same reason).
            "max_stitch_length_mm":  {"type": _FLOAT, "default": 3.0,   "unit": "mm", "min": 1.5, "max": 7.0,
                                       "gui_text": "Maximum fill stitch length"},
            # 0.2–0.6: the skill's span from heavy coverage (0.20–0.25) to
            # light/show-through (0.4–0.6). Measured: 0.15 mm sews 1.6x the
            # stitches of 0.25; past 0.6 the fabric shows between rows.
            "row_spacing_mm":        {"type": _FLOAT, "default": 0.25,  "unit": "mm", "min": 0.2, "max": 0.6,
                                       "gui_text": "Spacing between rows"},
            "running_stitch_length_mm": {"type": _FLOAT, "default": 1.5, "unit": "mm",
                                       "gui_text": "Running stitch length"},
            # 3–8: skill — default 4, raise to 5–8 for dense fabric; 2–3
            # "almost never useful" (visible slots). 3 is kept usual so only
            # the clearly slotting 1–2 and past-advice >8 warn.
            "staggers":              {"type": _INT,   "default": 4,     "min": 3, "max": 8,
                                       "gui_text": "Stagger rows this many times before repeating"},
            # P3-4: tatami fill reads both (lib/elements/fill_stitch.py
            # FillStitch.pull_compensation_px / pull_compensation_percent,
            # get_split_*: "a b" sets each end; negatives clamp to 0). The read
            # contract (type, value kind) comes from engine_params.json.
            "pull_compensation_mm":  {"type": _FLOAT, "default": 0.0, "unit": "mm",
                                       "gui_text": "Pull compensation"},
            "pull_compensation_percent": {"type": _FLOAT, "default": 0.0, "unit": "%",
                                       "gui_text": "Pull compensation percentage"},
            "fill_underlay":         {"type": _BOOL,  "default": False, "gui_text": "Fill underlay"},
            "fill_underlay_angle":   {"type": _STR,   "default": "",    "gui_text": "Fill underlay angle (comma-separated for multiple)"},
            "fill_underlay_inset_mm":{"type": _FLOAT, "default": 0.0,   "unit": "mm"},
            "fill_underlay_max_stitch_length_mm": {"type": _FLOAT, "default": 3.0, "unit": "mm"},
            "fill_underlay_row_spacing_mm": {"type": _FLOAT, "default": 1.5, "unit": "mm"},
            "ties":                  {"type": _BOOL,  "default": True,  "gui_text": "Lock stitches"},
            "stroke_first":          {"type": _BOOL,  "default": False},
        },
    },
    "legacy_fill": {
        # fill_method="legacy_fill" (lib/elements/fill_stitch.py
        # FillStitch.fill_method). Not auto_fill="False": since svg version 4
        # the engine reads no auto_fill attr and only lib/update.py
        # _update_to_four converts it, for documents stamped older — on a
        # current document it sewed tatami (tests/test_stitch_type_definers.py).
        "defining_attribute": {"name": "fill_method", "value": "legacy_fill"},
        "geometry_requirements": ["closed_filled_path"],
        "params": {
            "fill_method":           {"type": _STR,   "default": "legacy_fill"},
            "angle":                 {"type": _FLOAT, "default": 0.0, "unit": "deg"},
            "flip":                  {"type": _BOOL,  "default": False},
            "max_stitch_length_mm":  {"type": _FLOAT, "default": 3.0, "unit": "mm"},
            "row_spacing_mm":        {"type": _FLOAT, "default": 0.25, "unit": "mm"},
            "end_row_spacing_mm":    {"type": _FLOAT, "default": 0.25, "unit": "mm"},
            "staggers":              {"type": _INT,   "default": 4, "min": 3, "max": 8},  # as auto_fill
        },
    },
    "running_stitch": {
        "defining_attribute": None,
        "geometry_requirements": ["stroke"],
        "params": {
            # 0.8–5.0: the skill beans small lettering at ~0.9 mm, so 0.8 is
            # the shortest deliberate use; at 0.5 mm a 30 mm line sews 3.3x
            # the stitches of 2.5 and the engine floors stitches near 0.2 mm.
            # Long values only lengthen straight runs — on a 5 mm-radius curve
            # the engine's tolerance holds stitches to 2.8 mm whatever is set
            # — and a single thread over 5 mm lies loose on the fabric.
            "running_stitch_length_mm": {"type": _FLOAT, "default": 1.5, "unit": "mm", "min": 0.8, "max": 5.0,
                                          "gui_text": "Running stitch length"},
            # 1–4: every repeat sews back into the same needle holes; past 4
            # passes the stacked thread is better done as bean/satin. No
            # sew-out behind the 4 yet.
            "repeats":               {"type": _INT,   "default": 1, "min": 1, "max": 4,
                                       "gui_text": "Times to run down and back"},
            # 0–2: 1 = the skill's "3-pass" bean, 2 = 5 threads per hole;
            # 3+ puts 7+ threads through each hole.
            "bean_stitch_repeats":   {"type": _INT,   "default": 0, "min": 0, "max": 2},
            "ties":                  {"type": _BOOL,  "default": True},
        },
    },
    "bean_stitch": {
        # A bean stitch is a running stitch with bean_stitch_repeats set
        # (lib/elements/stroke.py Stroke.running_stitch -> do_bean_repeats).
        # There is no "bean_stitch" stroke_method: an old entry here wrote
        # one, which the engine sews as a plain running stitch (P1-37).
        "defining_attribute": {"name": "bean_stitch_repeats", "value": "1"},
        "geometry_requirements": ["stroke"],
        "params": {
            "stroke_method":         {"type": _STR,   "default": "running_stitch"},
            "running_stitch_length_mm": {"type": _FLOAT, "default": 1.5, "unit": "mm"},
            "bean_stitch_repeats":   {"type": _INT,   "default": 1, "min": 1, "max": 2},  # as running_stitch
            "ties":                  {"type": _BOOL,  "default": True},  # as running_stitch
            "repeats":               {"type": _INT,   "default": 1, "min": 1, "max": 4},  # as running_stitch
        },
    },
    "zigzag_stitch": {
        "defining_attribute": {"name": "stroke_method", "value": "zigzag_stitch"},
        "geometry_requirements": ["stroke"],
        "params": {
            "stroke_method":         {"type": _STR,   "default": "zigzag_stitch"},
            "satin_column":          {"type": _BOOL,  "default": False},
            # 0.3–5.0: below 0.3 thread builds up (skill, satin spacing). A
            # stroke zigzag is often a deliberately open decorative line, so
            # the satin "gaps above 0.6" rule does not apply; 5 is unreviewed.
            "zigzag_spacing_mm":     {"type": _FLOAT, "default": 0.4, "unit": "mm", "min": 0.3, "max": 5.0},
            "running_stitch_length_mm": {"type": _FLOAT, "default": 1.5, "unit": "mm"},
            "repeats":               {"type": _INT,   "default": 1, "min": 1, "max": 4},  # as running_stitch
        },
    },
    "ripple_stitch": {
        "defining_attribute": {"name": "stroke_method", "value": "ripple_stitch"},
        "geometry_requirements": ["stroke"],
        "params": {
            "stroke_method":         {"type": _STR,   "default": "ripple_stitch"},
            # Reviewed in P1-32, measured on a 10 mm radius closed ripple
            # (docs/evidence/P1-32/ripple.py; it sews one spiral, line_count
            # turns). line_count: no usual range. The gap between lines is
            # the shape's size / line_count (10 lines 1 mm apart, 50 lines
            # 0.2 mm, 200 lines 0.05 mm = needle holes), so no fixed count is
            # unusual on its own; engine_min 1 is mined.
            "line_count":            {"type": _INT,   "default": 10},
            # 0.5–2.0: at 0.3 one gap is 5 mm (half the radius bare); at 3
            # adjacent lines cross (negative gap) and pile up on one side.
            "exponent":              {"type": _FLOAT, "default": 1.0, "min": 0.5, "max": 2.0},
            # min 0: the engine reads abs() (lib/elements/stroke.py
            # Stroke.skip_start), so -3 sews as 3. No max: the limit is
            # relative — skip_start + skip_end >= line_count makes the engine
            # drop both skips, which params set warns about
            # (schema/validate.py ripple_skip_warning).
            "skip_start":            {"type": _INT,   "default": 0, "min": 0},
            "skip_end":              {"type": _INT,   "default": 0, "min": 0},
        },
    },
    "manual_stitch": {
        # stroke_method="manual_stitch" (lib/elements/stroke.py
        # Stroke.to_stitch_groups). A manual_stitch="True" attr is read only
        # by lib/update.py (_update_to_one/_update_to_two) on old documents;
        # on a current one it sewed a running stitch.
        "defining_attribute": {"name": "stroke_method", "value": "manual_stitch"},
        "geometry_requirements": ["path"],
        "params": {
            "stroke_method":         {"type": _STR,   "default": "manual_stitch"},
        },
    },
    "satin_column": {
        "defining_attribute": {"name": "satin_column", "value": "True"},
        "geometry_requirements": ["stroke", "two_rails_with_rungs"],
        "params": {
            "satin_column":          {"type": _BOOL,  "default": True},
            # 0–1.0: skill fabric table runs 0 (leather) to 0.6 (fleece;
            # towel "0.5+"), plus 0.1–0.2 for 5–10 mm satins. Negative is
            # legal on satin (narrows the column) but no skill starting point
            # asks for it, so it warns.
            "pull_compensation_mm":  {"type": _FLOAT, "default": 0.0, "unit": "mm", "min": 0.0, "max": 1.0,
                                       "gui_text": "Pull compensation"},
            # 0.3–0.6: skill — below 0.3 thread builds up at the edges and
            # can damage fabric, above 0.6 visible gaps. Measured on a 4 mm x
            # 20 mm column: 0.4 sews 109 stitches, 0.2 sews 209, 0.1 sews 409.
            "zigzag_spacing_mm":     {"type": _FLOAT, "default": 0.4, "unit": "mm", "min": 0.3, "max": 0.6,
                                       "gui_text": "Zig-zag spacing (peak-to-peak)"},
            "center_walk_underlay":  {"type": _BOOL,  "default": False},
            "center_walk_underlay_stitch_length_mm": {"type": _FLOAT, "default": 1.5, "unit": "mm"},
            "contour_underlay":      {"type": _BOOL,  "default": False},
            "contour_underlay_inset_mm": {"type": _FLOAT, "default": 0.4, "unit": "mm"},
            "contour_underlay_stitch_length_mm": {"type": _FLOAT, "default": 1.5, "unit": "mm"},
            "zigzag_underlay":       {"type": _BOOL,  "default": False},
            "zigzag_underlay_inset_mm": {"type": _FLOAT, "default": 0.4, "unit": "mm"},
            "zigzag_underlay_spacing_mm": {"type": _FLOAT, "default": 1.0, "unit": "mm"},
            "ties":                  {"type": _BOOL,  "default": True},
            # split satins (P4-2, params auto-split): lib/elements/satin_column.py
            # SatinColumn.max_stitch_length_px / split_method / random_split_* /
            # split_staggers; contracts and split_method's options come from
            # engine_params.json
            "max_stitch_length_mm":  {"type": _FLOAT, "default": None, "unit": "mm"},
            "split_method":          {"type": _STR,   "default": "default"},
            "random_split_phase":    {"type": _BOOL,  "default": False},
            "random_split_jitter_percent": {"type": _FLOAT, "default": 0.0},
            "min_random_split_length_mm": {"type": _FLOAT, "default": None, "unit": "mm"},
            "split_staggers":        {"type": _FLOAT, "default": 4.0},
            # SatinColumn.zigzag_underlay_max_stitch_length (unset = no split)
            "zigzag_underlay_max_stitch_length_mm": {"type": _FLOAT, "default": None, "unit": "mm"},
            # SatinColumn.start_at_nearest_point / end_at_nearest_point: the
            # gate's satin_multi_pass fix names end_at_nearest_point, so it
            # must be settable without an extracted schema (cap_logo's ring)
            "start_at_nearest_point": {"type": _BOOL, "default": True},
            "end_at_nearest_point":  {"type": _BOOL,  "default": True},
            # short stitches (P4-5, params auto-short-stitch; shapes-to-satin's
            # twill/knit/fleece presets): SatinColumn.short_stitch_inset
            # (get_multiple_float_param, percent, capped at 50) and
            # short_stitch_distance_mm, consumed by _get_offset_px
            "short_stitch_inset":    {"type": _FLOAT, "default": 15.0, "unit": "%"},
            "short_stitch_distance_mm": {"type": _FLOAT, "default": 0.25, "unit": "mm"},
        },
    },
    "e_stitch": {
        "defining_attribute": {"name": "satin_method", "value": "e_stitch"},
        "geometry_requirements": ["stroke", "two_rails_with_rungs"],
        "params": {
            "satin_column":          {"type": _BOOL,  "default": True},
            "satin_method":          {"type": _STR,   "default": "e_stitch"},
            "zigzag_spacing_mm":     {"type": _FLOAT, "default": 1.0, "unit": "mm"},
            "pull_compensation_mm":  {"type": _FLOAT, "default": 0.0, "unit": "mm"},
        },
    },
    "contour_fill": {
        "defining_attribute": {"name": "fill_method", "value": "contour_fill"},
        "geometry_requirements": ["closed_filled_path"],
        "params": {
            "fill_method":           {"type": _STR,   "default": "contour_fill"},
            "row_spacing_mm":        {"type": _FLOAT, "default": 0.25, "unit": "mm"},
            "max_stitch_length_mm":  {"type": _FLOAT, "default": 3.0, "unit": "mm"},
            "avoid_self_crossing":   {"type": _BOOL,  "default": True},
            "smoothness_mm":         {"type": _FLOAT, "default": 0.0, "unit": "mm"},
        },
    },
    "guided_fill": {
        "defining_attribute": {"name": "fill_method", "value": "guided_fill"},
        "geometry_requirements": ["closed_filled_path", "guide_line"],
        "params": {
            "fill_method":           {"type": _STR,   "default": "guided_fill"},
            "row_spacing_mm":        {"type": _FLOAT, "default": 0.25, "unit": "mm"},
            "max_stitch_length_mm":  {"type": _FLOAT, "default": 3.0, "unit": "mm"},
            "guided_fill_strategy":  {"type": _STR,   "default": "copy", "enum": ["copy", "parallel_offset"]},
        },
    },
    "meander_fill": {
        "defining_attribute": {"name": "fill_method", "value": "meander_fill"},
        "geometry_requirements": ["closed_filled_path"],
        "params": {
            "fill_method":           {"type": _STR,   "default": "meander_fill"},
            "meander_pattern":       {"type": _STR,   "default": "scribble"},
            "meander_scale_percent": {"type": _FLOAT, "default": 100.0, "unit": "%"},
            "meander_angle":         {"type": _FLOAT, "default": 0.0, "unit": "deg"},
        },
    },
    "circular_fill": {
        "defining_attribute": {"name": "fill_method", "value": "circular_fill"},
        "geometry_requirements": ["closed_filled_path"],
        "params": {
            "fill_method":           {"type": _STR,   "default": "circular_fill"},
            "row_spacing_mm":        {"type": _FLOAT, "default": 0.25, "unit": "mm"},
            "max_stitch_length_mm":  {"type": _FLOAT, "default": 3.0, "unit": "mm"},
            "clockwise":             {"type": _BOOL,  "default": True},
        },
    },
    "tartan_fill": {
        "defining_attribute": {"name": "fill_method", "value": "tartan_fill"},
        "geometry_requirements": ["closed_filled_path"],
        "params": {
            "fill_method":           {"type": _STR,   "default": "tartan_fill"},
            "tartan_angle":          {"type": _FLOAT, "default": 0.0, "unit": "deg"},
            "herringbone_width_mm":  {"type": _FLOAT, "default": 0.0, "unit": "mm"},
        },
    },
    "linear_gradient_fill": {
        "defining_attribute": {"name": "fill_method", "value": "linear_gradient_fill"},
        "geometry_requirements": ["closed_filled_path", "linear_gradient"],
        "params": {
            "fill_method":           {"type": _STR,   "default": "linear_gradient_fill"},
            "row_spacing_mm":        {"type": _FLOAT, "default": 0.25, "unit": "mm"},
            "max_stitch_length_mm":  {"type": _FLOAT, "default": 3.0, "unit": "mm"},
        },
    },
    "cross_stitch": {
        "defining_attribute": {"name": "fill_method", "value": "cross_stitch"},
        "geometry_requirements": ["closed_filled_path"],
        "params": {
            "fill_method":           {"type": _STR,   "default": "cross_stitch"},
            "pattern_size_mm":       {"type": _FLOAT, "default": 2.0, "unit": "mm"},
            # no usual range (P1-21): the old 0.1–1.0 was in the wrong unit —
            # the engine reads an int percent, default 50
            # (lib/elements/fill_stitch.py FillStitch.fill_coverage).
            "fill_coverage":         {"type": _FLOAT, "default": 1.0},
            "max_cross_stitch_length_mm": {"type": _FLOAT, "default": 4.0, "unit": "mm"},
            # lib/elements/fill_stitch.py FillStitch.cross_stitch_method; its
            # options come from engine_params.json
            "cross_stitch_method":   {"type": _STR,   "default": "simple_cross"},
        },
    },
    # There is no "cross_stitch_half" fill method: an old entry here wrote
    # fill_method="cross_stitch_half", which the engine does not know and
    # sews as tatami (docs/evidence/P1-32/cross_stitch_half.py). Half crosses
    # are cross_stitch + cross_stitch_method="half_cross".
}


# Params every element has (lib/elements/element.py EmbroideryElement.trim_after / stop_after,
# get_boolean_param): the extracted schema lists them on every stitch type. Without them here,
# routed lettering lost its trims on a machine with no mined schema, and with them every other
# param of that element (P1-38: `params set` refuses the unknown name, text-to-satin's
# param_errors drops the element's whole set).
_ELEMENT_PARAMS = {
    "trim_after": {"type": _BOOL, "default": False},
    "stop_after": {"type": _BOOL, "default": False},
}
for _st in STITCH_TYPES.values():
    for _name, _spec in _ELEMENT_PARAMS.items():
        _st["params"].setdefault(_name, dict(_spec))


VISUAL_COMMANDS: list[dict] = [
    {"id": "inkstitch_stop",        "name": "stop",         "scope": "element",
     "description": "Stop the machine after this element finishes."},
    {"id": "inkstitch_trim",        "name": "trim",         "scope": "element",
     "description": "Trim the thread after this element."},
    {"id": "inkstitch_ignore",      "name": "ignore",       "scope": "element",
     "description": "Skip this element entirely during stitch generation."},
    {"id": "inkstitch_fill_start",  "name": "fill_start",   "scope": "element",
     "description": "Mark the start position for fill stitching."},
    {"id": "inkstitch_fill_end",    "name": "fill_end",     "scope": "element",
     "description": "Mark the end position for fill stitching."},
    {"id": "inkstitch_pause",       "name": "pause",        "scope": "element",
     "description": "Pause the machine after this element."},
    {"id": "inkstitch_satin_start", "name": "satin_start",  "scope": "element",
     "description": "Mark the start position for a satin column."},
    {"id": "inkstitch_satin_end",   "name": "satin_end",    "scope": "element",
     "description": "Mark the end position for a satin column."},
]


# Engine clamps mined from the Ink/Stitch source (schema/extract.py
# _engine_clamps, e.g. lib/elements/fill_stitch.py FillStitch.row_spacing
# `max(..., 0.1 * PIXELS_PER_MM)`) and shipped with the package, so an install
# with no source checkout still refuses values the engine silently replaces
# (schema/validate.py _check_range). Regenerate with
# `schema extract --write-clamp-table`; never edit by hand (CLAUDE.md rule 2).
CLAMP_TABLE_PATH = Path(__file__).with_name("engine_clamps.json")


def load_clamp_table() -> dict:
    try:
        return json.loads(CLAMP_TABLE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _with_engine_clamps(types: dict, table: dict) -> dict:
    """Copy of `types` with the table's clamps on the params it already has.

    Params the bootstrap schema does not list stay absent: validate_param
    refuses those as unknown, so they need no clamp to be safe.
    """
    out = copy.deepcopy(types)
    for st, clamps in (table.get("stitch_types") or {}).items():
        params = (out.get(st) or {}).get("params")
        if not params:
            continue
        for name, clamp in clamps.items():
            if name in params:
                params[name].update(clamp)
    return out


# The mined read contract (type, default, unit, value_kind, options) of every
# param listed above, shipped like the clamp table (P1-32). It wins over the
# hand-written values above, which are only a fallback should the file be
# missing: several were wrong (CLAUDE.md rule 2). Regenerate with
# `schema extract --write-clamp-table`; never edit by hand.
PARAM_TABLE_PATH = Path(__file__).with_name("engine_params.json")
PARAM_TABLE_KEYS = ("type", "default", "unit", "value_kind", "options", "enum",
                    "option_labels", "gui_text")


# Which engine element classes can raise each troubleshoot message, mined
# from lib/elements/*.py (schema/extract.py extract_warning_owners) and
# shipped for svg/issue_owner.py (P1-34). Regenerate with
# `schema extract --write-clamp-table`; never edit by hand.
WARNING_OWNERS_PATH = Path(__file__).with_name("engine_warnings.json")


def load_warning_owners() -> dict[str, list[str]]:
    try:
        return json.loads(WARNING_OWNERS_PATH.read_text(encoding="utf-8")).get("messages") or {}
    except (OSError, ValueError, AttributeError):
        return {}


def load_param_table() -> dict:
    try:
        return json.loads(PARAM_TABLE_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def usual_range(spec: dict, default) -> tuple:
    """`spec`'s hand-picked usual (min, max), or (None, None) when that range
    excludes the engine's own default — then it is simply wrong (e.g.
    cross_stitch fill_coverage 0.1–1.0 vs the engine's int default 50,
    lib/elements/fill_stitch.py FillStitch.fill_coverage)."""
    lo, hi = spec.get("min"), spec.get("max")
    if isinstance(default, (int, float)) and not isinstance(default, bool) \
            and ((lo is not None and default < lo) or (hi is not None and default > hi)):
        return None, None
    return lo, hi


def _with_engine_params(types: dict, table: dict) -> dict:
    """Copy of `types` whose listed params take the table's mined contract.

    Every PARAM_TABLE_KEYS key of a mined param comes from the table (a stale
    hand-written enum must not survive a mined type change). The usual
    min/max are ours, not the engine's, and stay: tests/test_usual_ranges.py
    checks each contains the mined default, bar the ones that exclude it on
    purpose (bean_stitch_repeats 1–2 on a bean stroke, where 0 = no bean).
    """
    out = copy.deepcopy(types)
    for st, mined in (table.get("stitch_types") or {}).items():
        params = (out.get(st) or {}).get("params")
        if not params:
            continue
        for name, contract in mined.items():
            if name not in params:
                continue
            spec = {k: v for k, v in params[name].items() if k not in PARAM_TABLE_KEYS}
            spec.update(copy.deepcopy(contract))
            params[name] = spec
    return out


def bootstrap_schema(version: str = "bootstrap") -> dict:
    table = load_clamp_table()
    ptable = load_param_table()
    source = {"kind": "bootstrap"}
    if table.get("stitch_types"):
        source["engine_clamps_from"] = table.get("inkstitch_version")
    if ptable.get("stitch_types"):
        source["engine_params_from"] = ptable.get("inkstitch_version")
    out = {
        "inkstitch_version": version,
        "extracted_at": None,
        "namespace": "http://inkstitch.org/namespace",
        "stitch_types": _with_engine_clamps(_with_engine_params(STITCH_TYPES, ptable), table),
        "extensions": {},  # populated only by full extractor
        "commands": VISUAL_COMMANDS,
        "machine_formats": [],  # populated by export.formats at runtime
        "source": source,
    }
    # mined by schema/extract.py param_table (schema/probe.py default_fill_method)
    if ptable.get("fill_method_default"):
        out["fill_method_default"] = ptable["fill_method_default"]
    return out
