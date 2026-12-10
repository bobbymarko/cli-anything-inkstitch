"""Thread coverage of the design's art: where fabric will show (P2-2).

Needle-penetration density (embroidery/density.py) answers "will this damage
the fabric"; it cannot see a gap, because a gap has no penetrations to count
and a plain wide satin has few per mm² yet covers fully (P1-4: 0.61/mm²).
Coverage asks the other question: of the area the art says is stitched,
how much does thread actually lie on?

* Thread is drawn as each stitch segment of the engine's plan, 0.37 mm wide:
  the engine's own thread thickness for its realistic render
  (lib/svg/rendering.py ``stitch_height`` 1.398 px = 0.37 mm).
* Art area: filled shapes (even-odd, holes kept) and satin columns (between
  the two rails, or between two closed rails for a ring). Running stitches
  have no area and are not judged.
* A cell is *low* when it lies mostly inside the art and thread covers less
  than LOW_COVERAGE of it. LOW_COVERAGE is what parallel rows give at 0.6 mm
  spacing, 0.37 / 0.6: the edge of the reviewed usual row-spacing range,
  past which the fabric shows between rows (schema/bootstrap.py
  row_spacing_mm, P1-21).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

THREAD_WIDTH_MM = 1.398 / (96 / 25.4)     # lib/svg/rendering.py stitch_height
LOW_COVERAGE = THREAD_WIDTH_MM / 0.6
INSIDE_MIN = 0.75     # a cell is judged only if this share of it is art
# raster resolution: the thread is exactly 8 pixels wide (a rounded width,
# e.g. 7 px at 0.05 mm, under-reports every coverage by ~5%)
RES_MM = THREAD_WIDTH_MM / 8


def _fill_area(d: str):
    from shapely.geometry import Polygon

    from cli_anything_inkstitch.artifact.design_model import split_subpaths
    from cli_anything_inkstitch.artifact.gate import flatten_path
    shape = None
    for sub in split_subpaths(d):
        pts = flatten_path(sub, 24)
        if len(pts) < 3:
            continue
        p = Polygon(pts).buffer(0)
        shape = p if shape is None else shape.symmetric_difference(p)   # even-odd
    return shape


def _satin_area(d: str):
    from shapely.geometry import LineString, Polygon

    from cli_anything_inkstitch.artifact.design_model import split_subpaths
    from cli_anything_inkstitch.artifact.gate import flatten_path
    subs = [flatten_path(s, 24) for s in split_subpaths(d)]
    subs = [s for s in subs if len(s) >= 2]
    if len(subs) < 2:
        return None
    a, b = sorted(subs, key=lambda p: LineString(p).length, reverse=True)[:2]
    if math.dist(a[0], a[-1]) < 1e-3 and math.dist(b[0], b[-1]) < 1e-3:
        return Polygon(a).buffer(0).symmetric_difference(Polygon(b).buffer(0))
    if math.dist(a[0], b[0]) + math.dist(a[-1], b[-1]) > math.dist(a[0], b[-1]) + math.dist(a[-1], b[0]):
        b = b[::-1]
    return Polygon(list(a) + list(b[::-1])).buffer(0)


def art_area(root, ids=None):
    """Union of the stitched areas of the document's elements, in user units
    (ancestor transforms applied; the plan is in the same space)."""
    from lxml import etree
    from shapely.ops import unary_union

    from cli_anything_inkstitch.svg.elements import classify
    from cli_anything_inkstitch.svg.geometry import ctm_for, transform_d
    wanted = set(ids or [])
    parts = []
    for el in root.iter():
        if not isinstance(el.tag, str) or etree.QName(el.tag).localname != "path":
            continue
        if wanted and el.get("id") not in wanted:
            continue
        d = el.get("d")
        if not d or any(isinstance(a.tag, str) and etree.QName(a.tag).localname in ("defs", "metadata")
                        for a in el.iterancestors()):
            continue
        st = classify(el)
        if st in ("unassigned", "running_stitch", "bean_stitch", "manual_stitch",
                  "ripple_stitch", "zigzag_stitch"):
            continue
        d = transform_d(d, ctm_for(el))
        g = _satin_area(d) if st in ("satin_column", "e_stitch", "s_stitch") else _fill_area(d)
        if g is not None and not g.is_empty:
            parts.append(g)
    return unary_union(parts) if parts else None


@dataclass
class CoverageGrid:
    x0: float          # mm
    y0: float
    cell_mm: float
    rows: int
    cols: int
    inside: list       # [r][c] share of the cell that is art
    covered: list      # [r][c] share of the cell's art that thread covers


def coverage_grid(paths, area, uu_per_mm: float, cell_mm: float = 1.0) -> CoverageGrid | None:
    """Rasterise art and thread at RES_MM and sum per cell.

    `paths`: the plan's continuous stitch sections (lists of (x, y) in user
    units); a jump starts a new section, so travel the engine jumps is not
    drawn as thread."""
    import numpy as np
    from PIL import Image, ImageDraw
    if area is None or area.is_empty:
        return None
    minx, miny, maxx, maxy = (v / uu_per_mm for v in area.bounds)
    pad = cell_mm
    x0, y0 = math.floor((minx - pad) / cell_mm) * cell_mm, math.floor((miny - pad) / cell_mm) * cell_mm
    cols = int(math.ceil((maxx + pad - x0) / cell_mm))
    rows = int(math.ceil((maxy + pad - y0) / cell_mm))
    k = int(round(cell_mm / RES_MM))
    cell_mm = k * RES_MM          # whole pixels per cell
    cols = int(math.ceil((maxx + pad - x0) / cell_mm))
    rows = int(math.ceil((maxy + pad - y0) / cell_mm))
    W, H = cols * k, rows * k

    def px(x, y):
        return ((x / uu_per_mm - x0) / RES_MM, (y / uu_per_mm - y0) / RES_MM)

    art = Image.new("1", (W, H), 0)
    ga = ImageDraw.Draw(art)
    geoms = getattr(area, "geoms", [area])
    for poly in geoms:
        if poly.geom_type != "Polygon":
            continue
        ga.polygon([px(*p) for p in poly.exterior.coords], fill=1)
        for hole in poly.interiors:
            ga.polygon([px(*p) for p in hole.coords], fill=0)

    thread = Image.new("1", (W, H), 0)
    gt = ImageDraw.Draw(thread)
    wpx = 8
    r = wpx / 2
    for path in paths:
        pts = [px(*p) for p in path]
        if len(pts) >= 2:
            gt.line(pts, fill=1, width=wpx)
        for x, y in pts:       # round joints, like the engine's round line caps
            gt.ellipse([x - r, y - r, x + r, y + r], fill=1)

    a = np.array(art, dtype=bool)
    t = np.array(thread, dtype=bool) & a
    a_cells = a.reshape(rows, k, cols, k).sum(axis=(1, 3))
    t_cells = t.reshape(rows, k, cols, k).sum(axis=(1, 3))
    inside = (a_cells / (k * k)).tolist()
    covered = np.where(a_cells > 0, t_cells / np.maximum(a_cells, 1), 0.0).tolist()
    return CoverageGrid(x0, y0, cell_mm, rows, cols, inside, covered)


def low_regions(grid: CoverageGrid, *, low: float = LOW_COVERAGE,
                inside_min: float = INSIDE_MIN) -> list[dict]:
    """Connected regions of judged cells under `low` coverage, largest first."""
    cells = {(r, c) for r in range(grid.rows) for c in range(grid.cols)
             if grid.inside[r][c] >= inside_min and grid.covered[r][c] < low}
    regions = []
    while cells:
        stack = [cells.pop()]
        comp = []
        while stack:
            r, c = stack.pop()
            comp.append((r, c))
            for n in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
                if n in cells:
                    cells.remove(n)
                    stack.append(n)
        rs = [p[0] for p in comp]
        cs = [p[1] for p in comp]
        cov = sum(grid.covered[r][c] for r, c in comp) / len(comp)
        regions.append({
            "area_mm2": round(len(comp) * grid.cell_mm ** 2, 2),
            "coverage": round(cov, 2),
            "bbox_mm": [round(grid.x0 + min(cs) * grid.cell_mm, 2),
                        round(grid.y0 + min(rs) * grid.cell_mm, 2),
                        round(grid.x0 + (max(cs) + 1) * grid.cell_mm, 2),
                        round(grid.y0 + (max(rs) + 1) * grid.cell_mm, 2)],
        })
    return sorted(regions, key=lambda g: -g["area_mm2"])


def judged_summary(grid: CoverageGrid, *, low: float = LOW_COVERAGE,
                   inside_min: float = INSIDE_MIN) -> dict:
    judged = [(r, c) for r in range(grid.rows) for c in range(grid.cols)
              if grid.inside[r][c] >= inside_min]
    lows = [p for p in judged if grid.covered[p[0]][p[1]] < low]
    covs = sorted(grid.covered[r][c] for r, c in judged)
    return {
        "judged_cells": len(judged),
        "low_cells": len(lows),
        "low_share": round(len(lows) / len(judged), 3) if judged else 0.0,
        "median_coverage": round(covs[len(covs) // 2], 2) if covs else None,
    }



def render_coverage(grid: CoverageGrid, out_path: str, *, low: float = LOW_COVERAGE,
                    inside_min: float = INSIDE_MIN, high_cells=None, scale: int = 8) -> str:
    """PNG: blue = low coverage, green = ok, red = high needle density
    (`high_cells`: set of (row, col) from the density grid, optional); grey
    = art cells too close to an edge to judge."""
    from PIL import Image
    img = Image.new("RGBA", (grid.cols * scale, grid.rows * scale), (255, 255, 255, 0))
    px = img.load()
    for r in range(grid.rows):
        for c in range(grid.cols):
            ins = grid.inside[r][c]
            if ins <= 0:
                continue
            if high_cells and (r, c) in high_cells:
                col = (220, 40, 40, 255)
            elif ins < inside_min:
                col = (190, 190, 190, 160)
            elif grid.covered[r][c] < low:
                col = (40, 90, 230, 255)
            else:
                col = (60, 170, 80, 200)
            for y in range(r * scale, (r + 1) * scale):
                for x in range(c * scale, (c + 1) * scale):
                    px[x, y] = col
    img.save(out_path)
    return out_path
