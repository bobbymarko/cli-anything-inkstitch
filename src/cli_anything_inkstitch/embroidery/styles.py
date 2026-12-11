"""Named styles (P6-4): one reusable look for a whole design.

A preset (commands/params.py apply-preset) is one stitch type's params for
one element. A style is a set of them keyed by stitch type, applied to
every element of a design at once: each element gets the params of its own
type and keeps its type. A style lives in
``$XDG_CONFIG_HOME/cli-anything-inkstitch/styles/<slug>.json`` (beside the
presets and brands):

    {"name": "Summit cap",
     "description": "structured front, crisp satins",
     "brand": "Summit Outfitters",                     # optional link
     "presets": {"auto_fill": "cap-structured-fill"},  # optional: a preset's params
     "stitch_types": {"satin_column": {"pull_compensation_mm": "0.3"}}}

``stitch_types`` wins over ``presets`` for the same param. Built-in styles
ship in ``styles/`` next to the built-in presets; a user style of the same
slug shadows one.

Engine contract: a style writes nothing a preset or ``params set`` would
not. Its param names and value encodings are the mined schema's
(schema/extract.py), checked by schema/validate.py validate_param on save
AND on apply, so a style file edited by hand cannot smuggle in a name the
engine would silently ignore. The attributes that DEFINE a stitch type
(the schema's ``defining_attribute``: satin_column, fill_method,
stroke_method, bean_stitch_repeats, ...) are never part of a style, so
applying one never re-types an element.
"""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from pathlib import Path

BUILTIN_STYLE_DIR = Path(__file__).resolve().parent.parent / "styles"


def styles_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "cli-anything-inkstitch" / "styles"


def slug(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "-", name).strip("-").lower()
    if not s:
        raise ValueError(f"style name {name!r} has no letters or digits")
    return s


def style_path(name: str) -> Path:
    """User style first, then the built-in one; the user path when neither."""
    user = styles_dir() / f"{slug(name)}.json"
    if user.exists():
        return user
    builtin = BUILTIN_STYLE_DIR / f"{slug(name)}.json"
    return builtin if builtin.exists() else user


def defining_names(schema: dict) -> set[str]:
    """Every attribute that marks some stitch type (mined, schema/extract.py)."""
    return {st["defining_attribute"]["name"] for st in schema["stitch_types"].values()
            if st.get("defining_attribute")}


def style_type(stitch_type: str) -> str:
    """The schema key an element's classify() result is styled under.

    classify() returns the element's fill_method for a fill that sets one;
    the engine's default fill id (3.3.0: tatami_fill) and the pre-rename
    'auto_fill' both sew as the schema's auto_fill (schema/probe.py
    fill_method_aliases, lib/elements/fill_stitch.py to_stitch_groups).
    """
    from cli_anything_inkstitch.schema.probe import fill_method_aliases
    return "auto_fill" if stitch_type in fill_method_aliases() else stitch_type


def check_params(schema: dict, stitch_type: str, params: dict) -> dict:
    """Normalized {name: value} for one stitch type; raises UserError on an
    unknown type, an unknown name, a bad value, or a type-defining name."""
    from cli_anything_inkstitch.errors import UserError
    from cli_anything_inkstitch.schema.validate import validate_param
    st = schema["stitch_types"].get(stitch_type)
    if not st:
        raise UserError(f"style names unknown stitch type {stitch_type!r} "
                        f"(known: {', '.join(sorted(schema['stitch_types']))})")
    banned = defining_names(schema)
    out = {}
    for k, v in params.items():
        if k in banned:
            raise UserError(f"{stitch_type}.{k} defines a stitch type; a style never "
                            f"re-types an element (use params set --stitch-type)")
        out[k] = validate_param(st, k, v)
    return out


