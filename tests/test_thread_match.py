"""P5-2: nearest thread the engine's way, and the headless Apply Palette.

The engine's answer is colormath2's (lib/threads/palette.py nearest_color);
where colormath2 is installed these tests compare against it directly.
"""

from __future__ import annotations

import json

import pytest

np = pytest.importorskip("numpy")

from click.testing import CliRunner
from lxml import etree

from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery import thread_match as tm
from cli_anything_inkstitch.embroidery.palettes import (
    list_palettes,
    read_palette,
)

needs_palettes = pytest.mark.skipif(
    not list_palettes(), reason="no Ink/Stitch palettes directory found")

TINY = {"name": "Tiny", "threads": [
    {"hex": "#ff0000", "name": "Red", "number": "1"},
    {"hex": "#00ff00", "name": "Green", "number": "2"},
    {"hex": "#0000ff", "name": "Blue", "number": "3"},
    {"hex": "#ffffff", "name": "White", "number": "4"},
    {"hex": "#000000", "name": "Black", "number": "5"},
]}


def _rgb(h):
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


class TestMath:
    def test_lab_of_known_colors(self):
        # white is L 100 (D65); black is 0; sRGB red's Lab is well known
        lab = tm.lab([(255, 255, 255), (0, 0, 0), (255, 0, 0)])
        assert lab[0] == pytest.approx([100, 0, 0], abs=0.01)
        assert lab[1] == pytest.approx([0, 0, 0], abs=0.01)
        assert lab[2] == pytest.approx([53.24, 80.09, 67.20], abs=0.05)

    def test_cie94_is_asymmetric_like_the_engine(self):
        a, b = tm.lab([(200, 30, 30)]), tm.lab([(120, 120, 120)])
        assert tm.delta_e94(a, b)[0] != pytest.approx(tm.delta_e94(b, a)[0])

    def test_nearest_in_a_tiny_palette(self):
        got = tm.nearest_threads([(250, 10, 10), (10, 10, 240), (245, 245, 245)],
                                 TINY["threads"])
        assert [i for i, _ in got] == [0, 2, 3]
        assert got[2][1] < 3


class TestAgainstColormath:
    """The engine's own library decides; we must agree with it."""

    @needs_palettes
    @pytest.mark.parametrize("name", ["Madeira Polyneon", "Isacord Polyester", "DMC"])
    def test_same_thread_as_colormath2(self, name):
        cm = pytest.importorskip("colormath2")  # noqa: F841
        from colormath2.color_conversions import convert_color
        from colormath2.color_diff import delta_e_cie1994
        from colormath2.color_objects import LabColor, sRGBColor
        threads = read_palette(name)["threads"]
        t_lab = [convert_color(sRGBColor(*_rgb(t["hex"]), is_upscaled=True), LabColor)
                 for t in threads]
        mine = tm.lab([_rgb(t["hex"]) for t in threads])
        theirs = np.array([[x.lab_l, x.lab_a, x.lab_b] for x in t_lab])
        assert np.abs(mine - theirs).max() < 1e-6
        rng = np.random.default_rng(7)
        colors = [tuple(int(v) for v in rng.integers(0, 256, 3)) for _ in range(60)]
        ours = tm.nearest_threads(colors, threads)
        for c, (i, de) in zip(colors, ours):
            target = convert_color(sRGBColor(*c, is_upscaled=True), LabColor)
            # compare_thread_colors(thread, color): thread first
            des = [delta_e_cie1994(t, target, K_L=2) for t in t_lab]
            j = min(range(len(threads)), key=des.__getitem__)
            assert i == j, (c, threads[i], threads[j])
            assert de == pytest.approx(des[j], abs=1e-6)


def _svg(body):
    return etree.ElementTree(etree.fromstring(
        '<svg xmlns="http://www.w3.org/2000/svg" '
        'xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape" '
        'xmlns:inkstitch="http://inkstitch.org/namespace">' + body + "</svg>"))


