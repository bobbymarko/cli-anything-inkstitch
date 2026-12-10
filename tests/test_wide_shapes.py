"""P4-3: satin, split satin or fill by width, and `element describe` width_advice."""

from __future__ import annotations

import json

from click.testing import CliRunner

from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.embroidery.wide_shapes import advise

NS = 'xmlns="http://www.w3.org/2000/svg" xmlns:inkstitch="http://inkstitch.org/namespace"'
V4 = '<metadata><inkstitch_svg_version>4</inkstitch_svg_version></metadata>'


class TestAdvise:
    def test_bands(self):
        assert advise(0.4, 0.3, 0.45)["choice"] == "running_stitch"      # under the gate's 0.5 mm
        assert advise(0.8, 0.7, 0.9)["choice"] == "satin"
        assert "pull_compensation" in advise(0.8, 0.7, 0.9)["reason"]   # narrow: widen
        assert advise(4, 3.8, 4.2)["choice"] == "satin"
        assert advise(7, 6.5, 7.0)["choice"] == "satin"                 # 7 mm itself stays satin

    def test_wide_even_column_splits(self):
        a = advise(9, 8.5, 9.5)
        assert a["choice"] == "split_satin" and "auto-split" in a["next"]
        assert "12 mm" in advise(14, 14, 14)["reason"]                  # over the machine limit

    def test_already_split_is_left(self):
        assert advise(14, 14, 14, split_mm=7)["next"] == "params auto-spacing"

    def test_varying_width_goes_to_fill(self):
        assert advise(8, 4, 12)["choice"] == "fill"
        assert advise(8, 4, 12, split_mm=7)["choice"] == "fill"          # a split would vary too


def test_describe_reports_width_advice(tmp_path):
    body = ('<path id="n" d="M5,5 L35,5 M5,9 L35,9" fill="none" stroke="#000" '
            'inkstitch:satin_column="True"/>'
            '<path id="w" d="M5,20 L35,20 M5,30 L35,30" fill="none" stroke="#000" '
            'inkstitch:satin_column="True"/>'
            '<rect id="r" x="5" y="40" width="10" height="10" fill="#f00"/>')
    svg = tmp_path / "d.svg"
    svg.write_text(f'<svg {NS} width="40mm" height="60mm" viewBox="0 0 40 60">{V4}{body}</svg>')
    proj = str(tmp_path / "p.json")
    r = CliRunner().invoke(root, ["--json", "document", "open", "--project", proj, "--svg", str(svg)])
    assert r.exit_code == 0
    d = json.loads(CliRunner().invoke(root, ["--json", "element", "describe", "--project", proj,
                                             "--no-neighbors"]).output)
    by = {e["id"]: e.get("width_advice") for e in d["elements"]}
    assert by["n"]["choice"] == "satin" and by["n"]["width_mm"]["median"] == 4.0
    assert by["w"]["choice"] == "split_satin" and by["w"]["width_mm"]["widest"] == 10.0
    assert by["r"] is None
    one = json.loads(CliRunner().invoke(root, ["--json", "element", "describe", "--project", proj,
                                               "--id", "w"]).output)
    assert one["width_advice"]["choice"] == "split_satin"
