"""P1-16: `export zip --png-realistic` asks the engine for its realistic render.

Before: the flag sent `--format-png=true`. That is pyembroidery's plain PNG
writer (flat lines on a transparent background), not Ink/Stitch's realistic
render. Exit 0, a PNG in the zip, nothing to say it was the wrong picture.
The engine reads `--format-png-realistic` and writes `<name>_realistic.png`
(lib/extensions/zip.py Zip.__init__ / generate_output_files).

Also: `--y-spacing-mm` defaulted to 0 where the engine defaults to 100 mm,
and `--x-spacing-mm` did not exist (the engine's --x-spacing, default 100).
"""

from __future__ import annotations

import io
import json
import shutil
import zipfile
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.engine_output import EngineOutputError, check_zip
from cli_anything_inkstitch.errors import BinaryError


def _zip(*names):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n in names:
            z.writestr(n, b"x")
    return buf.getvalue()


class TestCheckZip:
    def test_plain_png_is_not_the_realistic_render(self):
        # exactly what the old mapping produced: the check must refuse it
        with pytest.raises(EngineOutputError, match="png-realistic"):
            check_zip(_zip("embroidery.png"), ["png-realistic"])

    def test_realistic_render_passes(self):
        assert check_zip(_zip("embroidery_realistic.png"), ["png-realistic"]) == [
            "embroidery_realistic.png"]


def _open(runner, svg, proj):
    r = runner.invoke(root, ["document", "open", "--project", proj, "--svg", svg],
                      catch_exceptions=False)
    assert r.exit_code == 0, r.output


class TestArgumentMapping:
    def _zip_cmd(self, fixture_svg, project_path, tmp_path, *extra, archive=None, side_effect=None):
        runner = CliRunner()
        _open(runner, fixture_svg, project_path)
        kw = {"side_effect": side_effect} if side_effect else {
            "return_value": (archive or _zip("embroidery.dst", "embroidery_realistic.png"), "")}
        with patch("cli_anything_inkstitch.commands.export.require", return_value="/fake"), \
             patch("cli_anything_inkstitch.commands.export.run_extension_full", **kw) as run:
            r = runner.invoke(root, ["--json", "export", "zip", "--project", project_path,
                                     "--formats", "dst", "--out", str(tmp_path / "a.zip"),
                                     "--no-engine-check", *extra])
        return r, run

    def test_png_realistic_sends_the_engine_flag(self, fixture_svg, project_path, tmp_path):
        r, run = self._zip_cmd(fixture_svg, project_path, tmp_path, "--png-realistic")
        assert r.exit_code == 0, r.output
        args = run.call_args.kwargs["args"]
        assert args["format-png-realistic"] == "true"
        assert "format-png" not in args
        assert "embroidery_realistic.png" in json.loads(r.stdout)["files"]

    def test_spacing_defaults_are_the_engines(self, fixture_svg, project_path, tmp_path):
        r, run = self._zip_cmd(fixture_svg, project_path, tmp_path,
                               archive=_zip("embroidery.dst"))
        assert r.exit_code == 0, r.output
        args = run.call_args.kwargs["args"]
        assert float(args["x-spacing"]) == 100.0
        assert float(args["y-spacing"]) == 100.0

    def test_spacing_is_passed_through(self, fixture_svg, project_path, tmp_path):
        r, run = self._zip_cmd(fixture_svg, project_path, tmp_path, "--x-repeats", "3",
                               "--x-spacing-mm", "42.5", "--y-spacing-mm", "7",
                               archive=_zip("embroidery.dst"))
        assert r.exit_code == 0, r.output
        args = run.call_args.kwargs["args"]
        assert (args["x-repeats"], float(args["x-spacing"]), float(args["y-spacing"])) == (
            "3", 42.5, 7.0)

    def test_png_simple_and_dpi_send_the_engine_flags(self, fixture_svg, project_path, tmp_path):
        # P1-25: lib/extensions/zip.py Zip.__init__ option names
        r, run = self._zip_cmd(fixture_svg, project_path, tmp_path, "--png-simple",
                               "--png-simple-line-width-mm", "0.5", "--dpi-simple", "150",
                               "--dpi-realistic", "72",
                               archive=_zip("embroidery.dst", "embroidery_simple.png"))
        assert r.exit_code == 0, r.output
        args = run.call_args.kwargs["args"]
        assert args["format-png-simple"] == "true"
        assert float(args["png-simple-line-width"]) == 0.5
        assert (args["dpi-simple"], args["dpi-realistic"]) == ("150", "72")

    def test_png_defaults_are_the_engines(self, fixture_svg, project_path, tmp_path):
        r, run = self._zip_cmd(fixture_svg, project_path, tmp_path, "--png-simple",
                               archive=_zip("embroidery.dst", "embroidery_simple.png"))
        assert r.exit_code == 0, r.output
        args = run.call_args.kwargs["args"]
        assert float(args["png-simple-line-width"]) == 0.3
        assert (args["dpi-simple"], args["dpi-realistic"]) == ("300", "300")

    def test_y_repeats_is_passed_through(self, fixture_svg, project_path, tmp_path):
        r, run = self._zip_cmd(fixture_svg, project_path, tmp_path, "--y-repeats", "2",
                               archive=_zip("embroidery.dst"))
        assert r.exit_code == 0, r.output
        assert run.call_args.kwargs["args"]["y-repeats"] == "2"

    def test_a_missing_simple_render_is_caught(self, fixture_svg, project_path, tmp_path):
        r, _ = self._zip_cmd(fixture_svg, project_path, tmp_path, "--png-simple",
                             archive=_zip("embroidery.dst"))
        assert r.exit_code != 0
        assert "png-simple" in r.stdout

    def test_missing_inkscape_is_named_for_png_simple(self, fixture_svg, project_path, tmp_path):
        err = BinaryError("zip", 1, "Traceback ...\ninkex.command.CommandNotFound: "
                          "Can not find the command: 'inkscape'")
        r, _ = self._zip_cmd(fixture_svg, project_path, tmp_path, "--png-simple",
                             side_effect=err)
        assert r.exit_code != 0
        assert "Inkscape" in r.stdout and "--png-simple" in r.stdout

    def test_missing_inkscape_is_named(self, fixture_svg, project_path, tmp_path):
        err = BinaryError("zip", 1, "Traceback ...\n" + "x" * 800 +
                          "\ninkex.command.CommandNotFound: Can not find the command: 'inkscape'")
        r, _ = self._zip_cmd(fixture_svg, project_path, tmp_path, "--png-realistic",
                             side_effect=err)
        assert r.exit_code != 0
        assert "Inkscape" in r.stdout and "--png-realistic" in r.stdout

    def test_other_engine_failures_are_unchanged(self, fixture_svg, project_path, tmp_path):
        r, _ = self._zip_cmd(fixture_svg, project_path, tmp_path,
                             side_effect=BinaryError("zip", 1, "boom"))
        assert r.exit_code == 3
        assert json.loads(r.stdout)["error"]["type"] == "BinaryError"


