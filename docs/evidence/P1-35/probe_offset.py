import json, sys, tempfile
from click.testing import CliRunner
from cli_anything_inkstitch.cli import root
from cli_anything_inkstitch.trace import lineart
import cli_anything_inkstitch.artifact.design_model as dm
seen = []
real = dm.apply_edits
def spy(path, edits, *a, **k):
    if edits and edits[0].get("op") == "set_path":
        from cli_anything_inkstitch.artifact.gate import flatten_path
        objs = {o["id"]: o for o in dm.read_design(path)["objects"]}
        seen.append([flatten_path(objs[e["id"]]["d"]) for e in edits])
        seen.append(edits[0]["d"][:80])
    return real(path, edits, *a, **k)
dm.apply_edits = spy
regs = []
ru = lineart.uncovered_ink
def spy2(img, polys, **kw):
    out = ru(img, polys, **kw); regs.append(out[1]); return out
lineart.uncovered_ink = spy2
for img, w in [(sys.argv[1], "80")]:
    with tempfile.TemporaryDirectory() as d:
        r = CliRunner().invoke(root, ["--json", "tools", "digitize-lineart", "--project", f"{d}/p.json", "--image", img, "--width-mm", w, "--no-route"])
        p = json.loads(r.stdout)
    pts = [q for poly in seen[0] for q in poly] if seen else []
    print("step-5 shift applied:", bool(seen), seen[1] if seen else "")
    print("registration offset after step 5 (src px):", regs, "spurs", p["spurs_removed"])
