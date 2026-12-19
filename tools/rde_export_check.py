"""Export check: does each converted fill really start and end where Chroma did?

The converter attaches Chroma's entry and exit (the object's first and last
stitch in the .rde) to every fill as Ink/Stitch starting_point / ending_point
commands. This exports the SVG through Ink/Stitch and measures, per fill, how
far the sewn first and last stitch land from those commanded points.

    python3 tools/rde_export_check.py design.svg [--inkstitch PATH]

Elements are matched to the stitch stream by order: Ink/Stitch sews each fill
as one run, separated by trims, jumps or colour changes. The export is centred
on the design, so one translation (the median offset of the starts) aligns it.
2026-12-07, Lake Minnetonka / Lake Superior: start <= 0.7 mm, end <= 0.4 mm on
every fill; the same file without commands: median 10 / 22 mm, worst 18 cm.
"""

import csv
import io
import os
import re
import statistics
import subprocess
import sys

PX_TO_MM = 25.4 / 96


def commanded_points(svg):
    uses = {m.group(1): (m.group(2), float(m.group(3)) * PX_TO_MM, float(m.group(4)) * PX_TO_MM)
            for m in re.finditer(r'<use[^>]*?id="([^"]+)"[^>]*?href="#inkstitch_(\w+)"'
                                 r'[^>]*?\sx="([-\d.]+)"\s+y="([-\d.]+)"', svg)}
    cmds = {}
    for m in re.finditer(r'<path[^>]*>', svg):
        a = re.search(r'connection-start="#([^"]+)"', m.group(0))
        b = re.search(r'connection-end="#([^"]+)"', m.group(0))
        if a and b and a.group(1) in uses:
            kind, x, y = uses[a.group(1)]
            cmds.setdefault(b.group(1), {})[kind] = (x, y)
    order = re.findall(r'<path id="(rde\d+)"[^>]*fill:#', svg)
    return order, cmds


def stitch_runs(csv_text):
    """Ink/Stitch's CSV export (0.1 mm units) split into runs at every
    trim, jump, colour change and end."""
    runs, cur = [], []
    for row in csv.reader(io.StringIO(csv_text)):
        if len(row) >= 5 and row[0] == '*':
            if row[2] in ('TRIM', 'COLOR_CHANGE', 'END', 'JUMP'):
                if cur:
                    runs.append(cur)
                    cur = []
            elif row[2] == 'STITCH':
                cur.append((float(row[3]) / 10, float(row[4]) / 10))
    if cur:
        runs.append(cur)
    return runs


def check(svg_path, inkstitch):
    svg = open(svg_path).read()
    order, cmds = commanded_points(svg)
    out = subprocess.run([inkstitch, '--extension=output', '--format=csv', svg_path],
                         capture_output=True, text=True, timeout=900,
                         env={**os.environ, 'INKSTITCH_OFFLINE_SCRIPT': 'true'})
    runs = stitch_runs(out.stdout)
    print(f'fills {len(order)}  with commands {len(cmds)}  sewn runs {len(runs)}')
    if len(runs) != len(order):
        print('run count differs from fill count: matching by order is not safe')
        return 1
    pairs = [(e, cmds[e], r) for e, r in zip(order, runs) if e in cmds]
    if not pairs:
        print('no commands to check')
        return 1
    dx = statistics.median(r[0][0] - c['starting_point'][0] for _, c, r in pairs)
    dy = statistics.median(r[0][1] - c['starting_point'][1] for _, c, r in pairs)

    def dist(p, q):
        return ((p[0] - dx - q[0]) ** 2 + (p[1] - dy - q[1]) ** 2) ** 0.5

    rows = [(e, dist(r[0], c['starting_point']), dist(r[-1], c['ending_point']))
            for e, c, r in pairs]
    for e, a, b in rows:
        print(f'  {e:7s} start {a:5.2f} mm  end {b:5.2f} mm')
    sa = [a for _, a, _ in rows]
    sb = [b for _, _, b in rows]
    print(f'start median {statistics.median(sa):.2f} / max {max(sa):.2f} mm;  '
          f'end median {statistics.median(sb):.2f} / max {max(sb):.2f} mm')
    return 0 if max(sa + sb) <= 1.5 else 1


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    ink = (sys.argv[sys.argv.index('--inkstitch') + 1] if '--inkstitch' in sys.argv
           else os.environ.get('INKSTITCH_BINARY', os.path.expanduser('~/.local/bin/inkstitch')))
    if '--inkstitch' in sys.argv:
        args = [a for a in args if a != ink]
    sys.exit(check(args[0], ink))