def resolve(data: dict, schema: dict) -> dict[str, dict]:
    """{stitch_type: {param: value}} with preset references expanded."""
    from cli_anything_inkstitch.commands.params import _preset_path
    from cli_anything_inkstitch.errors import UserError
    merged: dict[str, dict] = {}
    for st, preset in (data.get("presets") or {}).items():
        pf = _preset_path(preset)
        if not pf.exists():
            raise UserError(f"style {data.get('name')!r}: preset {preset!r} not found")
        pdata = json.loads(pf.read_text())
        if pdata.get("stitch_type") not in (None, st):
            raise UserError(f"style {data.get('name')!r}: preset {preset!r} is for "
                            f"{pdata['stitch_type']}, not {st}")
        merged.setdefault(st, {}).update(pdata.get("params") or {})
    for st, params in (data.get("stitch_types") or {}).items():
        merged.setdefault(st, {}).update(params or {})
    return {st: check_params(schema, st, p) for st, p in merged.items() if p}


def load(name_or_path: str) -> tuple[dict, Path]:
    from cli_anything_inkstitch.errors import UserError
    p = Path(name_or_path)
    if not (p.suffix == ".json" and p.exists()):
        p = style_path(name_or_path)
    if not p.exists():
        raise UserError(f"style not found: {name_or_path} (looked in {styles_dir()} "
                        f"and the built-in styles)")
    try:
        return json.loads(p.read_text(encoding="utf-8")), p
    except json.JSONDecodeError as e:
        raise UserError(f"style {p} is not valid JSON: {e}") from e


def save(data: dict, schema: dict, force: bool = False) -> Path:
    from cli_anything_inkstitch.errors import UserError
    resolve(data, schema)                       # validate before writing
    path = styles_dir() / f"{slug(data['name'])}.json"
    if path.exists() and not force:
        raise UserError(f"style {data['name']!r} exists ({path}); pass --force to replace it")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return path


def list_styles(brand: str | None = None) -> list[dict]:
    out, seen = [], set()
    for folder, builtin in ((styles_dir(), False), (BUILTIN_STYLE_DIR, True)):
        for p in sorted(folder.glob("*.json")) if folder.is_dir() else []:
            if p.stem in seen:                  # a user style shadows the built-in one
                continue
            seen.add(p.stem)
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                out.append({"name": p.stem, "error": "invalid_json", "builtin": builtin})
                continue
            if brand and (not d.get("brand") or slug(d["brand"]) != slug(brand)):
                continue
            types = sorted(set(d.get("presets") or {}) | set(d.get("stitch_types") or {}))
            out.append({"name": d.get("name", p.stem), "slug": p.stem, "builtin": builtin,
                        "brand": d.get("brand"), "description": d.get("description"),
                        "stitch_types": types, "path": str(p)})
    return out


def capture(elems: list, schema: dict, skip: set[str] = frozenset()) -> tuple[dict, list]:
    """A style from elements: per stitch type, the params every element of
    that type sets to the same value.

    A param one element sets and another leaves at the engine default, or
    sets differently, is shape-specific (a fill's angle, a start point) and
    is reported under ``varies`` instead of captured. Returns
    (stitch_types, varies).
    """
    from cli_anything_inkstitch.svg.attrs import iter_inkstitch_attrs
    from cli_anything_inkstitch.svg.elements import classify
    banned = defining_names(schema)
    groups: dict[str, list[dict]] = {}
    for e in elems:
        st = style_type(classify(e))
        if st not in schema["stitch_types"]:
            continue                            # unassigned, legacy, ...
        known = schema["stitch_types"][st]["params"]
        groups.setdefault(st, []).append(
            {k: v for k, v in iter_inkstitch_attrs(e)
             if k in known and k not in banned and k not in skip})
    captured, varies = {}, []
    for st, rows in groups.items():
        names = sorted({k for r in rows for k in r})
        keep = {}
        for k in names:
            values = Counter(r.get(k) for r in rows)
            if len(values) == 1:
                keep[k] = rows[0][k]
            else:
                varies.append({"stitch_type": st, "param": k,
                               "values": {("(default)" if v is None else v): n
                                          for v, n in values.most_common()}})
        if keep:
            captured[st] = keep
    return captured, varies
