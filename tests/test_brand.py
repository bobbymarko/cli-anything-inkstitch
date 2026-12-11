"""P6-3 brand profiles: threads, fonts and defaults in one file.

The threads reach the engine as an Ink/Stitch thread palette written to
Inkscape's palettes folder (embroidery/brand.py cites the readers); the
engine test proves the engine's export names its threads from it.
"""

from __future__ import annotations

import io
import json
import zipfile

import pytest
from click.testing import CliRunner

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import brand as br
from cli_anything_inkstitch.embroidery import palettes

pytest.importorskip("numpy")


@pytest.fixture(autouse=True)
def dirs(tmp_path, monkeypatch):
    """Profiles and palettes in tmp: never the user's real config."""
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setenv("INKSCAPE_PROFILE_DIR", str(tmp_path / "inkscape"))
    return tmp_path


def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


SUMMIT = ["--name", "Summit Outfitters", "--thread", "Summit Navy=#1b2a4a@1743",
          "--thread", "Summit Orange=#e8702a", "--max-width-mm", "100",
          "--max-height-mm", "20", "--context", "cap_style=structured"]


class TestProfile:
    def test_thread_specs(self):
        assert br.parse_thread("Navy=#1B2A4A@1743", 1) == {
            "name": "Navy", "hex": "#1b2a4a", "number": "1743"}
        assert br.parse_thread("Sun = Orange=e8702a", 2)["number"] == "B2"
        for bad in ("Navy", "Navy=#12345", "Navy=#1b2a4a@17 43"):
            with pytest.raises(ValueError):
                br.parse_thread(bad, 1)

    def test_validate(self):
        t = [{"name": "A", "hex": "#000000", "number": "1"},
             {"name": "B", "hex": "#000000", "number": "2"}]
        with pytest.raises(ValueError, match="same color"):
            br.validate({"name": "X", "threads": t})
        with pytest.raises(ValueError, match="unknown context"):
            br.validate({"name": "X", "context": {"colour": "red"}})
        with pytest.raises(ValueError, match="positive"):
            br.validate({"name": "X", "box": {"max_width_mm": -1}})
        with pytest.raises(ValueError):
            br.slug("!!!")

    def test_palette_file_reads_back_the_engines_way(self, dirs):
        prof = br.validate({"name": "Summit Outfitters", "threads": [
            br.make_thread("Summit Navy", "#1b2a4a", "1743"),
            br.make_thread("Sun Orange", "#e8702a", "B2")]})
        path = br.install_palette(prof)
        assert path.parent == dirs / "inkscape" / "palettes"
        assert path.name.startswith("InkStitch")       # catalog.py globs InkStitch*.gpl
        got = palettes.parse_gpl(path)
        assert got == {"name": "Summit Outfitters", "threads": prof["threads"]}
        assert palettes.read_palette("Summit Outfitters")["threads"] == prof["threads"]

    def test_user_palettes_dir_follows_the_engine(self, monkeypatch, tmp_path):
        assert palettes.user_palettes_dir() == (tmp_path / "inkscape" / "palettes").resolve()
        monkeypatch.delenv("INKSCAPE_PROFILE_DIR")
        monkeypatch.delenv("PYTHONPATH", raising=False)
        # frozen binary: everything before "extensions" (guess_inkscape_config_path)
        assert palettes.user_palettes_dir("/h/.config/inkscape/extensions/inkstitch/bin/inkstitch") \
            .as_posix().endswith(".config/inkscape/palettes")


