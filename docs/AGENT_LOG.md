# Agent Log

Newest entries at the bottom. Every agent adds one entry per task. Keep entries short; this is how the next agent learns what you know.

## Template

```
### <TASK-ID> — <short title>
- Date / agent: 
- Branch / PR: 
- Status: done | blocked | partial
- What changed: 
- How it was verified (tests, evidence folder): 
- Lessons / gotchas for future agents: 
- Follow-up tasks added to ROADMAP: 
- Needs Ruky to test on a machine?: yes/no — what to check
```

---

<!-- Entries go below this line -->

### P0-1 — Dev environment, Ink/Stitch install, full test suite
- Date / agent: 2026-12-09 / Claude Code (cloud session 01TBisgkDngJeUEA18NxKjV6)
- Branch / PR: `claude/inkstitch-cli-setup-99ou31` / no PR
- Status: done
- What changed: no code. Added `docs/ROADMAP.md`, `docs/WHITEPAPER.md`, `docs/AGENT_LOG.md` (supplied by Ruky; they did not exist in the repo before). Environment set up as below.
- Versions:
  - Python 3.13.18 (Ubuntu 24.04 container), pip 24.0; `pip install -e '.[dev]'` → cli-anything-inkstitch 0.1.3, pyembroidery 1.5.1, shapely 2.2.0, scipy 1.18.1, svgelements 1.9.6, fonttools 4.69.1, vtracer 1.0.0 (broken, see below → downgraded to 0.6.15).
  - Ink/Stitch **v3.3.0** (linux-x86_64, built 2026-07-31), release asset `inkstitch-3.3.0-linux-x86_64.tar.xz` extracted to `~/.config/inkscape/extensions/inkstitch/` (a `binary.discover()` search path). `detect_binary_version` → 3.3.0.
  - Engine source: `git clone --depth 1 --branch v3.3.0 https://github.com/inkstitch/inkstitch ./inkstitch` (gitignored). `schema extract` → schema-3.3.0.json, 19 stitch types, 145 params; matches the binary, so no `schema_warning`.
  - Inkscape: **not installed** (only needed for `--raster` previews / `preview rasterize`).
- How it was verified:
  - Full suite (`pytest tests/`, ~55 min wall clock in this container): **1044 passed, 1 failed, 13 skipped, 2 xfailed**.
    - FAILED `tests/test_lineart.py::TestDigitizeLineartEndToEnd::test_raster_becomes_verified_routed_design` — `module 'vtracer' has no attribute 'convert_image_to_svg_py'`. vtracer 1.0.0 dropped that function; `pyproject.toml` pins only `vtracer>=0.6`. With `vtracer==0.6.15` all of `tests/test_lineart.py` passes. → P1-8.
    - SKIPPED: 5 BX font fixtures + 5 .rde corpus fixtures (licensed, gitignored — expected); 1 planner smoke test (`stitchpilot` not installed — expected, optional); 2 `TestShippedFonts` — **not expected**: binary is installed but `shipped_fonts_dir` only knows the macOS layout. → P1-9.
  - Engine smoke test (control with a known answer): a 140 px (= 37.04 mm) square, `document open` → `export file --format dst`, decoded with pyembroidery: 2281 stitches, 2 jumps, 0 trims, 0 color changes, bounds exactly ±18.5 mm (37 × 37 mm). Plotted the decoded stitches: a full tatami fill with underlay, no stray travel outside the shape.
- Lessons / gotchas for future agents:
  - **The Linux binary crashes on every extension until `libwayland-server0` is installed** (`ImportError: libwayland-server.so.0` from bundled wx, imported via `lib/extensions/__init__ → about → gui`). Exit code 1 with a traceback, so the CLI reports a `BinaryError` — at least it's not silent. `ldd` lists ~14 other missing libs in the bundle; none are on the extension import path, don't chase them.
  - The release asset name is `inkstitch-3.3.0-linux-x86_64.tar.xz` (no `v`); the GitHub releases API is blocked in this sandbox but the download URL works.
  - Don't start a full-suite run before the binary works: binary-backed tests fail rather than skip when `discover()` finds a binary that can't start.
  - CLI usability notes for P0-4 (AUDIT): every path (`--project`, `--svg`, `--out`) must be absolute; the root-level `--project` flag is not inherited by `document open` (it needs its own `--project`).
  - Setup script (tested from the checkout's parent dir; run it by hand in a fresh container — saving it as the cloud environment's setup script needs Ruky to approve from claude.ai or a current app):
    ```bash
    apt-get install -y -q libwayland-server0 || (apt-get update -q && apt-get install -y -q libwayland-server0)
    if [ ! -x "$HOME/.config/inkscape/extensions/inkstitch/bin/inkstitch" ]; then
      mkdir -p "$HOME/.config/inkscape/extensions"
      curl -sSL https://github.com/inkstitch/inkstitch/releases/download/v3.3.0/inkstitch-3.3.0-linux-x86_64.tar.xz | tar -xJ -C "$HOME/.config/inkscape/extensions"
    fi
    (cd cli-anything-inkstitch && pip install -q -e '.[dev]') && pip install -q 'vtracer==0.6.15'
    [ -d cli-anything-inkstitch/inkstitch ] || GIT_LFS_SKIP_SMUDGE=1 git clone -q --depth 1 --branch v3.3.0 https://github.com/inkstitch/inkstitch cli-anything-inkstitch/inkstitch
    ```
- Follow-up tasks added to ROADMAP: P1-8 (vtracer 1.0 breaks line-art tracing), P1-9 (shipped Ink/Stitch fonts not found on Linux/Windows).
- Needs Ruky to test on a machine?: no — setup only, no stitch output changed. (Worth knowing: if your own machine is Linux or Windows, `font fonts` / shipped-font lettering likely doesn't work there either — P1-9.)
