"""P1-13 (AUDIT M5): relative paths resolve against the working directory
instead of being refused; what the project stores stays absolute."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.errors import UserError
from cli_anything_inkstitch.project import require_absolute

FIXTURE = Path(__file__).parent / "fixtures" / "multi_element.svg"


class TestRequireAbsolute:
    def test_relative_resolves_against_cwd(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        assert require_absolute("a/b.json") == str(tmp_path / "a" / "b.json")

    def test_dotdot_collapses(self, tmp_path, monkeypatch):
        (tmp_path / "sub").mkdir()
        monkeypatch.chdir(tmp_path / "sub")
        assert require_absolute("../p.json") == str(tmp_path / "p.json")

    def test_home_expands(self):
        assert require_absolute("~/x.json") == os.path.join(os.path.expanduser("~"), "x.json")

    def test_absolute_unchanged(self, tmp_path):
        assert require_absolute(str(tmp_path / "p.json")) == str(tmp_path / "p.json")

    @pytest.mark.parametrize("bad", ["", "   ", None])
    def test_empty_is_refused(self, bad):
        with pytest.raises(UserError, match="empty path"):
            require_absolute(bad, "out")


def _cli(*args):
    r = CliRunner().invoke(root, ["--json", *args], catch_exceptions=False)
    return r, (json.loads(r.stdout) if r.stdout.strip() else None)


def test_relative_open_stores_absolute_paths(tmp_path, monkeypatch):
    shutil.copy(FIXTURE, tmp_path / "design.svg")
    monkeypatch.chdir(tmp_path)
    r, _ = _cli("document", "open", "--project", "p.json", "--svg", "design.svg")
    assert r.exit_code == 0, r.output
    stored = json.loads((tmp_path / "p.json").read_text())
    assert stored["svg_path"] == str(tmp_path / "design.svg")


def test_project_works_from_another_directory(tmp_path, monkeypatch):
    shutil.copy(FIXTURE, tmp_path / "design.svg")
    monkeypatch.chdir(tmp_path)
    _cli("document", "open", "--project", "p.json", "--svg", "design.svg")
    (tmp_path / "elsewhere").mkdir()
    monkeypatch.chdir(tmp_path / "elsewhere")
    r, payload = _cli("element", "list", "--project", "../p.json")
    assert r.exit_code == 0, r.output
    assert payload["elements"]
    monkeypatch.chdir("/")
    r, payload = _cli("element", "list", "--project", str(tmp_path / "p.json"))
    assert r.exit_code == 0 and payload["elements"]


def test_relative_out_resolves_against_cwd(tmp_path, monkeypatch):
    shutil.copy(FIXTURE, tmp_path / "design.svg")
    monkeypatch.chdir(tmp_path)
    _cli("document", "open", "--project", "p.json", "--svg", "design.svg")
    from unittest.mock import patch
    with patch("cli_anything_inkstitch.commands.export.require", return_value="/fake"), \
         patch("cli_anything_inkstitch.commands.export.run_extension_full",
               return_value=(b"x" * 10, "")):
        r, payload = _cli("export", "file", "--project", "p.json", "--format", "png",
                          "--out", "out/x.png", "--no-engine-check")
    assert r.exit_code == 0, r.output
    assert payload["out"] == str(tmp_path / "out" / "x.png")
    assert (tmp_path / "out" / "x.png").exists()
