"""P1-6c (AUDIT H4): export reports the engine's own warnings, without blocking.

Before: a one-rail "satin" and a zero-area fill exported with exit 0 and a
plausible stitch count; only `validate run` (troubleshoot) said "Too narrow
satin" / "Border crosses itself". Now export runs the same troubleshoot pass
over the same selection (engine_output.engine_check) and puts the result in
the payload as `engine_check`. The file is written either way.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.engine_output import engine_check

# a troubleshoot result with one warning, shaped like
# lib/extensions/troubleshoot.py insert_pointer / add_descriptions
LAYER_SVG = b"""<svg xmlns="http://www.w3.org/2000/svg"
 xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape">
 <g id="__validation_layer__">
  <g id="__validation_warnings__">
   <g inkscape:label="Too narrow satin">
    <path id="inkstitch__invalid_pointer__1" d="m 37.795,18.898 4,-20 h 4 z"/>
    <text><tspan>Too narrow satin (rail)</tspan></text>
   </g>
  </g>
 </g>
</svg>"""
CLEAN_SVG = b'<svg xmlns="http://www.w3.org/2000/svg"/>'


class TestEngineCheckNeverRaises:
    def _with(self, **kw):
        with patch("cli_anything_inkstitch.binary.run_extension_full", **kw):
            return engine_check("/fake", "/fake.svg", ["a"])

    def test_parses_warnings(self):
        c = self._with(return_value=(LAYER_SVG, ""))
        assert c["checked"] is True
        assert (c["errors"], c["warnings"]) == (0, 1)
        (i,) = c["issues"]
        assert i["name"] == "Too narrow satin" and i["label"] == "rail"
        assert (i["x_mm"], i["y_mm"]) == (10.0, 5.0)

    def test_clean_document(self):
        c = self._with(return_value=(CLEAN_SVG, "All selected shapes are valid!"))
        assert c == {"checked": True, "errors": 0, "warnings": 0, "type_warnings": 0,
                     "issues": []}

    def test_empty_answer_is_not_clean(self):
        c = self._with(return_value=(b"", "boom"))
        assert c["checked"] is False and "boom" in c["reason"]

    def test_engine_crash_is_reported_not_raised(self):
        c = self._with(side_effect=RuntimeError("no binary"))
        assert c["checked"] is False and "no binary" in c["reason"]

    def test_unreadable_answer(self):
        c = self._with(return_value=(b"not xml", ""))
        assert c["checked"] is False

    def test_selection_is_passed_through(self):
        with patch("cli_anything_inkstitch.binary.run_extension_full",
                   return_value=(CLEAN_SVG, "")) as run:
            engine_check("/fake", "/fake.svg", ["x", "y"])
        assert run.call_args.args[1] == "troubleshoot"
        assert run.call_args.kwargs["ids"] == ["x", "y"]


# ---- CLI, engine faked ------------------------------------------------------------

def _dst_bytes(n):
    import io

    import pyembroidery
    p = pyembroidery.EmbPattern()
    for i in range(n):
        p.add_stitch_absolute(pyembroidery.STITCH, i * 10, 0)
    p.end()
    buf = io.BytesIO()
    pyembroidery.write_dst(p, buf)
    return buf.getvalue()


def _open(runner, svg, proj):
    r = runner.invoke(root, ["document", "open", "--project", proj, "--svg", svg],
                      catch_exceptions=False)
    assert r.exit_code == 0, r.output


class TestExportPayload:
    def _export(self, fixture_svg, project_path, tmp_path, *extra, json_mode=True,
                check=(LAYER_SVG, "")):
        runner = CliRunner()
        _open(runner, fixture_svg, project_path)
        out = tmp_path / "x.dst"
        with patch("cli_anything_inkstitch.commands.export.require", return_value="/fake"), \
             patch("cli_anything_inkstitch.commands.export.run_extension_full",
                   return_value=(_dst_bytes(5), "")), \
             patch("cli_anything_inkstitch.binary.run_extension_full",
                   return_value=check) as tshoot:
            args = (["--json"] if json_mode else []) + [
                "export", "file", "--project", project_path, "--format", "dst",
                "--out", str(out), *extra]
            r = runner.invoke(root, args, catch_exceptions=False)
        return r, out, tshoot

    def test_warnings_ride_along_and_file_is_written(self, fixture_svg, project_path, tmp_path):
        r, out, _ = self._export(fixture_svg, project_path, tmp_path)
        assert r.exit_code == 0, r.output
        payload = json.loads(r.stdout)
        assert payload["stitches"] == 5
        assert payload["engine_check"]["warnings"] == 1
        assert out.exists()

    def test_json_mode_keeps_stderr_quiet(self, fixture_svg, project_path, tmp_path):
        r, _, _ = self._export(fixture_svg, project_path, tmp_path)
        assert "warning:" not in r.stderr

    def test_human_mode_says_so_on_stderr(self, fixture_svg, project_path, tmp_path):
        r, _, _ = self._export(fixture_svg, project_path, tmp_path, json_mode=False)
        assert r.exit_code == 0
        assert "Too narrow satin" in r.stderr and "file written" in r.stderr

    def test_failed_check_does_not_fail_export(self, fixture_svg, project_path, tmp_path):
        r, out, _ = self._export(fixture_svg, project_path, tmp_path, check=(b"", ""))
        assert r.exit_code == 0, r.output
        assert json.loads(r.stdout)["engine_check"]["checked"] is False
        assert out.exists()

    def test_opt_out_skips_the_engine_run(self, fixture_svg, project_path, tmp_path):
        r, _, tshoot = self._export(fixture_svg, project_path, tmp_path, "--no-engine-check")
        assert r.exit_code == 0, r.output
        assert "engine_check" not in json.loads(r.stdout)
        assert not tshoot.called


# ---- the real engine: the AUDIT H4 probe ---------------------------------------------

H4_SVG = """<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"
 width="60mm" height="40mm" viewBox="0 0 60 40">
 <path id="good" d="M5,5 L25,5 L25,25 L5,25 Z" fill="#ff0000" inkstitch:fill_method="tatami_fill"/>
 <path id="onerail" d="M30,10 C40,8 50,8 55,10" fill="none" stroke="#000" stroke-width="0.5"
       inkstitch:satin_column="True"/>
 <path id="flat" d="M30,30 L50,30 L40,30 Z" fill="#00f" inkstitch:fill_method="tatami_fill"/>