class TestApplyPalette:
    def test_fill_and_stroke_each_snap(self):
        tree = _svg('<path id="a" d="M0,0 L9,0 L9,9 Z" style="fill:#f01010;stroke:#1010e0"/>'
                    '<path id="b" d="M0,0 L9,9" style="fill:none;stroke:#fafafa"/>')
        out = tm.apply_palette(tree, TINY)
        a = tree.getroot()[0]
        b = tree.getroot()[1]
        assert "fill:#ff0000" in a.get("style") and "stroke:#0000ff" in a.get("style")
        assert "stroke:#ffffff" in b.get("style") and "fill:none" in b.get("style")
        assert {(c["id"], c["property"]) for c in out["changes"]} == {
            ("a", "fill"), ("a", "stroke"), ("b", "stroke")}

    def test_presentation_attribute_color_is_overridden_by_style(self):
        tree = _svg('<rect id="r" x="0" y="0" width="5" height="5" fill="#00ee00"/>')
        tm.apply_palette(tree, TINY)
        assert "fill:#00ff00" in tree.getroot()[0].get("style")

    def test_skips_what_the_engine_skips(self):
        tree = _svg(
            '<path id="hid" d="M0,0 L9,0 L9,9 Z" style="display:none;fill:#f01010"/>'
            '<path id="guide" d="M0,0 L9,9" style="fill:none;stroke:#f01010;'
            'marker-start:url(#inkstitch-guide-line-marker)"/>'
            '<path id="grad" d="M0,0 L9,0 L9,9 Z" style="fill:url(#g)"/>'
            '<path id="ok" d="M0,0 L9,0 L9,9 Z" style="fill:#f01010"/>')
        out = tm.apply_palette(tree, TINY)
        assert [c["id"] for c in out["changes"]] == ["ok"]
        assert [s["id"] for s in out["skipped"]] == ["grad"]
        assert "#f01010" in tree.getroot()[1].get("style")

    def test_ids_and_dry_run(self):
        tree = _svg('<path id="a" d="M0,0 L9,0 L9,9 Z" style="fill:#f01010"/>'
                    '<path id="b" d="M0,0 L9,0 L9,9 Z" style="fill:#f01010"/>')
        out = tm.apply_palette(tree, TINY, ids=["b"], dry_run=True)
        assert [c["id"] for c in out["changes"]] == ["b"]
        assert all("#f01010" in e.get("style") for e in tree.getroot())

    def test_collisions_are_reported(self):
        tree = _svg('<path id="a" d="M0,0 L9,0 L9,9 Z" style="fill:#f01010"/>'
                    '<path id="b" d="M0,0 L9,0 L9,9 Z" style="fill:#e02020"/>')
        out = tm.apply_palette(tree, TINY)
        col = tm.collisions(out["colors"])
        assert col == [{"thread": "Red", "number": "1",
                        "from": ["#f01010", "#e02020"]}]


# ---- command ------------------------------------------------------------------

def _cli(*a):
    return CliRunner().invoke(root, ["--json", *a])


def _project(tmp_path, body):
    svg = tmp_path / "d.svg"
    svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="20mm" height="20mm" '
                   'viewBox="0 0 75.59 75.59">' + body + "</svg>", encoding="utf-8")
    proj = tmp_path / "d.json"
    assert _cli("document", "open", "--project", str(proj), "--svg", str(svg)).exit_code == 0
    return proj, svg


