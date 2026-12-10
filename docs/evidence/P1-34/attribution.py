"""P1-34: warning attribution with fewer confirming troubleshoot runs.

Same known answer as docs/evidence/P1-23/ground_truth.py: troubleshoot run
on each element alone. Three ways to attribute the whole-document run:

  P1-23     geometry, ties settled by confirming runs (narrow=False)
  narrowed  geometry + (a) mined message->class table + (b) outline beats
            area, no engine runs at all
  P1-34     narrowed, then confirming runs for any tie left (the default)

For each: wrong, unresolved, and how many confirming runs it cost.
Usage: python docs/evidence/P1-34/attribution.py > docs/evidence/P1-34/attribution.txt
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
    tally = {m: {"wrong": 0, "unresolved": 0, "runs": 0} for m in ("P1-23", "narrowed", "P1-34")}
    total = 0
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
            print(f"== {Path(src).name}: {len(issues)} issues")
            results = {}
            for mode in tally:
                runs = []

                def confirm(eid, runs=runs):
                    runs.append(eid)
                    return troubleshoot(binary, svg, [eid])

                got = [dict(i) for i in issues]
                issue_owner.attribute(root, got, narrow=mode != "P1-23",
                                      confirm=None if mode == "narrowed" else confirm)
                tally[mode]["runs"] += len(runs)
                results[mode] = got
            for n, issue in enumerate(issues):
                t = truth.get(key(issue), set())
                total += 1
                row = []
                for mode, got in results.items():
                    g = got[n]
                    tally[mode]["unresolved"] += g["id"] is None
                    tally[mode]["wrong"] += g["id"] is not None and g["id"] not in t
                    row.append(f"{mode}={g['id'] or g.get('id_candidates')}")
                print(f"  {issue['name'][:30]:30s} truth={sorted(t)} " + " ".join(row))
    print(f"\nissues {total}")
    for mode, t in tally.items():
        print(f"  {mode:9s} wrong {t['wrong']}, unresolved {t['unresolved']}, confirming runs {t['runs']}")
    bad = tally["P1-34"]["wrong"] or tally["P1-34"]["unresolved"]
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] or sorted(REF.glob("*.svg"))))