</svg>"""


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestRealEngine:
    """Differential: the broken elements are reported, the good one alone is clean."""

    def _project(self, tmp_path):
        svg, proj = tmp_path / "d.svg", tmp_path / "d.json"
        svg.write_text(H4_SVG)
        runner = CliRunner()
        _open(runner, str(svg), str(proj))
        return runner, str(proj)

    def _export(self, runner, proj, out, *extra):
        r = runner.invoke(root, ["--json", "export", "file", "--project", proj,
                                 "--format", "dst", "--out", str(out), *extra],
                          catch_exceptions=False)
        assert r.exit_code == 0, r.output
        return json.loads(r.stdout)

    def test_broken_elements_are_reported(self, tmp_path):
        runner, proj = self._project(tmp_path)
        p = self._export(runner, proj, tmp_path / "all.dst")
        names = {i["name"] for i in p["engine_check"]["issues"]}
        assert {"Too narrow satin", "Border crosses itself"} <= names
        assert Path(p["out"]).exists() and p["stitches"] > 0

    def test_check_follows_the_export_selection(self, tmp_path):
        runner, proj = self._project(tmp_path)
        p = self._export(runner, proj, tmp_path / "good.dst", "--id", "good")
        assert p["engine_check"]["checked"] is True
        assert p["engine_check"]["issues"] == []

    def test_zip_reports_too(self, tmp_path):
        runner, proj = self._project(tmp_path)
        r = runner.invoke(root, ["--json", "export", "zip", "--project", proj,
                                 "--formats", "dst", "--out", str(tmp_path / "a.zip")],
                          catch_exceptions=False)
        assert r.exit_code == 0, r.output
        assert json.loads(r.stdout)["engine_check"]["warnings"] >= 2
