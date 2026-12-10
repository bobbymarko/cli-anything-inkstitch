"""Install-time schema extractor (SPEC §3.2).

Mines `@param(...)` decorators from inkstitch's `lib/elements/*.py` source to
produce a full param schema. Runs without importing inkstitch (pure AST), so it
works in environments where wxPython/inkex aren't installed.
"""

from __future__ import annotations

import ast
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from cli_anything_inkstitch.schema.bootstrap import STITCH_TYPES as BOOTSTRAP_TYPES
from cli_anything_inkstitch.schema.bootstrap import PARAM_TABLE_KEYS, VISUAL_COMMANDS, usual_range

# ---- inkstitch source resolution ------------------------------------------------

# Every candidate is validated by the lib/elements/element.py existence check in
# find_inkstitch_source(), so listing a path that doesn't apply is harmless.
DEFAULT_SOURCE_CANDIDATES = [
    Path(__file__).resolve().parents[3] / "inkstitch",  # sibling clone in this repo
    # macOS app bundle (both naming variants seen in the wild)
    Path("/Applications/Ink Stitch.app/Contents/Resources/lib/python3.10/site-packages/inkstitch"),
    Path("/Applications/Inkstitch.app/Contents/Resources/lib/python3.10/site-packages/inkstitch"),
    # Inkscape user-extension installs (where the Ink/Stitch extension actually lives)
    Path.home() / "Library/Application Support/org.inkscape.Inkscape/config/inkscape/extensions/inkstitch",  # macOS
    Path.home() / ".config/inkscape/extensions/inkstitch",  # Linux
    Path.home() / "AppData/Roaming/inkscape/extensions/inkstitch",  # Windows
    # System installs
    Path("/usr/share/inkstitch"),
    Path(r"C:\Program Files\Ink Stitch"),
]

ELEMENT_FILES = ["element.py", "fill_stitch.py", "satin_column.py", "stroke.py", "clone.py"]

# Map of stitch_type -> (host_class, discriminator_param, discriminator_value).
# When `discriminator_param` is None the stitch type is selected by a defining
# attribute (e.g. `manual_stitch=True`) rather than a method enum.
STITCH_MAP: dict[str, dict[str, Any]] = {
    # NON-FILL types only: fill stitch types are GENERATED from the mined
    # fill_method options (_fill_stitch_types) — the engine renamed
    # auto_fill→tatami_fill in v3.3.0 and a hand-kept list went stale the
    # day it happened.
    "satin_column": {
        "host_class": "SatinColumn",
        "discriminator": ("satin_method", "satin_column"),
        "defining_attribute": {"name": "satin_column", "value": "True"},
        "geometry_requirements": ["stroke", "two_rails_with_rungs"],
    },
    "e_stitch": {
        "host_class": "SatinColumn",
        "discriminator": ("satin_method", "e_stitch"),
        "defining_attribute": {"name": "satin_method", "value": "e_stitch"},
        "geometry_requirements": ["stroke", "two_rails_with_rungs"],
    },
    "s_stitch": {
        "host_class": "SatinColumn",
        "discriminator": ("satin_method", "s_stitch"),
        "defining_attribute": {"name": "satin_method", "value": "s_stitch"},
        "geometry_requirements": ["stroke", "two_rails_with_rungs"],
    },
    "satin_zigzag": {
        "host_class": "SatinColumn",
        "discriminator": ("satin_method", "zigzag"),
        "defining_attribute": {"name": "satin_method", "value": "zigzag"},
        "geometry_requirements": ["stroke", "two_rails_with_rungs"],
    },
    "running_stitch": {
        "host_class": "Stroke",
        "discriminator": ("stroke_method", "running_stitch"),
        "defining_attribute": None,
        "geometry_requirements": ["stroke"],
    },
    "bean_stitch": {
        "host_class": "Stroke",
        "discriminator": ("stroke_method", "running_stitch"),
        # a running stitch with bean repeats; "bean_stitch" is no stroke_method
        "defining_attribute": {"name": "bean_stitch_repeats", "value": "1"},
        "geometry_requirements": ["stroke"],
    },
    "zigzag_stitch": {
        "host_class": "Stroke",
        "discriminator": ("stroke_method", "zigzag_stitch"),
        "defining_attribute": {"name": "stroke_method", "value": "zigzag_stitch"},
        "geometry_requirements": ["stroke"],
    },
    "ripple_stitch": {
        "host_class": "Stroke",
        "discriminator": ("stroke_method", "ripple_stitch"),
        "defining_attribute": {"name": "stroke_method", "value": "ripple_stitch"},
        "geometry_requirements": ["stroke"],
    },
    "manual_stitch": {
        "host_class": "Stroke",
        "discriminator": ("stroke_method", "manual_stitch"),
        # not manual_stitch="True": only lib/update.py reads that (old docs)
        "defining_attribute": {"name": "stroke_method", "value": "manual_stitch"},
        "geometry_requirements": ["path"],
    },
}

