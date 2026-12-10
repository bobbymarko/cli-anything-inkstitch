"""Validate param values against the schema."""

from __future__ import annotations

from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.svg.attrs import parse_bool


def validate_param(stitch_type_schema: dict, param_name: str, raw_value) -> str:
    """Validate raw_value (str|bool|int|float) for the given param.

    Returns the normalized string form (suitable for writing to the SVG attr).
    Raises UserError on failure.
    """
    params = stitch_type_schema.get("params", {})
    if param_name not in params:
        raise UserError(
            f"unknown param '{param_name}' for this stitch type "
            f"(known: {', '.join(sorted(params)) or 'none'})"
        )
    spec = params[param_name]
    ptype = spec.get("type")
    kind = spec.get("value_kind")

    # value_kind is the engine's READ contract (mined from get_*_param calls
    # in the inkstitch source) and outranks the GUI-declared type when they
    # disagree — e.g. pull_compensation_percent is declared float but the
    # engine reads a space-separated per-side list; staggers is declared int
    # but read as float. Dropdowns keep their index handling below (their
    # get_int_param read is exactly the index contract).
    if ptype != "dropdown":
        if kind in ("multi_float", "multi_int"):
            parts = str(raw_value).replace(",", " ").split()
            if not parts:
                raise UserError(f"{param_name}: expected one or more values")
            out = []
            for part in parts:
                try:
                    v = int(part) if kind == "multi_int" else float(part)
                except ValueError as e:
                    raise UserError(
                        f"{param_name}: {part!r} is not "
                        f"{'an int' if kind == 'multi_int' else 'a number'} "
                        f"(space-separated list allowed)") from e
                _check_range(param_name, v, spec)
                out.append(str(v) if kind == "multi_int" else _fmt_float(v))
            return " ".join(out)
        if kind == "float" and ptype == "int":
            ptype = "float"     # engine is more permissive than the GUI type
        if kind == "string" and ptype in ("float", "int"):
            # declared numeric but read as a raw string (e.g.
            # fill_underlay_angle: space-separated multi-pass angles)
            parts = str(raw_value).replace(",", " ").split()
            try:
                [float(p) for p in parts]
            except ValueError as e:
                raise UserError(
                    f"{param_name}: expected number(s), got {raw_value!r}") from e
            return " ".join(parts)

    if ptype == "boolean":
        if isinstance(raw_value, bool):
            return "True" if raw_value else "False"
        try:
            return "True" if parse_bool(str(raw_value)) else "False"
        except ValueError as e:
            raise UserError(f"{param_name}: {e}") from e

    if ptype == "int":
        try:
            v = int(str(raw_value))
        except ValueError as e:
            raise UserError(f"{param_name}: not an int: {raw_value!r}") from e
        _check_range(param_name, v, spec)
        return str(v)

    if ptype == "float":
        try:
            v = float(str(raw_value))
        except ValueError as e:
            raise UserError(f"{param_name}: not a float: {raw_value!r}") from e
        _check_range(param_name, v, spec)
        return _fmt_float(v)

    if ptype == "string":
        s = str(raw_value)
        enum = spec.get("enum")
        if enum and s not in enum:
            raise UserError(
                f"{param_name}: must be one of {enum}, got {s!r}"
            )
        return s

    if ptype == "dropdown":
        # Ink/Stitch reads dropdown params with get_int_param(): the stored
        # value is the option INDEX; labels are GUI-only. Accept an index, an
        # exact label, or a snake_case label form — normalize to the index
        # string. (These used to pass through unvalidated, so values like
        # "miter" got written and were silently ignored at stitch time.)
        options = [str(o) for o in (spec.get("options") or spec.get("enum") or [])]
        s = str(raw_value).strip()
        if not options:
            return s
        if s.isdigit() and int(s) < len(options):
            return s
        token = s.lower().replace(" ", "_")
        for i, o in enumerate(options):
            if token == o.lower().replace(" ", "_"):
                return str(i)
        raise UserError(
            f"{param_name}: must be an option index (0–{len(options) - 1}) "
            f"or one of {options}, got {s!r}"
        )

    if ptype == "combo":
        # Ink/Stitch reads combo params with plain get_param(): the stored
        # value is the ParamOption id string, NOT an index (fill_stitch.py
        # fill_method → get_param('fill_method', 'auto_fill'); stroke.py
        # stroke_method likewise). An unknown value is silently ignored at
        # stitch time (the getter falls back to its default), so reject
        # anything outside the mined ids. Accept an id verbatim or a GUI
        # label ("Contour Fill" → contour_fill).
        options = [str(o) for o in (spec.get("options") or spec.get("enum") or [])]
        s = str(raw_value).strip()
        if not options:
            return s     # options the extractor couldn't mine — pass through
        if s in options:
            return s
        token = s.lower().replace(" ", "_")
        labels = [str(x) for x in (spec.get("option_labels") or [])]
        for i, lab in enumerate(labels):
            if token == lab.lower().replace(" ", "_"):
                return options[i]
        for o in options:
            if token == o.lower():
                return o
        raise UserError(
            f"{param_name}: must be one of {options}, got {s!r}"
        )

    # Unknown type (e.g. random_seed) — pass through as string
    return str(raw_value)