# ---- the real engine ------------------------------------------------------------------

SQUARE = """<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"
 width="20mm" height="20mm" viewBox="0 0 75.590551 75.590551">
 <path id="sq" d="M10,10 H60 V60 H10 Z" fill="#c00" inkstitch:fill_method="tatami_fill"/>
</svg>"""


def _project(tmp_path):
    svg, proj = tmp_path / "d.svg", tmp_path / "d.json"
    svg.write_text(SQUARE)
    runner = CliRunner()
    _open(runner, str(svg), str(proj))
    return runner, str(proj)


def _export_zip(runner, proj, out, *extra):
    r = runner.invoke(root, ["--json", "export", "zip", "--project", proj, "--formats", "dst",
                             "--out", str(out), "--no-engine-check", *extra],
                      catch_exceptions=False)
    assert r.exit_code == 0, r.output
    return json.loads(r.stdout)


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestRealEngine:
    def test_x_spacing_moves_the_repeat(self, tmp_path):
        """Differential: same design, two repeats, spacing 30 vs 60 mm -- the
        machine file's width must grow by the 30 mm difference."""
        import pyembroidery
        runner, proj = _project(tmp_path)
        widths = {}
        for sp in (30, 60):
            out = tmp_path / f"r{sp}.zip"
            _export_zip(runner, proj, out, "--x-repeats", "2", "--x-spacing-mm", str(sp))
            data = zipfile.ZipFile(out).read(next(n for n in zipfile.ZipFile(out).namelist()
                                                  if n.endswith(".dst")))
            pat = pyembroidery.read_dst(io.BytesIO(data))
            xs = [s[0] for s in pat.stitches if s[2] == pyembroidery.STITCH]
            widths[sp] = (max(xs) - min(xs)) / 10.0      # 0.1 mm units -> mm
        assert widths[60] - widths[30] == pytest.approx(30, abs=0.5)

    @pytest.mark.skipif(shutil.which("inkscape") is None,
                        reason="the realistic render needs Inkscape on PATH")
    def test_archive_holds_the_realistic_render(self, tmp_path):
        runner, proj = _project(tmp_path)
        out = tmp_path / "a.zip"
        p = _export_zip(runner, proj, out, "--png-realistic")
        names = zipfile.ZipFile(out).namelist()
        assert any(n.endswith("_realistic.png") for n in names), names
        assert not any(n.endswith(".png") and not n.endswith("_realistic.png") for n in names)
        assert p["files"] == names