# Inkstitch's `@param` type strings -> our normalized type names.
TYPE_NORMALIZE = {
    "boolean": "boolean",
    "toggle": "boolean",
    "float": "float",
    "int": "int",
    "integer": "int",       # newer engine source spells int params both ways
    "string": "string",
    "combo": "combo",
    "dropdown": "dropdown",
    "filename": "string",
}


# ---- source resolution ---------------------------------------------------------

def find_inkstitch_source(explicit: str | None = None) -> Path | None:
    if explicit:
        p = Path(explicit)
        if (p / "lib" / "elements" / "element.py").exists():
            return p
        return None
    env = os.environ.get("INKSTITCH_SOURCE")
    if env:
        p = Path(env)
        if (p / "lib" / "elements" / "element.py").exists():
            return p
        return None  # explicit env var that doesn't validate is an error, not a fallthrough
    for cand in DEFAULT_SOURCE_CANDIDATES:
        if (cand / "lib" / "elements" / "element.py").exists():
            return cand
    return None


def detect_inkstitch_version(source_root: Path) -> str:
    """Best-effort version string from inkstitch source.

    An exact git tag wins (release checkouts): the repo's VERSION file is
    an unstamped '0.1.0' placeholder until the build stamps it, and trusting
    it would fake version mismatches against the installed binary."""
    import subprocess
    try:
        r = subprocess.run(
            ["git", "-C", str(source_root), "describe", "--tags", "--exact-match"],
            capture_output=True, text=True, timeout=10)
        tag = r.stdout.strip()
        if r.returncode == 0 and tag:
            return tag.lstrip("v")
    except (OSError, subprocess.SubprocessError):
        pass
    version_file = source_root / "VERSION"
    if version_file.exists():
        v = version_file.read_text(encoding="utf-8").strip()
        if v and v != "0.1.0":
            return v
    pyproject = source_root / "pyproject.toml"
    if pyproject.exists():
        m = re.search(r'version\s*=\s*"([^"]+)"', pyproject.read_text(encoding="utf-8"))
        if m:
            return m.group(1)
    # Fall back to a short hash of the element source so cache invalidates on edits.
    elem = (source_root / "lib" / "elements" / "element.py").read_text(encoding="utf-8")
    import hashlib
    return f"src-{hashlib.sha1(elem.encode()).hexdigest()[:10]}"


# ---- AST extraction ------------------------------------------------------------

def _safe_literal(node: ast.AST) -> Any:
    """Return a Python value for a static AST node, or a structural marker if dynamic."""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_safe_literal(e) for e in node.elts]
    if isinstance(node, ast.Dict):
        return {_safe_literal(k): _safe_literal(v) for k, v in zip(node.keys, node.values)}
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        v = _safe_literal(node.operand)
        return -v if isinstance(v, (int, float)) else None
    # `_('translated')` -> just take the string arg
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "_":
        if node.args and isinstance(node.args[0], ast.Constant):
            return node.args[0].value
    # `ParamOption('id', _('label'))` -> id
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "ParamOption":
        if node.args:
            return _safe_literal(node.args[0])
    # Name references and complex calls -> mark as dynamic.
    return None


def _extract_param_call(call: ast.Call) -> dict[str, Any] | None:
    """Convert a `@param(...)` call AST node into a param info dict."""
    if not call.args:
        return None
    name = _safe_literal(call.args[0])
    if not isinstance(name, str):
        return None
    info: dict[str, Any] = {"name": name}
    if len(call.args) > 1:
        info["gui_text"] = _safe_literal(call.args[1])
    for kw in call.keywords:
        if kw.arg is None:
            continue
        if kw.arg == "options" and isinstance(kw.value, ast.Name):
            # `options=_fill_methods` — a class-attr reference; resolved
            # against _resolve_method_options() in parse_element_file.
            info["options_ref"] = kw.value.id
            continue
        info[kw.arg] = _safe_literal(kw.value)
    return info


def _resolve_method_options(class_node: ast.ClassDef) -> dict[str, dict[str, list[str]]]:
    """Find `_fill_methods = [ParamOption('auto_fill', ...), ...]` style class attrs.

    Returns {assign_name: {"values": [...], "labels": [...]}}. ParamOption's
    first arg (.id) is the STORED value — the engine reads it verbatim via
    get_param() (lib/elements/fill_stitch.py fill_method, lib/elements/
    stroke.py stroke_method); .name is GUI-only.
    """
    out: dict[str, dict[str, list[str]]] = {}
    for stmt in class_node.body:
        if isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
            value = _safe_literal(stmt.value)
            if isinstance(value, list) and value and all(isinstance(v, str) for v in value):
                labels = list(value)
                if isinstance(stmt.value, ast.List):
                    for i, elt in enumerate(stmt.value.elts):
                        if (isinstance(elt, ast.Call) and isinstance(elt.func, ast.Name)
                                and elt.func.id == "ParamOption" and len(elt.args) > 1):
                            lab = _safe_literal(elt.args[1])
                            if isinstance(lab, str):
                                labels[i] = lab
                out[stmt.targets[0].id] = {"values": value, "labels": labels}
    return out


