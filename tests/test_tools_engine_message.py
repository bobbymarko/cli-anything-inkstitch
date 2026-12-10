"""P1-17: `tools *` passes on the engine's own reason when it does nothing.

Ink/Stitch extensions that find nothing to work on call inkex.errormsg and
exit 0 with no output (e.g. lib/extensions/auto_satin.py: "Please select at
least one satin column."). The CLI used to drop that stderr and say only
"no changes — selection may not match tool requirements".
"""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.commands import tools as tools_mod

FILL_SVG = """<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"
 width="40mm" height="40mm" viewBox="0 0 151.18 151.18">
 <path id="sq" d="M10,10 H100 V100 H10 Z" fill="#c00" inkstitch:fill_method="tatami_fill"/>
</svg>"""

SATIN_SVG = """<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"
 width="40mm" height="40mm" viewBox="0 0 151.18 151.18">
 <path id="sat" d="M20,20 L120,20 M20,32 L120,32" fill="none" stroke="#000"
       inkstitch:satin_column="True"/>
</svg>"""

SAYS = "Please select at least one satin column."


def _project(tmp_path, svg_text):
    svg, proj = tmp_path / "d.svg", tmp_path / "d.json"
    svg.write_text(svg_text)
    r = CliRunner().invoke(root, ["document", "open", "--project", str(proj), "--svg", str(svg)])
    assert r.exit_code == 0, r.output
    return str(proj)


def _auto_satin(proj, ids):
    r = CliRunner().invoke(root, ["--json", "tools", "auto-satin", "--project", proj, "--ids", ids],
                           catch_exceptions=False)
    assert r.exit_code == 0, r.output
    return json.loads(r.stdout)


class TestFaked:
    def _run(self, tmp_path, monkeypatch, stdout, stderr):
        proj = _project(tmp_path, FILL_SVG)
        monkeypatch.setattr(tools_mod, "require", lambda *a, **k: "/fake/inkstitch")
        monkeypatch.setattr(tools_mod, "run_extension_full", lambda *a, **k: (stdout, stderr))
        return _auto_satin(proj, "sq")

    def test_the_engines_reason_is_passed_on(self, tmp_path, monkeypatch):
        p = self._run(tmp_path, monkeypatch, b"", SAYS + "\n")
        assert p["changed"] is False
        assert p["engine_message"] == SAYS
        assert SAYS in p["note"]

    def test_no_reason_keeps_the_old_note(self, tmp_path, monkeypatch):
        p = self._run(tmp_path, monkeypatch, b"", "")
        assert p["note"] == "no changes — selection may not match tool requirements"
        assert "engine_message" not in p

    def test_a_message_alongside_output_is_kept_too(self, tmp_path, monkeypatch):
        proj = _project(tmp_path, FILL_SVG)
        doc = (tmp_path / "d.svg").read_bytes()
        assert b'id="sq"' in doc
        edited = doc.replace(b'id="sq"', b'id="sq" opacity="0.5"')
        monkeypatch.setattr(tools_mod, "require", lambda *a, **k: "/fake/inkstitch")
        monkeypatch.setattr(tools_mod, "run_extension_full", lambda *a, **k: (edited, SAYS))
        p = _auto_satin(proj, "sq")
        assert p["changed"] is True and p["engine_message"] == SAYS

    def test_the_document_echoed_back_is_no_change(self, tmp_path, monkeypatch):
        # P1-30: output alone is not a change; the art is compared
        proj = _project(tmp_path, FILL_SVG)
        doc = (tmp_path / "d.svg").read_bytes()
        monkeypatch.setattr(tools_mod, "require", lambda *a, **k: "/fake/inkstitch")
        monkeypatch.setattr(tools_mod, "run_extension_full", lambda *a, **k: (doc, SAYS))
        p = _auto_satin(proj, "sq")
        assert p["changed"] is False and p["engine_message"] == SAYS
        assert SAYS in p["note"]


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestRealEngine:
    """Differential: auto_satin on a fill reports the engine's reason; on a
    satin it does not."""

    def test_fill_selection_gets_the_engines_reason(self, tmp_path):
        p = _auto_satin(_project(tmp_path, FILL_SVG), "sq")
        assert p.get("engine_message") == SAYS, p

    def test_satin_selection_has_no_such_message(self, tmp_path):
        p = _auto_satin(_project(tmp_path, SATIN_SVG), "sat")
        assert SAYS not in p.get("engine_message", ""), p
