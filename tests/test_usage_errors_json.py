"""P1-11 (AUDIT M4): under --json, Click's own usage errors use the documented
JSON error shape and exit 1 (user error), not plain usage text and exit 2
(SPEC §1 reserves 2 for project/SVG errors). Without --json nothing changes."""

from __future__ import annotations

import json

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.cli import root


def _run(*args):
    return CliRunner().invoke(root, list(args))


@pytest.mark.parametrize("args, needle", [
    (["tools", "text-to-satin", "--font", "/nope.ttf", "--text", "x", "--height-mm", "5"],
     "does not exist"),                                    # click.Path(exists=True)
    (["export", "file", "--format", "dst"], "Missing option '--out'"),
    (["nosuchgroup"], "No such command"),
    (["export", "file", "--format", "dst", "--out", "/tmp/x.dst", "--nope"], "No such option"),
    (["export", "zip", "--formats", "dst", "--out", "/tmp/x.zip", "--x-repeats", "two"],
     "is not a valid integer"),
])
def test_json_usage_error_shape_and_exit_1(args, needle):
    r = _run("--json", *args)
    assert r.exit_code == 1, r.output
    err = json.loads(r.stdout)["error"]
    assert err["type"] == "UsageError"
    assert needle in err["message"]
    assert err["usage"].startswith("Usage: ")
    assert f"error: {err['message']}" in r.stderr


def test_human_mode_unchanged():
    r = _run("export", "file", "--format", "dst")
    assert r.exit_code == 2
    assert "Missing option '--out'" in r.stderr
    assert "Usage:" in r.stderr
    assert r.stdout == ""


def test_cli_errors_keep_their_own_exit_codes(tmp_path):
    # a UserError raised inside a command (not a Click usage error) is untouched
    r = _run("--json", "export", "file", "--project", str(tmp_path / "missing.json"),
             "--format", "dst", "--out", str(tmp_path / "x.dst"))
    assert r.exit_code == 2                     # ProjectError keeps exit 2
    assert json.loads(r.stdout)["error"]["type"] == "ProjectError"


def test_success_and_help_unaffected():
    r = _run("--json", "schema", "list-stitch-types")
    assert r.exit_code == 0 and "stitch_types" in json.loads(r.stdout)
    assert _run("--json", "export", "--help").exit_code == 0
    assert _run("--json", "--version").exit_code == 0


def test_json_after_the_command_name_is_not_root_json():
    # `--json` is a root option; after the command name it is a usage error of
    # that command, reported the human way (no root --json in effect)
    r = _run("export", "file", "--json")
    assert r.exit_code == 2
