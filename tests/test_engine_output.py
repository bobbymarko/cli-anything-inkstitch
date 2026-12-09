"""P1-2: engine calls are judged by their output, not their exit code.

Ink/Stitch exits 0 after reporting many failures on stderr (inkstitch.py:
``errormsg`` then ``sys.exit(0)``; ``lib/extensions/base.py
no_elements_error``). Before P1-2 the CLI wrote what came back and reported
success: a 0-byte DST, the input SVG saved as ``.zip``, an empty zip, a
"preview" with no stitch plan, a 0-stitch ``preview stats``. These tests pin
each case: the checks themselves (no binary), the commands with the engine
faked to fail silently (no binary), and the real engine on an empty design
vs a real one (binary-backed differential, CLAUDE.md rule 3).
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path
from unittest.mock import patch

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.engine_output import (
    EngineOutputError,
    check_machine_file,
    check_plan_svg,
    check_zip,
    engine_message,
)

NO_OBJECTS = ("There are no objects in the entire document that Ink/Stitch knows how to work with.\n\n"
              "Tip: Run Extensions > Ink/Stitch > Troubleshoot > Troubleshoot Objects\n")
INPUT_SVG_ECHO = b'<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"/>'
PLAN_SVG = (b'<svg xmlns="http://www.w3.org/2000/svg"><g id="__inkstitch_stitch_plan__">'
            b'<g><path d="M0,0 L1,1"/></g></g></svg>')


def _dst_bytes(n_stitches=3) -> bytes:
    """A real DST written by pyembroidery: the known answer for the decoder."""
    import pyembroidery as pe
    pat = pe.EmbPattern()
    for i in range(n_stitches):
        pat.add_stitch_absolute(pe.STITCH, i * 10, 0)
    pat.add_command(pe.END)
    buf = io.BytesIO()
    pe.write_dst(pat, buf)
    return buf.getvalue()


def _zip_bytes(names) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n in names:
            z.writestr(n, b"x")
    return buf.getvalue()


class TestChecks:
    def test_engine_message_is_one_line(self):
        assert engine_message(NO_OBJECTS).startswith("There are no objects")
        assert "\n" not in engine_message(NO_OBJECTS)
        assert engine_message(b"") == ""

    def test_machine_file_counts_stitches_of_a_known_file(self):
        assert check_machine_file(_dst_bytes(3), "dst") == 3

    def test_empty_machine_file_fails_with_the_engines_reason(self):
        with pytest.raises(EngineOutputError) as e:
            check_machine_file(b"", "dst", NO_OBJECTS)
        assert e.value.exit_code == 3
        assert "wrote no dst data" in str(e.value)
        assert "There are no objects" in str(e.value)

    def test_machine_file_with_no_stitches_fails(self):
        with pytest.raises(EngineOutputError, match="no stitches"):
            check_machine_file(_dst_bytes(0), "dst")

    def test_write_only_format_only_needs_bytes(self):
        assert check_machine_file(b"\x89PNG...", "png") is None
        with pytest.raises(EngineOutputError):
            check_machine_file(b"", "png")

    def test_zip_must_hold_every_requested_format(self):
        names = check_zip(_zip_bytes(["embroidery.dst", "embroidery_threadlist.txt"]),
                          ["dst", "threadlist"])
        assert names == ["embroidery.dst", "embroidery_threadlist.txt"]
        with pytest.raises(EngineOutputError, match="no pes file"):
            check_zip(_zip_bytes(["embroidery.dst"]), ["dst", "pes"])

    def test_echoed_svg_is_not_a_zip(self):
        with pytest.raises(EngineOutputError, match="not a zip archive"):
            check_zip(INPUT_SVG_ECHO, ["dst"], NO_OBJECTS)

    def test_empty_zip_fails(self):
        with pytest.raises(EngineOutputError, match="empty"):
            check_zip(_zip_bytes([]), [], "No embroidery file formats selected.")

    def test_plan_svg_needs_the_plan_layer(self):
        assert check_plan_svg(PLAN_SVG) is not None
        with pytest.raises(EngineOutputError, match="no stitch plan"):
            check_plan_svg(INPUT_SVG_ECHO, NO_OBJECTS)
        with pytest.raises(EngineOutputError, match="not SVG"):
            check_plan_svg(b"garbage")


def _open(runner, fixture_svg, project_path):
    r = runner.invoke(root, ["document", "open", "--project", project_path, "--svg", fixture_svg],
                      catch_exceptions=False)
    assert r.exit_code == 0, r.output


def _invoke(runner, *args):
    return runner.invoke(root, ["--json", *args], catch_exceptions=False)


def _error(result):
    """The --json error object. Click's runner mixes stderr (the plain `error: …` line) into
    .output, so read stdout."""
    return json.loads(result.stdout)["error"]


class TestCommandsRefuseSilentFailures:
    """The engine faked to fail the way the real one does: exit 0, nothing useful on stdout."""

    def test_export_file_writes_nothing_and_says_why(self, fixture_svg, project_path, tmp_path):
        runner = CliRunner()
        _open(runner, fixture_svg, project_path)
        out = tmp_path / "x.dst"
        with patch("cli_anything_inkstitch.commands.export.require", return_value="/fake"), \
             patch("cli_anything_inkstitch.commands.export.run_extension_full",
                   return_value=(b"", NO_OBJECTS)):
            r = _invoke(runner, "export", "file", "--project", project_path,
                        "--format", "dst", "--out", str(out))
        assert r.exit_code == 3
        assert _error(r)["type"] == "EngineOutputError"
        assert "There are no objects" in _error(r)["message"]
        assert not out.exists()                 # no 0-byte machine file left behind

    def test_export_file_reports_decoded_stitches(self, fixture_svg, project_path, tmp_path):
        runner = CliRunner()
        _open(runner, fixture_svg, project_path)
        out = tmp_path / "x.dst"
        with patch("cli_anything_inkstitch.commands.export.require", return_value="/fake"), \
             patch("cli_anything_inkstitch.commands.export.run_extension_full",
                   return_value=(_dst_bytes(5), "")):
            r = _invoke(runner, "export", "file", "--project", project_path,
                        "--format", "dst", "--out", str(out))
        assert r.exit_code == 0, r.output
        assert json.loads(r.output)["stitches"] == 5
        assert out.read_bytes() == _dst_bytes(5)

    def test_export_zip_refuses_an_echoed_svg(self, fixture_svg, project_path, tmp_path):
        runner = CliRunner()
        _open(runner, fixture_svg, project_path)
        out = tmp_path / "x.zip"
        with patch("cli_anything_inkstitch.commands.export.require", return_value="/fake"), \
             patch("cli_anything_inkstitch.commands.export.run_extension_full",
                   return_value=(INPUT_SVG_ECHO, NO_OBJECTS)):
            r = _invoke(runner, "export", "zip", "--project", project_path,
                        "--formats", "dst", "--out", str(out))
        assert r.exit_code == 3 and "not a zip archive" in _error(r)["message"]
        assert not out.exists()

    @pytest.mark.parametrize("cmd", [["preview", "generate"], ["preview", "stats"]])
    def test_preview_refuses_output_without_a_plan(self, fixture_svg, project_path, tmp_path, cmd):
        runner = CliRunner()
        _open(runner, fixture_svg, project_path)
        out = tmp_path / "plan.svg"
        extra = ["--out", str(out)] if cmd[1] == "generate" else []
        with patch("cli_anything_inkstitch.commands.preview.require", return_value="/fake"), \
             patch("cli_anything_inkstitch.commands.preview.run_extension_full",
                   return_value=(INPUT_SVG_ECHO, NO_OBJECTS)):
            r = _invoke(runner, *cmd, "--project", project_path, *extra)
        assert r.exit_code == 3 and "no stitch plan" in _error(r)["message"]
        assert not out.exists()

    @pytest.mark.parametrize("cmd", ["run", "fix"])
    def test_validate_does_not_call_an_empty_answer_clean(self, fixture_svg, project_path, cmd):
        runner = CliRunner()
        _open(runner, fixture_svg, project_path)
        with patch("cli_anything_inkstitch.commands.validate.discover", return_value="/fake"), \
             patch("cli_anything_inkstitch.commands.validate.run_extension", return_value=b""):
            r = _invoke(runner, "validate", cmd, "--project", project_path)
        assert r.exit_code == 3 and "nothing was checked" in _error(r)["message"]


EMPTY_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" viewBox="0 0 100 100">'
             '<text x="10" y="10">hi</text></svg>')
SQUARE_SVG = ('<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200" viewBox="0 0 200 200">'
              '<path id="sq" d="M20,20 H160 V160 H20 Z" style="fill:#c00;stroke:none"/></svg>')


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestRealEngine:
    """Differential: the same commands on a design with nothing stitchable and on a 140 px
    (37 mm) square. The square's 2281 stitches are the P0-1 smoke-test answer."""

    def _project(self, tmp_path, svg_text):
        svg, proj = tmp_path / "d.svg", tmp_path / "d.json"
        svg.write_text(svg_text)
        runner = CliRunner()
        _open(runner, str(svg), str(proj))
        return runner, str(proj)

    def test_empty_design(self, tmp_path):
        runner, proj = self._project(tmp_path, EMPTY_SVG)
        for args in (["export", "file", "--format", "dst", "--out", str(tmp_path / "e.dst")],
                     ["export", "zip", "--formats", "dst", "--out", str(tmp_path / "e.zip")],
                     ["preview", "generate", "--out", str(tmp_path / "e.svg")],
                     ["preview", "stats"]):
            r = _invoke(runner, *args[:2], "--project", proj, *args[2:])
            assert r.exit_code == 3, (args, r.output)
            err = _error(r)
            assert err["type"] == "EngineOutputError"
            assert "There are no objects" in err["message"], err
        assert not list(Path(tmp_path).glob("e.*"))

    def test_real_design(self, tmp_path):
        runner, proj = self._project(tmp_path, SQUARE_SVG)
        r = _invoke(runner, "export", "file", "--project", proj, "--format", "dst",
                    "--out", str(tmp_path / "s.dst"))
        assert r.exit_code == 0, r.output
        assert json.loads(r.output)["stitches"] == 2281
        r = _invoke(runner, "export", "zip", "--project", proj, "--formats", "dst,pes",
                    "--out", str(tmp_path / "s.zip"))
        assert r.exit_code == 0, r.output
        assert sorted(json.loads(r.output)["files"]) == ["embroidery.dst", "embroidery.pes"]
        r = _invoke(runner, "preview", "stats", "--project", proj)
        assert r.exit_code == 0 and json.loads(r.output)["stitch_count"] == 2281

    def test_zip_with_no_formats(self, tmp_path):
        runner, proj = self._project(tmp_path, SQUARE_SVG)
        r = _invoke(runner, "export", "zip", "--project", proj, "--formats", " ",
                    "--out", str(tmp_path / "n.zip"))
        assert r.exit_code == 3
        assert "No embroidery file formats selected" in _error(r)["message"]
