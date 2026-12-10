"""P1-23 known answer: which element each troubleshoot issue belongs to.

Ground truth = troubleshoot run on each element ALONE (the extension
validates only the selection, lib/extensions/base.py get_nodes): every issue
it reports belongs to that element. Compared with svg/issue_owner.py's
attribution of the whole-document run, (a) by geometry only and (b) with
engine confirmation of ties.

Usage: python docs/evidence/P1-23/ground_truth.py [fixture.svg ...]
       (default: every reference design) > docs/evidence/P1-23/ground_truth.txt
"""
import shutil
import sys
import tempfile
from pathlib import Path

from lxml import etree

from cli_anything_inkstitch.binary import discover, run_extension_full
from cli_anything_inkstitch.svg import issue_owner
from cli_anything_inkstitch.svg.validation import parse_validation_layer

REF = Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "reference"


def troubleshoot(binary, svg, ids=None):
    out, _ = run_extension_full(binary, "troubleshoot", str(svg), ids=ids or [], capture_stdout=True)
    return parse_validation_layer(out)["issues"]


def key(i):
    return (i["name"], round(i["x"], 2), round(i["y"], 2))


def main(paths):
    binary = discover()
    total = wrong_geo = wrong_conf = unresolved_geo = unresolved_conf = 0
    for src in paths:
        with tempfile.TemporaryDirectory() as d:
            svg = Path(d) / "d.svg"
            shutil.copy(src, svg)
            root = etree.parse(str(svg)).getroot()
            truth = {}
            for el in issue_owner.candidate_elements(root):
                for i in troubleshoot(binary, svg, [el.get("id")]):
                    truth.setdefault(key(i), set()).add(el.get("id"))
            issues = troubleshoot(binary, svg)
            geo = [dict(i) for i in issues]
            issue_owner.attribute(root, geo, narrow=False)
            conf = [dict(i) for i in issues]
            issue_owner.attribute(root, conf, confirm=lambda eid: troubleshoot(binary, svg, [eid]), narrow=False)
            print(f"== {Path(src).name}: {len(issues)} issues")
            for g, c in zip(geo, conf):
                t = truth.get(key(g), set())
                total += 1
                ok_g = g["id"] in t if g["id"] else False
                ok_c = c["id"] in t if c["id"] else False
                unresolved_geo += g["id"] is None
                unresolved_conf += c["id"] is None
                wrong_geo += g["id"] is not None and not ok_g
                wrong_conf += c["id"] is not None and not ok_c
                print(f"  {g['name'][:30]:30s} truth={sorted(t)} geometry={g['id'] or g.get('id_candidates')}"
                      f" confirmed={c['id'] or c.get('id_candidates')}")
    print(f"\nissues {total}: geometry-only wrong {wrong_geo}, unresolved {unresolved_geo}; "
          f"with confirmation wrong {wrong_conf}, unresolved {unresolved_conf}")
    return 1 if wrong_geo or wrong_conf or unresolved_conf else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or sorted(REF.glob("*.svg"))))
