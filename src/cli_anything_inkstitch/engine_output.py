"""Judge an Ink/Stitch call by what it produced, not by its exit code (ROADMAP P1-2).

The engine exits 0 on several failures (inkstitch/inkstitch.py, the
non-debug branch around ``extension.run``): an ``InkstitchException`` or an
unreadable SVG is reported with ``inkex.errormsg`` -- a message on stderr --
and the process still ``sys.exit(0)``s. ``lib/extensions/base.py
no_elements_error`` does the same when nothing in the document is stitchable,
and then:

* ``output`` (lib/extensions/output.py ``effect``) exits 0 with **empty
  stdout** -- we used to write a 0-byte machine file and report success;
* ``zip`` (lib/extensions/zip.py ``effect``) returns early, so inkex echoes
  **the input SVG** to stdout -- we used to save that SVG as ``.zip``; with no
  formats selected it writes an **empty zip** after ``errormsg``;
* ``stitch_plan_preview`` likewise echoes the input SVG with no
  ``__inkstitch_stitch_plan__`` layer.

Each check below names what a good result must contain and raises
``EngineOutputError`` (exit 3, like every engine failure) with the engine's
own stderr message, so the caller sees *why* (e.g. "There are no objects in
the entire document that Ink/Stitch knows how to work with.").
"""

from __future__ import annotations

import io
import os
import tempfile
import zipfile

from lxml import etree

from cli_anything_inkstitch.errors import BinaryError

STITCH_PLAN_LAYER_ID = "__inkstitch_stitch_plan__"


class EngineOutputError(BinaryError):
    """The engine exited 0 but its output is missing or not what was asked for."""

    error_type = "EngineOutputError"

    def __init__(self, extension: str, problem: str, stderr: str = ""):
        self.extension = extension
        self.returncode = 0
        self.stderr = stderr or ""
        self.problem = problem
        msg = f"inkstitch --extension={extension} exited 0 but {problem}"
        engine_says = engine_message(stderr)
        if engine_says:
            msg += f". Ink/Stitch says: {engine_says}"
        # skip BinaryError.__init__: its message format assumes a non-zero exit
        Exception.__init__(self, msg)


def engine_message(stderr: str | bytes | None, limit: int = 500) -> str:
    """The engine's stderr as one readable line (errormsg text), or ''."""
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", "replace")
    text = " ".join(line.strip() for line in (stderr or "").splitlines() if line.strip())
    return text[:limit]


def _pyembroidery_reader(fmt: str):
    """pyembroidery's reader for an extension, or None (png/svg/txt are write-only)."""
    from pyembroidery.PyEmbroidery import supported_formats
    for f in supported_formats():
        if f.get("extension") == fmt.lower() and "reader" in f:
            return f
    return None


def count_stitches(data: bytes, fmt: str) -> int | None:
    """Stitch records in a machine file, decoded by pyembroidery; None if the
    format has no reader. Raises ValueError if the bytes don't decode."""
    if _pyembroidery_reader(fmt) is None:
        return None
    import pyembroidery as pe
    fd, path = tempfile.mkstemp(suffix="." + fmt.lower())
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        try:
            pattern = pe.read(path)
        except Exception as e:  # noqa: BLE001 - any reader failure means "doesn't decode"
            raise ValueError(str(e) or type(e).__name__) from e
    finally:
        os.unlink(path)
    if pattern is None:
        raise ValueError("pyembroidery could not read it")
    return sum(1 for _x, _y, c in pattern.stitches if (c & pe.COMMAND_MASK) == pe.STITCH)


# JEF has no trim command: pyembroidery's JefWriter (which the engine uses,
# lib/output.py write_embroidery_file) stores a trim as three zero-length
# jumps. The default reader drops zero jumps and calls every jump > 3 mm a
# trim, so it loses real trims and invents one per long satin stitch (P1-5,
# docs/evidence/P1-5/README.md). Read JEF with these settings.
JEF_READ_SETTINGS = {"trims": True, "trim_at": 3, "trim_distance": None}


