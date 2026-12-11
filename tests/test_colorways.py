"""P6-5 colorways: one design in several thread schemes, each exported.

A colorway is a thread per *slot*; slots are the design's distinct stitched
colors in the order the engine first sews them (embroidery/colorways.py
cites the readers). The engine test proves that order against the engine's
own thread order, and that two colorways change the threads and nothing else.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.binary import discover
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import brand as br
from cli_anything_inkstitch.embroidery import colorways as cws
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


BRAND = "Summit Outfitters"
SUMMIT = ["--name", BRAND, "--thread", "Summit Navy=#1b2a4a@1743",
          "--thread", "Summit Orange=#e8702a@1765"]
NS = ('xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
      'xmlns:inkstitch="http://inkstitch.org/namespace"')

# Sewing order, by the engine's rules: clone u first (its source's colour,
# #f08030), then a (stroke_first: stroke #00aa00 before fill #203050), b
# (#f08030 again), hidden h (skipped), the stroke c (#203050 again), d.
DESIGN = (f'<svg {NS} width="40mm" height="30mm" viewBox="0 0 151.18 113.39">'
          '<use id="u" xlink:href="#b" x="0" y="70"/>'
          '<path id="a" d="M5,5 L30,5 L30,30 L5,30 Z" inkstitch:stroke_first="True" '
          'style="fill:#203050;stroke:#00aa00;stroke-width:1"/>'
          '<path id="b" d="M40,5 L70,5 L70,30 L40,30 Z" style="fill:#f08030"/>'
          '<path id="h" d="M5,50 L30,50 L30,60 Z" style="fill:#ff00ff;display:none"/>'
          '<path id="c" d="M5,40 L140,40" style="fill:none;stroke:#203050;stroke-width:1"/>'
          '<path id="d" d="M75,5 L105,5 L105,30 L75,30 Z" style="fill:#ffffff"/>'
          '</svg>')
SLOT_COLORS = ["#f08030", "#00aa00", "#203050", "#ffffff"]


def _tree(text=DESIGN):
    return etree.ElementTree(etree.fromstring(text.encode()))


def _project(tmp_path, text=DESIGN):
    svg = tmp_path / "logo.svg"
    svg.write_text(text, encoding="utf-8")
    proj = tmp_path / "logo.json"
    assert _cli("document", "open", "--project", str(proj), "--svg", str(svg)).exit_code == 0
    return svg, proj


class TestSlots:
    def test_sewing_order(self):
        slots = cws.design_slots(_tree())
        assert [s["color"] for s in slots] == SLOT_COLORS
        assert slots[0]["ids"] == ["b"]                   # via the clone, at the clone's place
        assert slots[2]["ids"] == ["a", "c"]

    def test_fill_before_stroke_without_stroke_first(self):
        t = _tree(DESIGN.replace(' inkstitch:stroke_first="True"', ""))
        assert [s["color"] for s in cws.design_slots(t)][1:3] == ["#203050", "#00aa00"]

    def test_gradient_is_not_a_slot(self):
        t = _tree(DESIGN.replace("fill:#ffffff", "fill:url(#g)"))
        assert "#ffffff" not in [s["color"] for s in cws.design_slots(t)]

    def test_many_elements_all_found(self):
        """Regression: keying elements by id() lost slots, because lxml hands
        out a fresh proxy for an element nobody holds."""
        paths = "".join(f'<path id="p{i}" d="M{i},0 L{i + 5},0 L{i},5 Z" '
                        f'style="fill:#{i:02x}{i:02x}{i:02x}"/>' for i in range(40))
        t = _tree(f'<svg {NS} viewBox="0 0 100 100">{paths}</svg>')
        assert len(cws.design_slots(t)) == 40

    def test_recolor_every_target(self):
        t = _tree()
        slots = cws.design_slots(t)
        cw = {"name": "X", "threads": [br.make_thread(f"T{i}", f"#0{i}0{i}0{i}", str(i))
                                       for i in range(1, 5)]}
        rows = cws.recolor(t, slots, cw)
        assert [r["to"] for r in rows] == ["#010101", "#020202", "#030303", "#040404"]
        after = [s["color"] for s in cws.design_slots(t)]
        assert after == ["#010101", "#020202", "#030303", "#040404"]
        assert "#ff00ff" in etree.tostring(t).decode()      # hidden element left alone

    def test_fit(self):
        slots = cws.design_slots(_tree())
        few = {"name": "F", "threads": [br.make_thread("A", "#000000", "1")]}
        with pytest.raises(ValueError, match="sews 4 color"):
            cws.check_fit(slots, few)
        many = {"name": "M", "threads": [br.make_thread(f"T{i}", f"#0{i}0000", str(i))
                                         for i in range(6)]}
        assert "only the" in cws.check_fit(slots, many)[0]

    def test_merged_slots(self):
        rows = [{"slot": 1, "to": "#ffffff"}, {"slot": 2, "to": "#000000"},
                {"slot": 3, "to": "#ffffff"}]
        assert cws.merged_slots(rows) == [[1, 3]]


class TestProfile:
    def test_thread_refs(self):
        prof = br.validate({"name": BRAND, "threads": [
            br.make_thread("Summit Navy", "#1b2a4a", "1743")]})
        assert br.resolve_thread_ref(prof, "summit navy", 1)["number"] == "1743"
        assert br.resolve_thread_ref(prof, "1743", 1)["name"] == "Summit Navy"
        assert br.resolve_thread_ref(prof, "White=#ffffff@1801", 2)["hex"] == "#ffffff"
        assert br.resolve_thread_ref(prof, "Madeira Polyneon:1800", 3)["number"] == "1800"
        with pytest.raises(ValueError, match="not a Summit"):
            br.resolve_thread_ref(prof, "Teal", 1)

    def test_validation(self):
        a, b = br.make_thread("A", "#111111", "1"), br.make_thread("B", "#111111", "2")
        with pytest.raises(ValueError, match="same color"):
            br.validate({"name": BRAND, "colorways": [{"name": "X", "threads": [a, b]}]})
        ok = br.validate({"name": BRAND, "colorways": [{"name": "X", "threads": [a, a]}]})
        assert len(ok["colorways"][0]["threads"]) == 2           # one thread, two slots
        with pytest.raises(ValueError, match="same name"):
            br.validate({"name": BRAND, "colorways": [{"name": "X", "threads": [a]},
                                                      {"name": "x", "threads": [a]}]})
        with pytest.raises(ValueError, match="no threads"):
            br.validate({"name": BRAND, "colorways": [{"name": "X", "threads": []}]})
        assert "colorways" not in br.validate({"name": BRAND})   # P6-3 profiles unchanged

    def test_palette_reads_back_the_engines_way(self, dirs):
        prof = br.validate({"name": BRAND})
        cw = {"name": "Tone", "threads": [br.make_thread("White", "#ffffff", "1801"),
                                          br.make_thread("Navy", "#1b2a4a", "1743"),
                                          br.make_thread("White", "#ffffff", "1801")]}
        path = br.install_colorway_palette(prof, cw)
        got = palettes.parse_gpl(Path(path))
        assert got["name"] == "Summit Outfitters / Tone"
        assert [(t["name"], t["number"]) for t in got["threads"]] == [
            ("White", "1801"), ("Navy", "1743")]

    def test_add_list_remove(self):
        assert _cli("brand", "create", *SUMMIT).exit_code == 0
        res = _cli("colorway", "add", "--brand", BRAND, "--name", "Navy on white",
                   "--thread", "Summit Navy", "--thread", "White=#ffffff@1801")
        assert res.exit_code == 0, res.output
        assert _cli("colorway", "add", "--brand", BRAND, "--name", "navy on white",
                    "--thread", "1765").exit_code != 0                    # exists
        assert _cli("colorway", "add", "--brand", BRAND, "--name", "Navy on white",
                    "--thread", "1765", "--force").exit_code == 0
        rows = json.loads(_cli("colorway", "list", "--brand", BRAND).output)["colorways"]
        assert [(r["name"], [t["number"] for t in r["threads"]]) for r in rows] == [
            ("Navy on white", ["1765"])]
        shown = json.loads(_cli("brand", "show", BRAND).output)["brand"]
        assert shown["colorways"][0]["name"] == "Navy on white"
        assert _cli("colorway", "remove", "--brand", BRAND,
                    "--name", "Navy on white").exit_code == 0
        assert "colorways" not in json.loads(_cli("brand", "show", BRAND).output)["brand"]
        assert _cli("colorway", "remove", "--brand", BRAND, "--name", "Nope").exit_code != 0


class TestApply:
    def test_apply_and_undo(self, tmp_path):
        assert _cli("brand", "create", *SUMMIT).exit_code == 0
        assert _cli("colorway", "add", "--brand", BRAND, "--name", "Night",
                    "--thread", "1765", "--thread", "1743",
                    "--thread", "White=#ffffff@1801", "--thread", "1765").exit_code == 0
        svg, proj = _project(tmp_path)
        before = svg.read_text(encoding="utf-8")
        res = _cli("colorway", "apply", "--project", str(proj), "--brand", BRAND,
                   "--colorway", "Night")
        assert res.exit_code == 0, res.output
        out = json.loads(res.output)
        assert [r["from"] for r in out["slots"]] == SLOT_COLORS
        assert out["merged_slots"] == [[1, 4]]
        text = svg.read_text(encoding="utf-8")
        assert "#00aa00" not in text and "Summit Outfitters / Night" in text
        assert _cli("session", "undo", "--project", str(proj)).exit_code == 0
        assert svg.read_text(encoding="utf-8").count("#00aa00") == before.count("#00aa00")

    def test_too_few_threads_refused(self, tmp_path):
        assert _cli("brand", "create", *SUMMIT).exit_code == 0
        assert _cli("colorway", "add", "--brand", BRAND, "--name", "Two",
                    "--thread", "1765", "--thread", "1743").exit_code == 0
        _svg, proj = _project(tmp_path)
        res = _cli("colorway", "apply", "--project", str(proj), "--brand", BRAND,
                   "--colorway", "Two")
        assert res.exit_code != 0 and "sews 4 color" in res.output


@pytest.mark.skipif(discover() is None, reason="Ink/Stitch binary not installed")
class TestAgainstEngine:
    def _threadlist_order(self, path):
        lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
        start = lines.index("Thread Order") + 3          # title, rule, blank
        rows = []
        for ln in lines[start:]:
            if not ln.strip():
                break
            rows.append(ln.split(" ", 1)[1].split(" - ")[0])     # "<name> #<number>"
        return rows

    def test_colorways_change_threads_not_stitches(self, tmp_path):
        """Differential: two colorways of one design give byte-different PES
        thread tables and threadlists naming each colorway's threads, in the
        engine's own block order = our slot order (clone first, stroke_first
        reversed), while the stitch records are identical."""
        import pyembroidery as pe
        assert _cli("brand", "create", *SUMMIT).exit_code == 0
        for name, threads in (("Day", ["1743", "Green=#00aa00@1849", "1765",
                                        "White=#ffffff@1801"]),
                              ("Night", ["White=#ffffff@1801", "1765", "1743",
                                         "Madeira Polyneon:1800"])):
            args = [a for t in threads for a in ("--thread", t)]
            assert _cli("colorway", "add", "--brand", BRAND, "--name", name,
                        *args).exit_code == 0
        svg, proj = _project(tmp_path)
        before = svg.read_bytes()
        out = tmp_path / "out"
        res = _cli("colorway", "export", "--project", str(proj), "--brand", BRAND,
                   "--formats", "dst,pes", "--out-dir", str(out), "--threadlist")
        assert res.exit_code == 0, res.output
        assert svg.read_bytes() == before                          # project untouched
        assert sorted(p.name for p in out.iterdir()) == [
            "logo_day.dst", "logo_day.pes", "logo_day_threadlist.txt",
            "logo_night.dst", "logo_night.pes", "logo_night_threadlist.txt"]
        # the engine's thread order: blocks by sewing order, c repeats slot 3
        assert self._threadlist_order(out / "logo_day_threadlist.txt") == [
            "Summit Navy #1743", "Green #1849", "Summit Orange #1765",
            "Summit Navy #1743", "Summit Orange #1765", "White #1801"]
        night = self._threadlist_order(out / "logo_night_threadlist.txt")
        assert night[:3] == ["White #1801", "Summit Orange #1765", "Summit Navy #1743"]
        assert night[-1].endswith("#1800")
        day, nite = pe.read(str(out / "logo_day.pes")), pe.read(str(out / "logo_night.pes"))
        assert day.stitches == nite.stitches                      # same stitching
        assert [t.color for t in day.threadlist] != [t.color for t in nite.threadlist]
        assert (out / "logo_day.dst").read_bytes() == (out / "logo_night.dst").read_bytes()