# How the engine READS each attr value — the write contract we must honor.
# Mined from the get_*_param call inside the @param property's own body.
_GETTER_KINDS = {
    "get_param": "string",
    "get_boolean_param": "boolean",
    "get_float_param": "float",
    "get_int_param": "int",
    "get_split_float_param": "multi_float",       # "a b" (per-side values)
    "get_split_mm_param_as_px": "multi_float",
    "get_multiple_float_param": "multi_float",    # "a b c ..."
    "get_multiple_int_param": "multi_int",
    "get_json_param": "json",
}


def _value_kind(stmt: ast.FunctionDef, param_name: str) -> str | None:
    """The engine-side read kind for this param, from its property body."""
    for sub in ast.walk(stmt):
        if (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute)
                and sub.func.attr in _GETTER_KINDS
                and sub.args and isinstance(sub.args[0], ast.Constant)
                and sub.args[0].value == param_name):
            return _GETTER_KINDS[sub.func.attr]
    return None


# ---- engine-side clamps ----------------------------------------------------------
#
# `@param` (lib/elements/element.py Param) declares NO min or max: the engine's
# real limits live in the reading property's body, where the getter's value is
# clamped before use, e.g. lib/elements/fill_stitch.py FillStitch.row_spacing:
#     return max(self.get_float_param("row_spacing_mm", 0.25), 0.1 * PIXELS_PER_MM)
# A value past such a clamp is silently replaced by the bound at stitch time, so
# writing it is a no-op the user never sees. These are mined, never hand-written
# (CLAUDE.md rule 2). Shapes recognised, all seen in v3.3.0:
#   max(getter, c) / max(c, getter) / np.maximum(getter, c)      -> engine_min c
#   min(getter, c) / np.minimum(...)                              -> engine_max c
#   min(100, max(0, getter))                                      -> both
#   v = getter; ...max(-89, min(89, v))                           -> both
#   [max(value, c) for value in getter]                           -> per value
# Constants may be scaled by PIXELS_PER_MM. Getters that read `_mm` params in px
# (get_float_param / get_int_param / get_multiple_*_param on a *_mm name, and
# get_split_mm_param_as_px always) are compared in px, so the bound is divided
# back to mm to match what the attribute stores.

_PX_PER_MM = 96 / 25.4      # lib/svg/units.py PIXELS_PER_MM
_CLAMP_LOWER = {"max", "maximum"}   # builtin max / np.maximum: result >= c
_CLAMP_UPPER = {"min", "minimum"}


def _clamp_func(call: ast.Call) -> str | None:
    f = call.func
    name = f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None
    if name in _CLAMP_LOWER:
        return "lower"
    if name in _CLAMP_UPPER:
        return "upper"
    return None


def _const_px(node: ast.AST) -> float | None:
    """A numeric constant (optionally `c * PIXELS_PER_MM`, or an all-equal
    tuple like `(1, 1)`), in the getter's own units."""
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) \
            and not isinstance(node.value, bool):
        return float(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        v = _const_px(node.operand)
        return -v if v is not None else None
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        for a, b in ((node.left, node.right), (node.right, node.left)):
            if isinstance(b, ast.Name) and b.id == "PIXELS_PER_MM":
                v = _const_px(a)
                return v * _PX_PER_MM if v is not None else None
    if isinstance(node, (ast.Tuple, ast.List)) and node.elts:
        vals = [_const_px(e) for e in node.elts]
        if all(v is not None for v in vals) and len(set(vals)) == 1:
            return vals[0]
    return None


def _getter_scales_to_px(getter: str, param_name: str) -> bool:
    # lib/elements/element.py: get_float_param / get_int_param /
    # get_multiple_*_param multiply by PIXELS_PER_MM when the name ends in
    # _mm; get_split_mm_param_as_px always does.
    if getter == "get_split_mm_param_as_px":
        return True
    return param_name.endswith("_mm") and getter in (
        "get_float_param", "get_int_param",
        "get_multiple_float_param", "get_multiple_int_param")


def _engine_clamps(stmt: ast.FunctionDef, param_name: str) -> dict[str, float]:
    """engine_min / engine_max for `param_name`, mined from the property body."""
    getter_call = None
    for sub in ast.walk(stmt):
        if (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute)
                and sub.func.attr in _GETTER_KINDS
                and sub.args and isinstance(sub.args[0], ast.Constant)
                and sub.args[0].value == param_name):
            getter_call = sub
            break
    if getter_call is None:
        return {}
    # names bound to the raw getter value: `v = getter` and comprehension
    # targets iterating it (`for value in getter`)
    bound: set[str] = set()
    for sub in ast.walk(stmt):
        if (isinstance(sub, ast.Assign) and sub.value is getter_call
                and len(sub.targets) == 1 and isinstance(sub.targets[0], ast.Name)):
            bound.add(sub.targets[0].id)
        if (isinstance(sub, ast.comprehension) and sub.iter is getter_call
                and isinstance(sub.target, ast.Name)):
            bound.add(sub.target.id)

    def carries(node: ast.AST) -> bool:
        # node's value is the param value, possibly already clamped
        if node is getter_call:
            return True
        if isinstance(node, ast.Name) and node.id in bound:
            return True
        return (isinstance(node, ast.Call) and _clamp_func(node) is not None
                and any(carries(a) for a in node.args))

    out: dict[str, float] = {}
    for sub in ast.walk(stmt):
        if not isinstance(sub, ast.Call) or len(sub.args) != 2:
            continue
        kind = _clamp_func(sub)
        if kind is None:
            continue
        a, b = sub.args
        if carries(a):
            c = _const_px(b)
        elif carries(b):
            c = _const_px(a)
        else:
            continue
        if c is None:
            continue
        if _getter_scales_to_px(getter_call.func.attr, param_name):
            c = c / _PX_PER_MM
        c = float(f"{c:.6g}")
        key = "engine_min" if kind == "lower" else "engine_max"
        # nested clamps: the tightest bound wins
        if key not in out or (c > out[key] if key == "engine_min" else c < out[key]):
            out[key] = c
    return out