@needs_palettes
class TestCommand:
    def test_snaps_records_palette_and_undoes(self, tmp_path):
        proj, svg = _project(tmp_path, '<path id="a" d="M5,5 L60,5 L60,60 Z" '
                                       'style="fill:#c62a28"/>')
        before = svg.read_text(encoding="utf-8")
        res = _cli("document", "apply-palette", "--project", str(proj),
                   "--palette", "Madeira Polyneon")
        assert res.exit_code == 0, res.output
        out = json.loads(res.output)
        row = out["colors"][0]
        assert row["from"] == "#c62a28" and row["to"] != "#c62a28"
        threads = read_palette("Madeira Polyneon")["threads"]
        assert row["to"] in {t["hex"] for t in threads}
        text = svg.read_text(encoding="utf-8")
        assert f"fill:{row['to']}" in text
        assert "Madeira Polyneon" in text          # <metadata> thread-palette
        assert _cli("session", "undo", "--project", str(proj)).exit_code == 0
        assert svg.read_text(encoding="utf-8").count("#c62a28") == before.count("#c62a28")
        assert "Madeira Polyneon" not in svg.read_text(encoding="utf-8")

    def test_unknown_palette_lists_names(self, tmp_path):
        proj, _svg_path = _project(tmp_path, '<path id="a" d="M5,5 L60,5 L60,60 Z" '
                                             'style="fill:#c62a28"/>')
        res = _cli("document", "apply-palette", "--project", str(proj),
                   "--palette", "No Such Thread Co")
        assert res.exit_code != 0
        assert "Madeira Polyneon" in res.output

    def test_import_image_palette_snaps_every_layer(self, tmp_path):
        pytest.importorskip("vtracer")
        from PIL import Image, ImageDraw
        im = Image.new("RGB", (300, 200), "white")
        d = ImageDraw.Draw(im)
        d.rectangle((20, 20, 140, 180), fill=(198, 42, 40))
        d.rectangle((160, 20, 280, 180), fill=(31, 58, 104))
        png = tmp_path / "two.png"
        im.save(png)
        res = _cli("document", "import-image", "--project", str(tmp_path / "t.json"),
                   "--image", str(png), "--width-mm", "60",
                   "--palette", "Madeira Polyneon")
        assert res.exit_code == 0, res.output
        out = json.loads(res.output)
        hexes = {t["hex"] for t in read_palette("Madeira Polyneon")["threads"]}
        assert len(out["layers"]) == 2
        for lay in out["layers"]:
            assert lay["color"] in hexes and lay["thread"]["name"]
            assert lay["source_color"] != lay["color"]
        assert out["collisions"] == []
        text = (tmp_path / "t.svg").read_text(encoding="utf-8")
        assert all(f"fill:{lay['color']}" in text for lay in out["layers"])


@needs_palettes
@pytest.mark.skipif(__import__("cli_anything_inkstitch.binary", fromlist=["discover"])
                    .discover() is None, reason="Ink/Stitch binary not installed")
def test_engine_stitches_the_thread_colors(tmp_path):
    """Differential: the plan's block colors are the source colors before
    and the palette's thread colors after."""
    from cli_anything_inkstitch.artifact import design_model as dm
    from cli_anything_inkstitch.binary import discover
    proj, svg = _project(tmp_path, '<path id="a" d="M5,5 L35,5 L35,35 L5,35 Z" '
                                   'style="fill:#c62a28"/>'
                                   '<path id="b" d="M40,5 L70,5 L70,35 L40,35 Z" '
                                   'style="fill:#1f3a68"/>')

    def plan_colors():
        blocks = dm.extract_stitch_blocks(dm._render_plan(discover(), str(svg), None))
        return [b["color"].lower() for b in blocks["blocks"]]

    def close(got, want):
        # the preview nudges colors so they show on white
        # (lib/svg/rendering.py visible_on_white): compare within a few levels
        return len(got) == len(want) and all(
            max(abs(a - b) for a, b in zip(_rgb(g), _rgb(w))) <= 4
            for g, w in zip(got, want))

    src = ["#c62a28", "#1f3a68"]
    assert close(plan_colors(), src)
    res = _cli("document", "apply-palette", "--project", str(proj),
               "--palette", "Isacord Polyester")
    assert res.exit_code == 0, res.output
    want = [row["to"] for row in json.loads(res.output)["colors"]]
    assert close(plan_colors(), want) and not close(want, src)
