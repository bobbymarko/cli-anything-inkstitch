"""P1-6c evidence: what `export file` tells you about a broken design.

    python docs/evidence/P1-6c/probe.py > docs/evidence/P1-6c/probe_after.txt
    (PYTHONPATH=<old checkout>/src for the before run)
"""
import json
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parents[3]
H4 = (ROOT / "tests" / "test_export_engine_check.py").read_text().split('H4_SVG = """')[1].split('"""')[0]


def cli(*a):
    r = subprocess.run([sys.executable, "-m", "cli_anything_inkstitch", "--json", *a],
                       capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr


def export(svg_text_or_path, label, *extra):
    with tempfile.TemporaryDirectory() as d:
        d = pathlib.Path(d)
        if isinstance(svg_text_or_path, pathlib.Path):
            svg = svg_text_or_path
        else:
            svg = d / "d.svg"
            svg.write_text(svg_text_or_path)
        proj = d / "p.inkstitch-cli.json"
        cli("document", "open", "--project", str(proj), "--svg", str(svg))
        code, out, err = cli("export", "file", "--project", str(proj), "--format", "dst",
                             "--out", str(d / "o.dst"), *extra)
        p = json.loads(out)
        ec = p.get("engine_check")
        summary = ("(no engine_check in payload)" if ec is None else
                   f"errors={ec['errors']} warnings={ec['warnings']} "
                   f"type_warnings={ec['type_warnings']} "
                   + "; ".join(f"{i['category']}:{i['name']}@({i['x_mm']},{i['y_mm']})mm"
                               for i in ec["issues"]))
        print(f"{label:28s} exit={code} stitches={p.get('stitches')}  {summary}")


export(H4, "H4 probe (all)")
export(H4, "H4 probe --id good", "--id", "good")
for svg in sorted((ROOT / "tests" / "fixtures" / "reference").glob("*.svg")):
    export(svg, f"reference {svg.stem}")