def _check_range(name: str, value, spec: dict) -> None:
    """Refuse values the engine would silently replace.

    engine_min / engine_max are mined from the reading property's clamp
    (schema/extract.py _engine_clamps; e.g. lib/elements/fill_stitch.py
    FillStitch.row_spacing `max(..., 0.1 * PIXELS_PER_MM)`). A value past one
    is stitched as the bound, so writing it is a silent no-op — refuse it.

    The plain min / max keys are hand-picked "usual" ranges carried from
    schema/bootstrap.py, not engine facts: they only warn (range_warnings).
    """
    lo = spec.get("engine_min")
    hi = spec.get("engine_max")
    src = spec.get("engine_clamp_source")
    where = f" ({src})" if src else ""
    if lo is not None and value < lo:
        raise UserError(
            f"{name}: {_fmt_float(float(value))} is below the engine's minimum "
            f"{_fmt_float(float(lo))} — Ink/Stitch would silently stitch it as "
            f"{_fmt_float(float(lo))}{where}")
    if hi is not None and value > hi:
        raise UserError(
            f"{name}: {_fmt_float(float(value))} is above the engine's maximum "
            f"{_fmt_float(float(hi))} — Ink/Stitch would silently stitch it as "
            f"{_fmt_float(float(hi))}{where}")


def range_warnings(stitch_type_schema: dict, param_name: str, value: str) -> list[str]:
    """Warnings for legal-but-unusual values of an already-validated param.

    `value` is the stored attribute string. The usual range is the param's
    plain min / max — a starting-point range, not an engine limit — so values
    outside it are written, with a warning.
    """
    spec = (stitch_type_schema.get("params") or {}).get(param_name) or {}
    lo, hi = spec.get("min"), spec.get("max")
    if lo is None and hi is None:
        return []
    # The read contract decides what is a number: running_stitch_length_mm is
    # declared a string but read as a float list (value_kind multi_float).
    kind = spec.get("value_kind")
    if kind == "string" or (kind not in ("int", "float", "multi_int", "multi_float")
                            and spec.get("type") not in ("int", "float")):
        return []
    out = []
    for part in str(value).replace(",", " ").split():
        try:
            v = float(part)
        except ValueError:
            continue
        if (lo is not None and v < lo) or (hi is not None and v > hi):
            rng = (f"{_fmt_float(float(lo)) if lo is not None else '…'}–"
                   f"{_fmt_float(float(hi)) if hi is not None else '…'}")
            out.append(
                f"{param_name}: {_fmt_float(v)} is outside the usual range {rng} "
                f"(a starting-point range, not an engine limit — written anyway)")
    return out


def _fmt_float(v: float) -> str:
    if v == int(v):
        return f"{int(v)}"
    return f"{v:g}"


def validate_geometry(stitch_type: str, schema: dict, elem) -> list[str]:
    """Return a list of geometry compatibility issues (empty if ok)."""
    from cli_anything_inkstitch.svg.elements import has_fill, has_stroke

    st = schema["stitch_types"].get(stitch_type)
    if not st:
        return [f"unknown stitch type: {stitch_type}"]
    issues: list[str] = []
    reqs = st.get("geometry_requirements", [])
    if "stroke" in reqs and not has_stroke(elem):
        issues.append(f"stitch type '{stitch_type}' requires the path to have a stroke")
    if "closed_filled_path" in reqs and not has_fill(elem):
        issues.append(f"stitch type '{stitch_type}' requires a fill color")
    return issues


RIPPLE_SKIP_PARAMS = ("skip_start", "skip_end", "line_count", "min_line_dist_mm")


def ripple_skip_warning(attrs: dict) -> str | None:
    """Warn when a ripple's skips are silently dropped by the engine.

    `attrs` maps a ripple element's inkstitch param names to stored strings.
    The engine drops BOTH skips when skip_start + skip_end >= the line count
    (lib/stitches/ripple_stitch.py _adjust_skip), reading them as
    abs(get_int_param) and the count as max(get_int_param('line_count', 10), 1)
    (lib/elements/stroke.py Stroke.skip_start/skip_end/line_count). With
    min_line_dist_mm set the count comes from the geometry instead, so this
    cannot judge it and stays quiet. Measured in
    docs/evidence/P1-32/ripple.py: skip_start 10 on 10 lines sews all 10.
    """
    if attrs.get("min_line_dist_mm") not in (None, ""):
        return None

    def as_int(name, default):
        try:
            return int(str(attrs.get(name, default)).strip())
        except ValueError:
            return default

    start = abs(as_int("skip_start", 0))
    end = abs(as_int("skip_end", 0))
    lines = max(as_int("line_count", 10), 1)
    if start + end and start + end >= lines:
        return (f"skip_start + skip_end ({start} + {end}) >= line_count ({lines}): "
                "Ink/Stitch ignores both skips and sews every line "
                "(lib/stitches/ripple_stitch.py _adjust_skip)")
    return None