LINE = """<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"
 width="20mm" height="20mm" viewBox="0 0 75.590551 75.590551">
 <path id="ln" d="M10,10 L60,60" fill="none" stroke="#00c" stroke-width="1"/>
</svg>"""


def _dst_extent(zpath):
    import pyembroidery
    z = zipfile.ZipFile(zpath)
    pat = pyembroidery.read_dst(io.BytesIO(z.read(next(n for n in z.namelist() if n.endswith(".dst")))))
    xs = [s[0] for s in pat.stitches if s[2] == pyembroidery.STITCH]
    ys = [s[1] for s in pat.stitches if s[2] == pyembroidery.STITCH]
    return (max(xs) - min(xs)) / 10.0, (max(ys) - min(ys)) / 10.0


def _png_size(zpath, suffix):
    from PIL import Image
    z = zipfile.ZipFile(zpath)
    return Image.open(io.BytesIO(z.read(next(n for n in z.namelist() if n.endswith(suffix))))).size


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestRealEngineP1_25:
    def test_y_repeats_make_y_spacing_take_effect(self, tmp_path):
        """Differential: two rows at 30 vs 60 mm -- height grows by 30 mm;
        and one row ignores the spacing (the pre-P1-25 behaviour)."""
        runner, proj = _project(tmp_path)
        h = {}
        for rows, sp in ((2, 30), (2, 60), (1, 30), (1, 60)):
            out = tmp_path / f"y{rows}_{sp}.zip"
            _export_zip(runner, proj, out, "--y-repeats", str(rows), "--y-spacing-mm", str(sp))
            h[rows, sp] = _dst_extent(out)[1]
        assert h[2, 60] - h[2, 30] == pytest.approx(30, abs=0.5)
        assert h[1, 60] == pytest.approx(h[1, 30], abs=0.05)

    @pytest.mark.skipif(shutil.which("inkscape") is None,
                        reason="the PNG renders need Inkscape on PATH")
    def test_dpi_scales_the_simple_render(self, tmp_path):
        runner, proj = _project(tmp_path)
        sizes = {}
        for dpi in (100, 200):
            out = tmp_path / f"s{dpi}.zip"
            p = _export_zip(runner, proj, out, "--png-simple", "--dpi-simple", str(dpi))
            assert any(n.endswith("_simple.png") for n in p["files"]), p["files"]
            sizes[dpi] = _png_size(out, "_simple.png")
        assert sizes[200][0] == pytest.approx(2 * sizes[100][0], abs=2)
        assert sizes[200][1] == pytest.approx(2 * sizes[100][1], abs=2)

    @pytest.mark.skipif(shutil.which("inkscape") is None,
                        reason="the PNG renders need Inkscape on PATH")
    def test_dpi_scales_the_realistic_render(self, tmp_path):
        runner, proj = _project(tmp_path)
        sizes = {}
        for dpi in (100, 200):
            out = tmp_path / f"r{dpi}.zip"
            _export_zip(runner, proj, out, "--png-realistic", "--dpi-realistic", str(dpi))
            sizes[dpi] = _png_size(out, "_realistic.png")
        assert sizes[200][0] == pytest.approx(2 * sizes[100][0], abs=2)

    @pytest.mark.skipif(shutil.which("inkscape") is None,
                        reason="the PNG renders need Inkscape on PATH")
    def test_line_width_changes_the_simple_render(self, tmp_path):
        """Differential: thicker lines put more ink on the same canvas. A
        single running stitch, so the lines don't merge (a fill saturates)."""
        from PIL import Image
        svg, proj = tmp_path / "line.svg", str(tmp_path / "line.json")
        svg.write_text(LINE)
        runner = CliRunner()
        _open(runner, str(svg), proj)
        ink = {}
        for lw in (0.1, 0.8):
            out = tmp_path / f"lw{lw}.zip"
            _export_zip(runner, proj, out, "--png-simple", "--png-simple-line-width-mm", str(lw),
                        "--dpi-simple", "150")
            z = zipfile.ZipFile(out)
            img = Image.open(io.BytesIO(z.read(next(n for n in z.namelist()
                                                    if n.endswith("_simple.png"))))).convert("RGBA")
            img.save(tmp_path / f"lw{lw}.png")
            # opaque white canvas: count thread-coloured pixels
            ink[lw] = sum(1 for px in img.get_flattened_data() if min(px[:3]) < 200)
        assert ink[0.8] > 1.5 * ink[0.1], ink
