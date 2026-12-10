"""P1-18 (AUDIT L3): the gate's fill-method check says when it did not run.

check_ignored_fill_methods renders an element twice (its fill_method, then
plain auto fill) and compares the stitch plans. A render that failed used to
return None and the element was skipped with no finding, so the gate passed
a check it never ran. Now that case is a `fill_method_not_checked` warning
carrying the engine's reason.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from cli_anything_inkstitch.artifact.gate import run_gate
from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.project import ProjectFile
from cli_anything_inkstitch.svg.document import sha256_of

SVG = """<svg xmlns="http://www.w3.org/2000/svg"
 xmlns:inkstitch="http://inkstitch.org/namespace"
 width="40mm" height="40mm" viewBox="0 0 40 40">
 <metadata><inkstitch_svg_version>3</inkstitch_svg_version></metadata>
 <path id="e" d="M5,5 L35,5 L35,35 L5,35 Z" fill="#cc2244" inkstitch:fill_method="{m}"/>
</svg>"""


def _project(tmp_path, method="contour_fill"):
    svg = tmp_path / "d.svg"
    svg.write_text(SVG.format(m=method))
    proj_path = tmp_path / "d.inkstitch-cli.json"
    proj, _ = ProjectFile.load_or_create(str(proj_path))
    proj.svg_path = str(svg)
    proj.svg_sha256 = sha256_of(svg)
    proj.save()
    return str(proj_path)


def _not_checked(result):
    return [f for f in result["warnings"] if f["check"] == "fill_method_not_checked"]


class TestEngineFailureIsReported:
    def _gate(self, tmp_path, **run):
        with patch("cli_anything_inkstitch.binary.discover", return_value="/fake/inkstitch"), \
             patch("cli_anything_inkstitch.binary.run_extension_full", **run):
            return run_gate(_project(tmp_path))

    def test_engine_crash(self, tmp_path):
        r = self._gate(tmp_path, side_effect=RuntimeError("engine died"))
        (f,) = _not_checked(r)
        assert f["object"] == "e" and f["fill_method"] == "contour_fill"
        assert "engine died" in f["reason"]
        assert "ignored_fill_method" not in [x["check"] for x in r["errors"]]

    def test_empty_render_carries_the_engines_words(self, tmp_path):
        r = self._gate(tmp_path, return_value=(b"", "Some engine complaint\n"))
        (f,) = _not_checked(r)
        assert f["reason"] == "Some engine complaint"

    def test_empty_render_without_words(self, tmp_path):
        r = self._gate(tmp_path, return_value=(b"", ""))
        (f,) = _not_checked(r)
        assert "no stitch plan" in f["reason"]

    def test_a_warning_does_not_block(self, tmp_path):
        r = self._gate(tmp_path, side_effect=RuntimeError("x"))
        assert all(f["check"] != "fill_method_not_checked" for f in r["errors"])

    def test_a_missing_binary_file_is_not_checked_either(self, tmp_path):
        """Not mocked below discover(): the real run fails to start the binary."""
        with patch("cli_anything_inkstitch.binary.discover",
                   return_value=str(tmp_path / "no-such-inkstitch")):
            r = run_gate(_project(tmp_path))
        (f,) = _not_checked(r)
        assert "BinaryError" in f["reason"]


class TestNoEngine:
    """P1-31: no binary at all used to return no finding, so the gate passed
    a measurement it never made. Now one design-level warning."""

    def _gate(self, tmp_path, method="contour_fill"):
        with patch("cli_anything_inkstitch.binary.discover", return_value=None):
            return run_gate(_project(tmp_path, method))

    def test_one_design_level_warning(self, tmp_path):
        r = self._gate(tmp_path)
        (f,) = _not_checked(r)
        assert f["object"] == "design"
        assert f["ids"] == ["e"] and f["fill_methods"] == ["contour_fill"]
        assert "no Ink/Stitch binary" in f["reason"]
        assert r["ok"] is True          # a warning: the gate still passes

    def test_nothing_to_measure_says_nothing(self, tmp_path):
        # a plain auto fill needs no measurement, engine or not
        from cli_anything_inkstitch.schema.probe import default_fill_method
        r = self._gate(tmp_path, method=default_fill_method())
        assert _not_checked(r) == []


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestRealEngine:
    def test_a_working_render_gives_no_not_checked_warning(self, tmp_path):
        r = run_gate(_project(tmp_path))
        assert _not_checked(r) == []

    def test_explicit_engine_default_is_not_an_ignored_method(self, tmp_path):
        """P2-8 find: a bootstrap schema without the mined default flagged an
        explicit fill_method="tatami_fill" (3.3.0's default) as ignored."""
        from cli_anything_inkstitch.schema.probe import default_fill_method
        r = run_gate(_project(tmp_path, method=default_fill_method()))
        assert not [f for f in r["errors"] if f["check"] == "ignored_fill_method"]
        r = run_gate(_project(tmp_path, method="tatami_fill"))
        assert not [f for f in r["errors"] if f["check"] == "ignored_fill_method"]