def parse_element_file(path: Path) -> dict[str, dict]:
    """Return {class_name: {"params": [param_info, ...], "options": {assign_name: [...]}, "order": int}}."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    classes: dict[str, dict] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        params: list[dict] = []
        for stmt in node.body:
            if not isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in stmt.decorator_list:
                if not isinstance(dec, ast.Call):
                    continue
                func = dec.func
                if isinstance(func, ast.Name) and func.id == "param":
                    info = _extract_param_call(dec)
                    if info:
                        kind = _value_kind(stmt, info["name"])
                        if kind:
                            info["value_kind"] = kind
                        clamps = _engine_clamps(stmt, info["name"])
                        if clamps:
                            info.update(clamps)
                            info["engine_clamp_source"] = (
                                f"lib/elements/{path.name}:{stmt.lineno} "
                                f"{node.name}.{stmt.name}")
                        params.append(info)
        if params:
            opts_map = _resolve_method_options(node)
            for info in params:
                ref = info.pop("options_ref", None)
                if ref and ref in opts_map:
                    info["options"] = opts_map[ref]["values"]
                    info["option_labels"] = opts_map[ref]["labels"]
            classes[node.name] = {
                "params": params,
                "options": opts_map,
                "lineno": node.lineno,
            }
    return classes


def extract_all(source_root: Path) -> dict[str, dict]:
    """Extract param metadata from every element source file. Merge classes by name."""
    merged: dict[str, dict] = {}
    for fname in ELEMENT_FILES:
        path = source_root / "lib" / "elements" / fname
        if not path.exists():
            continue
        for cname, cdata in parse_element_file(path).items():
            if cname in merged:
                merged[cname]["params"].extend(cdata["params"])
                merged[cname]["options"].update(cdata["options"])
            else:
                merged[cname] = cdata
    return merged


# ---- schema assembly -----------------------------------------------------------

def _normalize_param(raw: dict) -> dict:
    """Translate a raw extracted @param dict into the schema-shape used by the rest of the CLI."""
    name = raw["name"]
    out: dict[str, Any] = {}
    ptype = TYPE_NORMALIZE.get(raw.get("type") or "", raw.get("type") or "string")
    out["type"] = ptype
    if "gui_text" in raw and raw["gui_text"] is not None:
        out["gui_text"] = raw["gui_text"]
    for key in ("unit", "tooltip", "group", "sort_index", "enables", "inverse",
                "value_kind", "engine_min", "engine_max", "engine_clamp_source"):
        if raw.get(key) is not None:
            out[key] = raw[key]
    if "options" in raw and raw["options"] is not None:
        opts = raw["options"]
        if isinstance(opts, list) and all(isinstance(o, str) for o in opts):
            out["options"] = opts
            if ptype in ("combo", "dropdown") and "enum" not in out:
                out["enum"] = opts
            labels = raw.get("option_labels")
            if (isinstance(labels, list) and len(labels) == len(opts)
                    and all(isinstance(x, str) for x in labels)):
                out["option_labels"] = labels
    if "select_items" in raw and raw["select_items"] is not None:
        si = raw["select_items"]
        if isinstance(si, list):
            cleaned: list[list[str]] = []
            for item in si:
                if isinstance(item, list) and len(item) == 2 and all(isinstance(x, str) for x in item):
                    cleaned.append(item)
            if cleaned:
                out["select_items"] = cleaned
    if raw.get("default") is not None:
        default = raw["default"]
        if ptype == "boolean":
            out["default"] = bool(default) if isinstance(default, (bool, int)) else default
        elif ptype == "float":
            try:
                out["default"] = float(default)
            except (TypeError, ValueError):
                out["default"] = default
        elif ptype == "int":
            try:
                out["default"] = int(default)
            except (TypeError, ValueError):
                out["default"] = default
        elif ptype in ("combo", "dropdown") and isinstance(default, int):
            opts = out.get("options")
            if opts and 0 <= default < len(opts):
                out["default"] = opts[default]
            else:
                out["default"] = default
        else:
            out["default"] = default
    if name.endswith("_mm") and "unit" not in out:
        out["unit"] = "mm"
    if name.endswith("_percent") and "unit" not in out:
        out["unit"] = "%"
    return out


def _params_for_stitch_type(
    classes: dict[str, dict],
    host_class: str,
    discriminator: tuple[str, str] | None,
) -> dict[str, dict]:
    """Collect base-class + host-class params filtered by select_items discriminator."""
    base = classes.get("EmbroideryElement", {}).get("params", [])
    host = classes.get(host_class, {}).get("params", [])
    disc_key = discriminator[0] if discriminator else None
    out: dict[str, dict] = {}
    for raw in [*base, *host]:
        si = raw.get("select_items")
        if not si:
            out[raw["name"]] = _normalize_param(raw)
            continue
        # If any select_item references our discriminator key, only include when the value matches.
        # If all select_items reference unrelated keys (e.g. split_method, lock_start), include the param.
        keyed_to_disc = [item for item in si
                         if isinstance(item, list) and len(item) == 2 and item[0] == disc_key]
        if not keyed_to_disc:
            out[raw["name"]] = _normalize_param(raw)
            continue
        if discriminator and any(tuple(item) == discriminator for item in keyed_to_disc):
            out[raw["name"]] = _normalize_param(raw)
    return out


def _fill_stitch_types(classes: dict[str, dict]) -> dict[str, dict[str, Any]]:
    """One stitch type per MINED fill_method option.

    The engine's own list is the source of truth — v3.3.0 renamed
    auto_fill→tatami_fill and made it the default, which instantly staled
    the hand-kept entries this replaces. Method-specific geometry needs
    stay declared here (guided fill's guide line, gradient fill's SVG
    gradient). 'auto_fill' is kept as an ALIAS of the default method when
    the engine no longer lists it: older designs carry the attr, and the
    engine's dispatch chain stitches unknown values as the default
    (fill_stitch.py to_stitch_groups)."""
    extra_reqs = {"guided_fill": ["guide_line"],
                  "linear_gradient_fill": ["linear_gradient"]}
    fill_params = {p["name"]: p
                   for p in classes.get("FillStitch", {}).get("params", [])}
    fm = fill_params.get("fill_method") or {}
    options = [o for o in (fm.get("options") or []) if isinstance(o, str)]
    if not options:
        return {}, None
    default = fm.get("default")
    if isinstance(default, int) and 0 <= default < len(options):
        default_id = options[default]
    elif default in options:
        default_id = default
    else:
        default_id = options[0]
    out: dict[str, dict[str, Any]] = {}
    for opt in options:
        out[opt] = {
            "host_class": "FillStitch",
            "discriminator": ("fill_method", opt),
            "defining_attribute": {"name": "fill_method", "value": opt},
            "geometry_requirements": ["closed_filled_path", *extra_reqs.get(opt, [])],
        }
    if "auto_fill" not in options:
        out["auto_fill"] = {
            "host_class": "FillStitch",
            "discriminator": ("fill_method", default_id),
            "defining_attribute": {"name": "fill_method", "value": default_id},
            "geometry_requirements": ["closed_filled_path"],
            "legacy_alias_of": default_id,
        }
    return out, default_id


def assemble_schema(classes: dict[str, dict], version: str) -> dict:
    """Build the schema dict (same shape as bootstrap_schema) from extracted classes."""
    stitch_types: dict[str, dict] = {}
    fill_types, fill_default = _fill_stitch_types(classes)
    all_types = {**fill_types, **STITCH_MAP}
    for st_name, mapping in all_types.items():
        host = mapping["host_class"]
        disc = mapping.get("discriminator")
        params = _params_for_stitch_type(classes, host, disc)
        # Carry forward bootstrap min/max ranges where AST can't see them.
        # A renamed type (v3.3.0 auto_fill -> tatami_fill) takes its legacy
        # name's bootstrap entry, or the current name would get no range at
        # all while the alias did.
        boot_name = st_name if st_name in BOOTSTRAP_TYPES else next(
            (alias for alias, m in all_types.items()
             if m.get("legacy_alias_of") == st_name and alias in BOOTSTRAP_TYPES), None)
        if boot_name:
            for pname, bp in BOOTSTRAP_TYPES[boot_name]["params"].items():
                merged = params.get(pname, {}).copy()
                # bootstrap min/max are hand-picked usual ranges (warn-only,
                # schema/validate.py range_warnings). Drop one that excludes
                # the engine's own mined default — it is simply wrong (e.g.
                # cross_stitch fill_coverage 0.1–1.0 vs engine int default 50,
                # lib/elements/fill_stitch.py FillStitch.fill_coverage).
                lo, hi = usual_range(bp, merged.get("default"))
                for key, val in (("min", lo), ("max", hi)):
                    if val is not None and key not in merged:
                        merged[key] = val
                if "default" in bp and "default" not in merged:
                    merged["default"] = bp["default"]
                if "type" not in merged and "type" in bp:
                    merged["type"] = bp["type"]
                if "gui_text" in bp and "gui_text" not in merged:
                    merged["gui_text"] = bp["gui_text"]
                if merged:
                    params[pname] = merged
        stitch_types[st_name] = {
            "defining_attribute": mapping["defining_attribute"],
            "geometry_requirements": mapping["geometry_requirements"],
            "host_class": host,
            "params": params,
        }
        if mapping.get("legacy_alias_of"):
            stitch_types[st_name]["legacy_alias_of"] = mapping["legacy_alias_of"]
    return {
        "inkstitch_version": version,
        "extracted_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "namespace": "http://inkstitch.org/namespace",
        # the engine's fallback method id (options[0] of the mined combo) —
        # consumers must never hardcode auto_fill/tatami_fill (renamed v3.3.0)
        "fill_method_default": fill_default,
        "stitch_types": stitch_types,
        "extensions": {},
        "commands": VISUAL_COMMANDS,
        "machine_formats": [],
        "source": {
            "kind": "ast-extract",
            "classes": sorted(classes.keys()),
            "param_count": sum(len(c["params"]) for c in classes.values()),
        },
    }


def extract_commands(source_root: Path) -> list[dict] | None:
    """Mine the engine's real command registry (COMMANDS + scope lists) from
    lib/commands.py. Returns None when the file can't be parsed — the caller
    keeps the bootstrap list rather than shipping an empty one.

    The bootstrap list predates this and contained invented names
    (fill_start/fill_end); the engine's actual commands are starting_point/
    ending_point/etc.
    """
    path = Path(source_root) / "lib" / "commands.py"
    if not path.is_file():
        return None
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError:
        return None
    registry: dict[str, str] = {}
    scopes: dict[str, list[str]] = {}
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign) or len(node.targets) != 1:
            continue
        name = getattr(node.targets[0], "id", "")
        if name == "COMMANDS" and isinstance(node.value, ast.Dict):
            for k, v in zip(node.value.keys, node.value.values):
                if not isinstance(k, ast.Constant):
                    continue
                desc = ""
                if (isinstance(v, ast.Call) and v.args
                        and isinstance(v.args[0], ast.Constant)):
                    desc = str(v.args[0].value)   # N_("...") wrapper
                elif isinstance(v, ast.Constant):
                    desc = str(v.value)
                registry[str(k.value)] = desc
        elif name in ("OBJECT_COMMANDS", "LAYER_COMMANDS", "GLOBAL_COMMANDS") \
                and isinstance(node.value, ast.List):
            scopes[name] = [e.value for e in node.value.elts
                            if isinstance(e, ast.Constant)]
    if not registry:
        return None
    scope_of = {}
    for scope_name, members in scopes.items():
        for m in members:
            scope_of[m] = scope_name.replace("_COMMANDS", "").lower()
    return [{"name": n, "description": d, "scope": scope_of.get(n, "object")}
            for n, d in registry.items()]


def extract_schema(source_root: Path | None = None) -> dict:
    """Top-level: locate inkstitch source, AST-extract, assemble schema."""
    root = source_root or find_inkstitch_source()
    if root is None:
        raise FileNotFoundError(
            "inkstitch source not found. Set INKSTITCH_SOURCE or pass --source explicitly."
        )
    classes = extract_all(root)
    if not classes:
        raise RuntimeError(f"no @param decorators found under {root}")
    version = detect_inkstitch_version(root)
    schema = assemble_schema(classes, version)
    _mine_tile_options(root, schema)
    commands = extract_commands(root)
    if commands:
        schema["commands"] = commands
    schema["source"]["root"] = str(root)
    return schema


def _mine_tile_options(root: Path, schema: dict) -> None:
    """Fill meander_pattern's options from the bundled tiles directory.

    The decorator declares `options=sorted(tiles.all_tiles())` — dynamic, so
    AST extraction can't see it. The engine stores the Tile .id read from
    each <tiles>/<dir>/tile.json (lib/tiles.py Tile._load_metadata,
    all_tiles reads get_bundled_dir('tiles')), and the element getter falls
    back to `min(all_tiles()).id` — the first tile sorted by name
    (lib/elements/fill_stitch.py meander_pattern).
    """
    tiles_dir = root / "tiles"
    if not tiles_dir.is_dir():
        return
    tiles: list[tuple[str, str]] = []      # (name, id) — engine sorts by name
    for entry in tiles_dir.iterdir():
        meta_file = entry / "tile.json"
        if not meta_file.is_file():
            continue
        try:
            meta = json.loads(meta_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        tile_id = str(meta.get("id") or entry.name)
        tiles.append((str(meta.get("name") or tile_id), tile_id))
    if not tiles:
        return
    tiles.sort()
    values = [t[1] for t in tiles]
    labels = [t[0] for t in tiles]
    for st in schema.get("stitch_types", {}).values():
        spec = (st.get("params") or {}).get("meander_pattern")
        if isinstance(spec, dict) and not spec.get("options"):
            spec["options"] = values
            spec["option_labels"] = labels
            spec["enum"] = values
            spec["default"] = values[0]


def write_cache(schema: dict, version: str | None = None) -> Path:
    from cli_anything_inkstitch.schema.cache import cache_file
    v = version or schema.get("inkstitch_version", "extracted")
    path = cache_file(v)
    path.write_text(json.dumps(schema, indent=2, sort_keys=True), encoding="utf-8")
    return path


# --- Packaged clamp table (P1-20) -------------------------------------------
# A binary-only install has no ./inkstitch source to extract from, so it runs
# on the bootstrap schema — which, before this table, knew none of the
# engine's clamps and accepted values the engine silently replaces (fill
# row_spacing_mm 0.05 is sewn at 0.1). The clamps are mined by
# _engine_clamps above (rule 2: never hand-written), written here by
# `schema extract --write-clamp-table`, and shipped in the package;
# tests/test_clamp_table.py checks the shipped file against a fresh
# extraction whenever the source is present.

CLAMP_KEYS = ("engine_min", "engine_max", "engine_clamp_source")


def clamp_table(schema: dict) -> dict:
    """Just the mined engine clamps of `schema`, per stitch type and param."""
    types: dict[str, dict] = {}
    for st, body in sorted((schema.get("stitch_types") or {}).items()):
        for name, spec in sorted((body.get("params") or {}).items()):
            clamp = {k: spec[k] for k in CLAMP_KEYS if k in spec}
            if "engine_min" in clamp or "engine_max" in clamp:
                types.setdefault(st, {})[name] = clamp
    return {
        "inkstitch_version": schema.get("inkstitch_version"),
        "generated_by": "cli-anything-inkstitch schema extract --write-clamp-table",
        "stitch_types": types,
    }


def write_clamp_table(schema: dict, path: Path | None = None) -> Path:
    from cli_anything_inkstitch.schema.bootstrap import CLAMP_TABLE_PATH
    path = path or CLAMP_TABLE_PATH
    path.write_text(json.dumps(clamp_table(schema), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


# --- Packaged param table (P1-32) -------------------------------------------
# Same reason as the clamp table: without a source checkout the bootstrap
# schema's hand-written types and defaults were all a user had, and several
# were wrong (auto_fill max_stitch_length_mm 3.0 vs the engine's 4.0 in
# lib/elements/fill_stitch.py FillStitch.max_stitch_length; cross_stitch
# fill_coverage a float where FillStitch.fill_coverage reads an int percent;
# `ties` a boolean where the engine reads a dropdown index). The table carries
# the mined read contract for every param the bootstrap schema lists, and
# bootstrap_schema() lets it win over the hand-written values.

def param_table(schema: dict) -> dict:
    """The mined read contract of each param the bootstrap schema lists."""
    types: dict[str, dict] = {}
    mined = schema.get("stitch_types") or {}
    for st, boot in sorted(BOOTSTRAP_TYPES.items()):
        params = (mined.get(st) or {}).get("params") or {}
        for name in sorted(boot["params"]):
            spec = params.get(name)
            if not spec or "type" not in spec:
                continue
            types.setdefault(st, {})[name] = {
                k: spec[k] for k in PARAM_TABLE_KEYS if k in spec}
    out = {
        "inkstitch_version": schema.get("inkstitch_version"),
        "generated_by": "cli-anything-inkstitch schema extract --write-clamp-table",
        "stitch_types": types,
    }
    # the engine's fallback fill method (mined in assemble_schema): without it
    # a bootstrap schema falls back to "auto_fill" and the gate calls an
    # explicit fill_method="tatami_fill" on a 3.3.0 engine ignored (P2-8 find)
    if schema.get("fill_method_default"):
        out["fill_method_default"] = schema["fill_method_default"]
    return out


def write_param_table(schema: dict, path: Path | None = None) -> Path:
    from cli_anything_inkstitch.schema.bootstrap import PARAM_TABLE_PATH
    path = path or PARAM_TABLE_PATH
    path.write_text(json.dumps(param_table(schema), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path


# --- Warning -> element class table (P1-34) ---------------------------------
# Troubleshoot names an issue only by its message (`name` of a
# ValidationMessage subclass, lib/elements/validation.py) and a position.
# svg/issue_owner.py uses this table to drop candidate elements whose engine
# class can never raise that message — e.g. "Satin has no rungs" is
# instantiated only inside SatinColumn (lib/elements/satin_column.py
# SatinColumn.validation_warnings) — before paying for a confirming
# troubleshoot run. Mined, never hand-written (CLAUDE.md rule 2).

_MESSAGE_ROOTS = {"ValidationMessage", "ValidationWarning", "ValidationError"}
_ELEMENT_ROOT = "EmbroideryElement"


def _base_names(node: ast.ClassDef) -> list[str]:
    out = []
    for b in node.bases:
        if isinstance(b, ast.Name):
            out.append(b.id)
        elif isinstance(b, ast.Attribute):
            out.append(b.attr)
    return out


def _message_text(node: ast.ClassDef) -> str | None:
    """`name = _("...")` in the class body."""
    for stmt in node.body:
        if isinstance(stmt, ast.Assign) and any(
                isinstance(t, ast.Name) and t.id == "name" for t in stmt.targets):
            v = stmt.value
            if isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id == "_" \
                    and v.args and isinstance(v.args[0], ast.Constant):
                return v.args[0].value
            if isinstance(v, ast.Constant) and isinstance(v.value, str):
                return v.value
    return None


def extract_warning_owners(source_root: Path) -> dict[str, list[str]]:
    """{troubleshoot message name: [engine element classes that can raise it]}.

    An element class "can raise" a message when the message class is
    instantiated anywhere in its body or in a base element class's body
    (subclasses inherit the validation methods). Message classes are
    resolved in the module that instantiates them first (two modules define
    their own MultipleGuideLineWarning), then anywhere.
    """
    root = Path(source_root) / "lib" / "elements"
    defs: dict[tuple[str, str], ast.ClassDef] = {}
    for f in sorted(root.glob("*.py")):
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for n in tree.body:
            if isinstance(n, ast.ClassDef):
                defs[(f.name, n.name)] = n
    by_name: dict[str, list[tuple[str, str]]] = {}
    for key in defs:
        by_name.setdefault(key[1], []).append(key)

    def lookup(module: str, name: str) -> tuple[str, str] | None:
        if (module, name) in defs:
            return (module, name)
        keys = by_name.get(name) or []
        return keys[0] if len(keys) == 1 else None

    def ancestors(key: tuple[str, str], seen=None) -> list[tuple[str, str]]:
        seen = seen or set()
        out = []
        for b in _base_names(defs[key]):
            bk = lookup(key[0], b)
            if bk and bk not in seen:
                seen.add(bk)
                out.append(bk)
                out.extend(ancestors(bk, seen))
        return out

    def is_message(key) -> bool:
        return key[1] in _MESSAGE_ROOTS or any(a[1] in _MESSAGE_ROOTS for a in ancestors(key)) \
            or any(b in _MESSAGE_ROOTS for b in _base_names(defs[key]))

    def is_element(key) -> bool:
        return key[1] == _ELEMENT_ROOT or any(a[1] == _ELEMENT_ROOT for a in ancestors(key)) \
            or _ELEMENT_ROOT in _base_names(defs[key])

    def text_of(key) -> str | None:
        for k in [key, *ancestors(key)]:
            t = _message_text(defs[k])
            if t:
                return t
        return None

    own: dict[tuple[str, str], set[str]] = {}
    for key, node in defs.items():
        if not is_element(key):
            continue
        msgs = set()
        for sub in ast.walk(node):
            if isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name):
                mk = lookup(key[0], sub.func.id)
                if mk and is_message(mk) and (t := text_of(mk)):
                    msgs.add(t)
        own[key] = msgs

    owners: dict[str, set[str]] = {}
    for key in own:
        for k in [key, *ancestors(key)]:
            for t in own.get(k, ()):
                owners.setdefault(t, set()).add(key[1])
    return {t: sorted(v) for t, v in sorted(owners.items())}


def warning_owner_table(source_root: Path, version: str | None = None) -> dict:
    return {
        "inkstitch_version": version or detect_inkstitch_version(Path(source_root)),
        "generated_by": "cli-anything-inkstitch schema extract --write-clamp-table",
        "messages": extract_warning_owners(source_root),
    }


def write_warning_owner_table(source_root: Path, path: Path | None = None) -> Path:
    from cli_anything_inkstitch.schema.bootstrap import WARNING_OWNERS_PATH
    path = path or WARNING_OWNERS_PATH
    path.write_text(json.dumps(warning_owner_table(source_root), indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return path