def decode_machine_file(path: str, fmt: str | None = None) -> dict:
    """What a machine file holds, decoded by pyembroidery (P2-1).

    Coordinates are pyembroidery's 0.1 mm units. A *stitch* length is the
    distance between two consecutive STITCH records only: the record after a
    JUMP or TRIM starts a new run, so travel never counts as a stitch.
    Formats split long stitches (DST > ~12.1 mm, JEF > 12.7 mm) into
    jump + stitch, so a stitch-only measure under-reports them. The thread
    on the fabric runs from one needle drop to the next unless a trim (or
    colour change / stop) cuts it, whatever jumps the frame makes between:
    `longest_thread_mm` measures that. It is the same in every format (a
    14 mm satin stitch is 14 mm whether stored whole or split), and it also
    catches untrimmed travel, which never shows as a stitch (CLAUDE.md 4a).
    Raises ValueError when the file has no reader or does not decode.
    """
    import math

    import pyembroidery as pe
    ext = (fmt or os.path.splitext(path)[1].lstrip(".")).lower()
    if _pyembroidery_reader(ext) is None:
        raise ValueError(f"no reader for .{ext} files")
    try:
        pattern = pe.read(path, JEF_READ_SETTINGS if ext == "jef" else None)
    except Exception as e:  # noqa: BLE001
        raise ValueError(str(e) or type(e).__name__) from e
    if pattern is None:
        raise ValueError("pyembroidery could not read it")

    counts = {"stitches": 0, "jumps": 0, "trims": 0, "color_changes": 0, "stops": 0}
    longest_stitch = longest_jump = longest_thread = 0.0
    xs, ys = [], []
    prev = None          # previous needle position
    prev_was_stitch = False
    last_drop = None     # last needle drop with the thread still uncut
    for x, y, c in pattern.stitches:
        cmd = c & pe.COMMAND_MASK
        if cmd == pe.STITCH:
            counts["stitches"] += 1
            xs.append(x)
            ys.append(y)
            if prev is not None and prev_was_stitch:
                longest_stitch = max(longest_stitch, math.hypot(x - prev[0], y - prev[1]))
            if last_drop is not None:
                longest_thread = max(longest_thread,
                                     math.hypot(x - last_drop[0], y - last_drop[1]))
            prev, prev_was_stitch, last_drop = (x, y), True, (x, y)
            continue
        if cmd == pe.JUMP:
            counts["jumps"] += 1
            if prev is not None:
                longest_jump = max(longest_jump, math.hypot(x - prev[0], y - prev[1]))
            prev = (x, y)
        elif cmd == pe.TRIM:
            counts["trims"] += 1
            last_drop = None
        elif cmd in (pe.COLOR_CHANGE, pe.NEEDLE_SET):
            counts["color_changes"] += 1
            last_drop = None
        elif cmd == pe.STOP:
            counts["stops"] += 1
            last_drop = None
        prev_was_stitch = False
    # NEEDLE_SET formats announce the first needle too; that is no change
    first = next((c & pe.COMMAND_MASK for _x, _y, c in pattern.stitches
                  if (c & pe.COMMAND_MASK) in (pe.STITCH, pe.NEEDLE_SET)), None)
    if first == pe.NEEDLE_SET:
        counts["color_changes"] -= 1
    bbox = None
    if xs:
        bbox = {"min_x_mm": min(xs) / 10, "min_y_mm": min(ys) / 10,
                "max_x_mm": max(xs) / 10, "max_y_mm": max(ys) / 10,
                "width_mm": round((max(xs) - min(xs)) / 10, 2),
                "height_mm": round((max(ys) - min(ys)) / 10, 2)}
    return {
        "format": ext,
        **counts,
        "threads": len(pattern.threadlist),
        "longest_stitch_mm": round(longest_stitch / 10, 2),
        "longest_jump_mm": round(longest_jump / 10, 2),
        "longest_thread_mm": round(longest_thread / 10, 2),
        "bounding_box": bbox,
        **({"read_settings": JEF_READ_SETTINGS} if ext == "jef" else {}),
    }


def check_machine_file(data: bytes | None, fmt: str, stderr: str = "",
                       extension: str = "output") -> int | None:
    """`output` result: non-empty and, where pyembroidery can read the format,
    decodes with at least one stitch. Returns the stitch count (None when the
    format is write-only, e.g. png/svg/txt)."""
    if not data:
        raise EngineOutputError(extension, f"wrote no {fmt} data", stderr)
    try:
        n = count_stitches(data, fmt)
    except ValueError as e:
        raise EngineOutputError(extension, f"its {fmt} output does not decode ({e})", stderr) from e
    if n == 0:
        raise EngineOutputError(extension, f"its {fmt} output has no stitches", stderr)
    return n


def check_zip(data: bytes | None, formats: list[str], stderr: str = "",
              extension: str = "zip") -> list[str]:
    """`zip` result: a zip archive holding a file for every requested format
    (named by extension; the threadlist is ``*_threadlist.txt`` and the
    realistic render ``*_realistic.png``, the simple one ``*_simple.png``, lib/extensions/zip.py
    ``generate_output_files``). Returns the names."""
    if not data:
        raise EngineOutputError(extension, "wrote no zip data", stderr)
    try:
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
    except zipfile.BadZipFile as e:
        raise EngineOutputError(extension, "its output is not a zip archive", stderr) from e
    if not names:
        raise EngineOutputError(extension, "its zip archive is empty", stderr)
    missing = []
    for fmt in formats:
        if fmt == "threadlist":
            ok = any(n.endswith("_threadlist.txt") for n in names)
        elif fmt in ("png-realistic", "png_realistic"):
            ok = any(n.endswith("_realistic.png") for n in names)
        elif fmt in ("png-simple", "png_simple"):
            ok = any(n.endswith("_simple.png") for n in names)
        else:
            ok = any(n.lower().endswith("." + fmt.lower()) for n in names)
        if not ok:
            missing.append(fmt)
    if missing:
        raise EngineOutputError(
            extension, f"its zip archive has no {', '.join(missing)} file (has: {', '.join(names)})", stderr)
    return names


