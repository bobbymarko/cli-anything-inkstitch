"""Brand profiles (P6-3): a brand's threads, fonts and defaults in one file.

A profile is JSON in ``$XDG_CONFIG_HOME/cli-anything-inkstitch/brands``
(same home as the params presets):

    {"name": "Summit Outfitters",
     "threads": [{"name": "Summit Navy", "hex": "#1b2a4a", "number": "1743"}],
     "fonts": {"primary": "barstitch_bold", "secondary": "excalibur_KOR"},
     "box": {"max_width_mm": 100, "max_height_mm": 20},
     "context": {"cap_style": "structured", "thread": "40wt polyester"}}

The threads reach the engine as a thread palette: ``install_palette`` writes
``InkStitch <name>.gpl`` into Inkscape's palettes folder, which the engine
searches before its bundled palettes (lib/threads/catalog.py
get_palettes_paths / load_palettes, 'InkStitch*.gpl' only), in the format
lib/threads/palette.py parse_palette_file reads: 'GIMP Palette', then
'Name: Ink/Stitch: <name>' (the engine strips exactly that prefix), a
columns line and a header line it skips, then 'R G B <name> <number>' rows
split as fields[:3] + fields[3].rsplit(" ", 1). So a thread number must be
one token and a row without one is silently dropped; that is checked here.
With the brand palette named in <metadata> thread-palette, every export
names its threads from it (lib/extensions/output.py, zip.py
match_and_apply_palette).
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")
# Context keys `document set-context` writes (commands/document.py); a brand
# may preset any of them.
CONTEXT_KEYS = ("material", "stretch", "thread", "stabilizer", "hoop_tension", "intent",
                "cap_style", "cap_frame")


def brands_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "cli-anything-inkstitch" / "brands"


def slug(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_").lower()
    if not s:
        raise ValueError(f"brand name {name!r} has no letters or digits")
    return s


def profile_path(name: str) -> Path:
    return brands_dir() / f"{slug(name)}.json"


def parse_thread(spec: str, index: int) -> dict:
    """'Summit Navy=#1b2a4a' or 'Summit Navy=#1b2a4a@1743'. Without a number
    the thread gets 'B<index>' (the engine drops rows that have none)."""
    if "=" not in spec:
        raise ValueError(f"thread {spec!r}: expected NAME=#RRGGBB[@NUMBER]")
    name, rest = spec.rsplit("=", 1)
    hexpart, _, number = rest.partition("@")
    return make_thread(name, hexpart, number or f"B{index}")


def make_thread(name: str, hexval: str, number: str) -> dict:
    name, number = name.strip(), str(number).strip()
    m = HEX_RE.match(hexval.strip())
    if not m:
        raise ValueError(f"thread {name!r}: color {hexval!r} is not #RRGGBB")
    if not name:
        raise ValueError("thread name is empty")
    if not number or any(c.isspace() for c in number):
        raise ValueError(f"thread {name!r}: number {number!r} must be one word "
                         "(the engine splits the row at the last space)")
    return {"name": name, "hex": "#" + m.group(1).lower(), "number": number}


def validate(profile: dict) -> dict:
    if not profile.get("name"):
        raise ValueError("brand needs a name")
    threads = [make_thread(t["name"], t["hex"], t["number"]) for t in profile.get("threads") or []]
    seen: dict[str, str] = {}
    for t in threads:
        # the engine keys a palette's threads by ThreadColor, whose equality
        # is the color, so two threads of one color would collapse into one
        if t["hex"] in seen:
            raise ValueError(f"threads {seen[t['hex']]!r} and {t['name']!r} have the same "
                             f"color {t['hex']}")
        seen[t["hex"]] = t["name"]
    box = {k: float(v) for k, v in (profile.get("box") or {}).items() if v is not None}
    for k, v in box.items():
        if k not in ("max_width_mm", "max_height_mm") or v <= 0:
            raise ValueError(f"box {k}={v}: expected positive max_width_mm / max_height_mm")
    ctx = {k: v for k, v in (profile.get("context") or {}).items() if v is not None}
    bad = sorted(set(ctx) - set(CONTEXT_KEYS))
    if bad:
        raise ValueError(f"unknown context key(s) {bad}; known: {', '.join(CONTEXT_KEYS)}")
    fonts = {k: v for k, v in (profile.get("fonts") or {}).items() if v}
    out = {"name": profile["name"], "threads": threads, "fonts": fonts, "box": box,
           "context": ctx}
    # P6-5 colorways (kept out of the dict above so other keys merge cleanly)
    colorways = validate_colorways(profile.get("colorways") or [])
    if colorways:
        out["colorways"] = colorways
    return out


def save(profile: dict, force: bool = False) -> Path:
    profile = validate(profile)
    path = profile_path(profile["name"])
    if path.exists() and not force:
        raise FileExistsError(str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")
    return path


def load(name_or_path: str) -> dict:
    p = Path(name_or_path)
    if not (p.suffix == ".json" and p.exists()):
        p = profile_path(name_or_path)
    if not p.exists():
        raise FileNotFoundError(name_or_path)
    return validate(json.loads(p.read_text(encoding="utf-8")))


def list_brands() -> list[dict]:
    d = brands_dir()
    out = []
    for p in sorted(d.glob("*.json")) if d.is_dir() else []:
        try:
            b = validate(json.loads(p.read_text(encoding="utf-8")))
        except (ValueError, KeyError, TypeError):
            continue
        out.append({"name": b["name"], "path": str(p), "threads": len(b["threads"]),
                    "fonts": b["fonts"]})
    return out


def palette_name(profile: dict) -> str:
    return profile["name"]


def gpl_text(profile: dict) -> str:
    return _gpl(palette_name(profile), profile["threads"])


def _gpl(name: str, threads: list[dict]) -> str:
    lines = ["GIMP Palette", f"Name: Ink/Stitch: {name}", "Columns: 4",
             "# RGB Value\tColor Name Number"]
    for t in threads:
        h = t["hex"]
        r, g, b = (int(h[i:i + 2], 16) for i in (1, 3, 5))
        lines.append(f"{r}\t{g}\t{b}\t{t['name']} {t['number']}")
    return "\n".join(lines) + "\n"


def install_palette(profile: dict, binary: str | None = None) -> Path:
    """Write the brand's palette where the engine looks first. A file name of
    the engine's own bundled palettes would shadow it, so the file is prefixed
    'InkStitch Brand '."""
    from cli_anything_inkstitch.embroidery.palettes import user_palettes_dir
    if not profile["threads"]:
        raise ValueError(f"brand {profile['name']!r} has no threads")
    d = user_palettes_dir(binary)
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"InkStitch Brand {slug(profile['name'])}.gpl"
    path.write_text(gpl_text(profile), encoding="utf-8")
    return path


# ---- colorways (P6-5) ---------------------------------------------------------
# A colorway is an ordered thread list, one per design color slot
# (embroidery/colorways.py design_slots). Stored in the profile as
# "colorways": [{"name": "Navy on white", "threads": [thread, ...]}].

def validate_colorways(rows: list) -> list[dict]:
    out, names = [], {}
    for cw in rows:
        name = str(cw.get("name") or "").strip()
        if not name:
            raise ValueError("colorway needs a name")
        key = slug(name)
        if key in names:
            raise ValueError(f"colorways {names[key]!r} and {name!r} have the same name")
        names[key] = name
        threads = [make_thread(t["name"], t["hex"], t["number"]) for t in cw.get("threads") or []]
        if not threads:
            raise ValueError(f"colorway {name!r} has no threads")
        _check_one_thread_per_color(threads, f"colorway {name!r}")
        out.append({"name": name, "threads": threads})
    return out


def _check_one_thread_per_color(threads: list[dict], where: str) -> None:
    """The engine keys a palette by color (ThreadColor equality is the RGB),
    so two different threads of one color can't both be named in an export.
    The same thread twice (two slots, one thread) is fine."""
    seen: dict[str, dict] = {}
    for t in threads:
        prev = seen.setdefault(t["hex"], t)
        if (prev["name"], prev["number"]) != (t["name"], t["number"]):
            raise ValueError(f"{where}: threads {prev['name']!r} and {t['name']!r} have the "
                             f"same color {t['hex']}")


def resolve_thread_ref(profile: dict, ref: str, index: int) -> dict:
    """One colorway thread from: a brand thread's name or number ('Summit
    Navy', '1743'); a shipped palette thread 'PALETTE:NUMBER' ('Madeira
    Polyneon:1801'); or a new thread 'NAME=#RRGGBB[@NUMBER]'."""
    ref = ref.strip()
    if "=" in ref:
        return parse_thread(ref, index)
    for t in profile["threads"]:
        if ref.lower() in (t["name"].lower(), t["number"].lower()):
            return dict(t)
    if ":" in ref:
        from cli_anything_inkstitch.embroidery.palettes import read_palette
        pal_name, _, number = ref.rpartition(":")
        pal = read_palette(pal_name.strip())
        if pal is None:
            raise ValueError(f"unknown palette {pal_name!r} (see `document list-palettes`)")
        hit = next((t for t in pal["threads"] if t["number"] == number.strip()), None)
        if hit is None:
            raise ValueError(f"{pal_name} has no thread {number!r}")
        return make_thread(hit["name"], hit["hex"], hit["number"])
    known = ", ".join(f"{t['name']} ({t['number']})" for t in profile["threads"]) or "none"
    raise ValueError(f"thread {ref!r} is not a {profile['name']} thread (known: {known}); "
                     "use PALETTE:NUMBER or NAME=#RRGGBB[@NUMBER] for others")