class TestCommands:
    def test_create_list_show(self):
        res = _cli("brand", "create", *SUMMIT)
        assert res.exit_code == 0, res.output
        b = json.loads(res.output)["brand"]
        assert [t["number"] for t in b["threads"]] == ["1743", "B2"]
        assert b["box"] == {"max_width_mm": 100.0, "max_height_mm": 20.0}
        assert b["context"] == {"cap_style": "structured"}
        assert _cli("brand", "create", *SUMMIT).exit_code != 0      # exists
        assert _cli("brand", "create", *SUMMIT, "--force").exit_code == 0
        assert [r["name"] for r in json.loads(_cli("brand", "list").output)["brands"]] == [
            "Summit Outfitters"]
        assert json.loads(_cli("brand", "show", "summit outfitters").output)["brand"] == b
        assert _cli("brand", "show", "Nope").exit_code != 0

    def test_bad_context_rejected(self):
        res = _cli("brand", "create", "--name", "X", "--thread", "A=#000000",
                   "--context", "cap_style=bucket")
        assert res.exit_code != 0 and "cap_style" in res.output

    @pytest.mark.skipif(not palettes.palettes_dir(), reason="no Ink/Stitch palettes")
    def test_catalog_thread(self):
        pal = palettes.read_palette("Madeira Polyneon")
        t = pal["threads"][5]
        res = _cli("brand", "create", "--name", "Cat",
                   "--catalog-thread", f"Madeira Polyneon:{t['number']}")
        assert res.exit_code == 0, res.output
        assert json.loads(res.output)["brand"]["threads"] == [t]

    def test_apply_recolors_sets_context_and_undoes(self, tmp_path):
        assert _cli("brand", "create", *SUMMIT).exit_code == 0
        svg = tmp_path / "d.svg"
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="20mm" height="20mm" '
                       'viewBox="0 0 75.59 75.59">'
                       '<path id="a" d="M5,5 L30,5 L30,30 Z" style="fill:#203050"/>'
                       '<path id="b" d="M40,5 L70,5 L70,30 Z" style="fill:#f08030"/></svg>',
                       encoding="utf-8")
        proj = tmp_path / "d.json"
        assert _cli("document", "open", "--project", str(proj), "--svg", str(svg)).exit_code == 0
        before = svg.read_text(encoding="utf-8")
        res = _cli("brand", "apply", "--project", str(proj), "--brand", "Summit Outfitters")
        assert res.exit_code == 0, res.output
        out = json.loads(res.output)
        assert {c["from"]: c["to"] for c in out["colors"]} == {
            "#203050": "#1b2a4a", "#f08030": "#e8702a"}
        assert out["context"]["cap_style"] == "structured"
        text = svg.read_text(encoding="utf-8")
        assert "fill:#1b2a4a" in text and "Summit Outfitters" in text
        ctx = json.loads(_cli("document", "get-context", "--project", str(proj)).output)
        assert ctx["context"]["cap_style"] == "structured"
        assert _cli("session", "undo", "--project", str(proj), "--steps", "2").exit_code == 0
        assert svg.read_text(encoding="utf-8").count("#203050") == before.count("#203050")
        assert "Summit Outfitters" not in svg.read_text(encoding="utf-8")
        ctx = json.loads(_cli("document", "get-context", "--project", str(proj)).output)
        assert "cap_style" not in ctx["context"]


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestAgainstEngine:
    def test_export_names_the_brand_threads(self, tmp_path):
        """Differential: the same design's threadlist names Madeira threads
        under Madeira's palette and the brand's threads after `brand apply`,
        so the engine read the palette file from where we wrote it."""
        assert _cli("brand", "create", *SUMMIT).exit_code == 0
        svg = tmp_path / "d.svg"
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="20mm" height="20mm" '
                       'viewBox="0 0 75.59 75.59">'
                       '<path id="a" d="M5,5 L30,5 L30,30 L5,30 Z" style="fill:#203050"/>'
                       '<path id="b" d="M40,5 L70,5 L70,30 L40,30 Z" style="fill:#f08030"/>'
                       '</svg>', encoding="utf-8")
        proj = tmp_path / "d.json"
        assert _cli("document", "open", "--project", str(proj), "--svg", str(svg)).exit_code == 0

        def threadlist():
            out = tmp_path / "o.zip"
            res = _cli("export", "zip", "--project", str(proj), "--formats", "dst",
                       "--threadlist", "--out", str(out), "--no-engine-check")
            assert res.exit_code == 0, res.output
            z = zipfile.ZipFile(io.BytesIO(out.read_bytes()))
            name = next(n for n in z.namelist() if n.endswith("_threadlist.txt"))
            return z.read(name).decode("utf-8", "replace")

        assert _cli("document", "apply-palette", "--project", str(proj),
                    "--palette", "Madeira Polyneon").exit_code == 0
        control = threadlist()
        assert "Summit" not in control                                  # control
        assert _cli("brand", "apply", "--project", str(proj),
                    "--brand", "Summit Outfitters").exit_code == 0
        got = threadlist()
        assert "Summit Navy" in got and "1743" in got and "Summit Orange" in got, got