def check_plan_svg(data: bytes | None, stderr: str = "",
                   extension: str = "stitch_plan_preview") -> etree._Element:
    """`stitch_plan_preview` result: an SVG containing the stitch-plan layer
    (lib/extensions/stitch_plan_preview.py ``effect`` adds
    ``__inkstitch_stitch_plan__``). Returns the parsed root."""
    if not data:
        raise EngineOutputError(extension, "wrote no SVG", stderr)
    try:
        root = etree.fromstring(data)
    except etree.XMLSyntaxError as e:
        raise EngineOutputError(extension, f"its output is not SVG ({e})", stderr) from e
    if root.find(f".//*[@id='{STITCH_PLAN_LAYER_ID}']") is None:
        raise EngineOutputError(extension, "its output has no stitch plan", stderr)
    return root


def attribute_issue_ids(binary: str, svg_path: str, issues: list[dict],
                        ids: list[str] | None = None) -> None:
    """Add the owning element's ``id`` to each troubleshoot issue (P1-23).

    The engine names only an ``inkscape:label`` and a position
    (lib/extensions/troubleshoot.py insert_pointer). svg/issue_owner.py maps
    the position to element geometry and settles ties by re-running
    troubleshoot on each tied element alone. Never raises: an issue it cannot
    place gets ``id: None``.
    """
    if not issues:
        return
    from lxml import etree

    from cli_anything_inkstitch.binary import run_extension_full
    from cli_anything_inkstitch.svg import issue_owner
    from cli_anything_inkstitch.svg.validation import parse_validation_layer

    def confirm(eid: str) -> list[dict]:
        try:
            out, _ = run_extension_full(binary, "troubleshoot", svg_path, ids=[eid],
                                        capture_stdout=True)
            return parse_validation_layer(out)["issues"] if out else []
        except Exception:  # noqa: BLE001
            return []

    try:
        root = etree.parse(svg_path).getroot()
        issue_owner.attribute(root, issues, confirm=confirm, ids=ids)
    except Exception:  # noqa: BLE001 - attribution is a convenience, never a failure
        for i in issues:
            i.setdefault("id", None)


def engine_check(binary: str, svg_path: str, ids: list[str] | None = None) -> dict:
    """The engine's own validation of what is being exported, for the export
    payload (AUDIT H4). Never raises: export does not block on it.

    Runs the `troubleshoot` extension over the same selection the export used
    (lib/extensions/troubleshoot.py ``_get_and_insert_problems``: every
    selected element's ``validation_errors()`` and ``validation_warnings()``;
    no selection = whole document, lib/extensions/base.py ``get_nodes``) and
    parses its ``__validation_layer__`` (svg/validation.py). These are the
    warnings the engine stitches through silently — a one-rail "satin" becomes
    a straight run ("Too narrow satin"), a zero-area fill vanishes ("Border
    crosses itself") — while the machine file still decodes fine.
    """
    from cli_anything_inkstitch.binary import run_extension_full
    from cli_anything_inkstitch.svg.validation import parse_validation_layer

    try:
        stdout, stderr = run_extension_full(binary, "troubleshoot", svg_path,
                                            ids=list(ids or []), capture_stdout=True)
    except Exception as e:  # noqa: BLE001 - a failed check must not fail the export
        return {"checked": False, "reason": f"troubleshoot failed: {e}"}
    # troubleshoot always returns the document; empty stdout = it never ran
    if not stdout:
        return {"checked": False,
                "reason": "troubleshoot returned no document" +
                          (f": {engine_message(stderr)}" if engine_message(stderr) else "")}
    try:
        parsed = parse_validation_layer(stdout)
    except Exception as e:  # noqa: BLE001
        return {"checked": False, "reason": f"troubleshoot output unreadable: {e}"}
    attribute_issue_ids(binary, svg_path, parsed["issues"], ids=ids)
    issues = [{k: i[k] for k in ("category", "name", "id", "id_candidates", "label", "x_mm", "y_mm")
               if k in i}
              for i in parsed["issues"]]
    return {"checked": True,
            "errors": len(parsed["errors"]),
            "warnings": len(parsed["warnings"]),
            "type_warnings": len(parsed["type_warnings"]),
            "issues": issues}