def get_colorway(profile: dict, name: str) -> dict:
    for cw in profile.get("colorways") or []:
        if slug(cw["name"]) == slug(name):
            return cw
    known = ", ".join(cw["name"] for cw in profile.get("colorways") or []) or "none"
    raise KeyError(f"brand {profile['name']!r} has no colorway {name!r} (known: {known})")


def set_colorway(profile: dict, name: str, threads: list[dict], force: bool = False) -> dict:
    """Profile with the colorway added (or replaced with force)."""
    rows = list(profile.get("colorways") or [])
    hit = [i for i, cw in enumerate(rows) if slug(cw["name"]) == slug(name)]
    if hit and not force:
        raise FileExistsError(name)
    new = {"name": name.strip(), "threads": threads}
    if hit:
        rows[hit[0]] = new
    else:
        rows.append(new)
    return validate({**profile, "colorways": rows})


def drop_colorway(profile: dict, name: str) -> dict:
    get_colorway(profile, name)
    rows = [cw for cw in profile.get("colorways") or [] if slug(cw["name"]) != slug(name)]
    return validate({**profile, "colorways": rows})


def colorway_palette_name(profile: dict, colorway: dict) -> str:
    return f"{profile['name']} / {colorway['name']}"


def install_colorway_palette(profile: dict, colorway: dict, binary: str | None = None) -> Path:
    """The colorway's own threads as an engine palette (same reader and
    folder as install_palette). Exports set <metadata> thread-palette to
    colorway_palette_name, and since the recolored design holds exactly
    these hexes, lib/threads/catalog.py apply_palette names every block by
    an exact match. A palette of only these threads also means a slot can
    never be named after some other brand thread of a nearby color."""
    from cli_anything_inkstitch.embroidery.palettes import user_palettes_dir
    d = user_palettes_dir(binary)
    d.mkdir(parents=True, exist_ok=True)
    rows, seen = [], set()
    for t in colorway["threads"]:
        if t["hex"] not in seen:
            seen.add(t["hex"])
            rows.append(t)
    path = d / f"InkStitch Brand {slug(profile['name'])} colorway {slug(colorway['name'])}.gpl"
    path.write_text(_gpl(colorway_palette_name(profile, colorway), rows), encoding="utf-8")
    return path


def write_profile(profile: dict) -> Path:
    """Overwrite an existing profile (colorway edits)."""
    return save(profile, force=True)
