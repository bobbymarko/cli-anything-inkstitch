"""Line-art digitization: raster → verified stroke geometry.

Pure logic for `tools digitize-lineart`.  The pipeline this encodes was
developed on a real design (the rose-bag session, 2026-08) where every
skipped verification step produced a silent failure, so each stage carries
its check:

1. threshold + crop the raster to its ink
2. vector-trace (vtracer) → filled outlines
3. build a px-user-unit SVG document (see svg/units.py for why px)
4. [command] engine fill_to_stroke per fill → centerlines
5. score every stroke's *ink fraction* against the source raster — a
   centerline that mostly runs over blank paper is a tracing spur (the
   medial-axis artifacts at thick-stroke junctions); render an overlay
   PNG so the deletion is visually verifiable before it happens
6. *reverse* coverage: find ink marks no stroke covers (thin accents the
   centerline pass drops) and extract their centerlines to re-add

The two directions of step 5/6 are different checks: stroke→ink catches
geometry that shouldn't exist, ink→stroke catches drawing that got lost.
"""

from __future__ import annotations

from collections import deque
from pathlib import Path

from lxml import etree

SVG_NS = "http://www.w3.org/2000/svg"
INKSTITCH_NS = "http://inkstitch.org/namespace"
PX_PER_MM = 96 / 25.4


# ---- raster preparation -----------------------------------------------------

def threshold_image(image_path: str | Path, threshold: int = 128,
                    margin: int = 8):
    """Load → grayscale → binarize → crop to ink (+margin). Returns PIL image.

    Cropping matters: it makes the raster's pixel grid the canonical
    coordinate system every later verification maps back into.
    """
    from PIL import Image
    img = Image.open(str(image_path)).convert("L")
    img = img.point(lambda v: 0 if v < threshold else 255)
    bbox = ink_bbox(img)
    if bbox is None:
        raise ValueError(f"no dark pixels found in {image_path} "
                         f"(threshold {threshold})")
    x0, y0, x1, y1 = bbox
    x0 = max(0, x0 - margin); y0 = max(0, y0 - margin)
    x1 = min(img.size[0], x1 + margin + 1); y1 = min(img.size[1], y1 + margin + 1)
    return img.crop((x0, y0, x1, y1))


def ink_bbox(img, stride: int = 1):
    """Bbox of dark pixels (inclusive min, inclusive max), or None.

    stride > 1 trades exactness for speed — fine for probes, but the crop
    in threshold_image needs stride 1 (an off-by-one here shifts every
    later raster↔geometry mapping).
    """
    w, h = img.size
    px = img.load()
    xs = [x for x in range(w) if any(px[x, y] < 128 for y in range(0, h, stride))]
    ys = [y for y in range(h) if any(px[x, y] < 128 for x in range(0, w, stride))]
    if not xs or not ys:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def trace_to_svg(bw_png_path: str | Path, out_svg_path: str | Path) -> None:
    """Vector-trace a binarized PNG into filled outlines (vtracer)."""
    try:
        import vtracer
    except ImportError as exc:  # pragma: no cover - environment-dependent
        raise RuntimeError(
            "vtracer is required for tracing: pip install "
            "'cli-anything-inkstitch[trace]'") from exc
    if hasattr(vtracer, "Config"):
        # vtracer >= 1.0 removed convert_image_to_svg_py; colormode="binary"
        # became Config(clustering="bw"). Other 1.0 defaults (optimize=1,
        # binary_threshold=128) are left alone: the input is already
        # binarized, and on the same image 1.0 and 0.6.15 traced within 11 px
        # of each other out of ~10.5k ink px (docs/evidence/P1-8/).
        # 1.0 writes relative path commands and no translate() —
        # build_px_document handles both shapes.
        vtracer.convert_file(str(bw_png_path), str(out_svg_path),
                             vtracer.Config(clustering="bw", mode="spline"))
    else:   # vtracer 0.6.x
        vtracer.convert_image_to_svg_py(
            str(bw_png_path), str(out_svg_path),
            colormode="binary", mode="spline")


# ---- document construction --------------------------------------------------

def build_px_document(traced_svg_path: str | Path, source_size_px,
                      width_mm: float | None, height_mm: float | None):
    """Traced SVG → px-user-unit document at the requested physical size.

    Exactly one of width_mm/height_mm may be None (derived from the source
    aspect ratio).  Returns (etree tree, kd) where kd converts source px →
    document px — the constant every later raster check uses to map
    document geometry back onto the source image.

    px user units (viewBox == px conversion of the physical size) keep the
    engine's correction transform at identity — svg/units.py documents the
    measured behavior behind that choice.
    """
    from cli_anything_inkstitch.svg.geometry import (
        matrix_multiply,
        parse_transform,
        transform_d,
    )
    src_w, src_h = source_size_px
    if width_mm is None and height_mm is None:
        raise ValueError("one of width_mm/height_mm is required")
    if width_mm is None:
        width_mm = height_mm * src_w / src_h
    if height_mm is None:
        height_mm = width_mm * src_h / src_w
    doc_w, doc_h = width_mm * PX_PER_MM, height_mm * PX_PER_MM
    kd = doc_h / src_h

    src = etree.parse(str(traced_svg_path))
    out = etree.Element(f"{{{SVG_NS}}}svg", nsmap={
        None: SVG_NS, "inkstitch": INKSTITCH_NS,
        "xlink": "http://www.w3.org/1999/xlink"})
    out.set("width", f"{width_mm:g}mm")
    out.set("height", f"{height_mm:g}mm")
    out.set("viewBox", f"0 0 {doc_w:.3f} {doc_h:.3f}")
    meta = etree.SubElement(out, f"{{{SVG_NS}}}metadata")
    ver = etree.SubElement(meta, "inkstitch_svg_version")
    ver.text = "3"
    n = 0
    for p in src.getroot().iter(f"{{{SVG_NS}}}path"):
        n += 1
        el = etree.SubElement(out, f"{{{SVG_NS}}}path")
        el.set("id", f"elem_{n}")
        # vtracer 0.6 writes each path's position as transform="translate(x,y)"
        # with d starting at M0,0 — compose it, or every shape lands at the
        # origin (measured: the celtic-patch trace scattered by up to 900px).
        # vtracer 1.0 writes no transform and relative commands; transform_d
        # resolves those to absolute, and a missing transform is identity.
        m = matrix_multiply((kd, 0, 0, kd, 0, 0),
                            parse_transform(p.get("transform")))
        el.set("d", transform_d(p.get("d"), m))
        el.set("fill", "#1a1a1a")
    if n == 0:
        raise ValueError(f"trace produced no paths: {traced_svg_path}")
    return etree.ElementTree(out), kd


# ---- verification: stroke → ink ---------------------------------------------

def ink_fraction(pts_doc, img, kd: float, radius: int = 3,
                 sample_step: float = 4.0) -> float:
    """Fraction of a polyline's samples that sit on (or near) source ink.

    pts_doc is in document px; kd maps document px → source px.  A genuine
    centerline scores ~1.0; a junction spur crossing blank paper scores low.
    The radius forgives centerline-vs-outline offsets of a few pixels — the
    mapping itself must NOT be assumed but derives from kd and the crop
    (guessing an offset once falsely condemned 37 real lines).
    """
    from cli_anything_inkstitch.artifact.gate import poly_length, sample_poly
    w, h = img.size
    px = img.load()
    samples = sample_poly(pts_doc, max(8, int(poly_length(pts_doc) / sample_step)))
    if not samples:
        return 0.0
    hits = 0
    for x_doc, y_doc in samples:
        cx, cy = int(x_doc / kd), int(y_doc / kd)
        if any(0 <= cx + a < w and 0 <= cy + b < h and px[cx + a, cy + b] < 128
               for a in range(-radius, radius + 1)
               for b in range(-radius, radius + 1)):
            hits += 1
    return hits / len(samples)


# ---- verification: ink → stroke ---------------------------------------------

def stroke_cover_mask(size, stroke_polys_src, width: int = 9):
    """Rasterize strokes (source-px polylines) into a coverage mask."""
    from PIL import Image, ImageDraw
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    for pts in stroke_polys_src:
        if len(pts) >= 2:
            draw.line(pts, fill=255, width=width)
    return mask


# Half-width of stroke_cover_mask's band (width 9). A component whose ink is
# thicker than this is part of a thick shape, not a thin dropped mark: the
# band can't measure its coverage, and component_centerline would cut a chord
# across it (P1-36: the 30 px eye ring of the base_2x control got a V).
RECOVER_MAX_HALF_PX = 4


def uncovered_ink_components(img, mask, min_size: int = 40,
                             max_cover: float = 0.4,
                             max_half: int | None = RECOVER_MAX_HALF_PX):
    """Connected ink components mostly missed by the stroke mask.

    These are the thin accent marks the centerline pass drops (measured:
    fill_to_stroke skipped 6 accent ticks on the rose design).  Components
    touching covered ink (junction slivers) exceed max_cover and are not
    returned. Components thicker than max_half (largest ink disk radius, px)
    are not thin marks and are not returned either (P1-36).
    """
    w, h = img.size
    ipx, mpx = img.load(), mask.load()
    ink = {(x, y) for y in range(h) for x in range(w) if ipx[x, y] < 128}
    to_bg = _ink_and_depth(img)[1] if max_half is not None else {}
    seen: set = set()
    missed = []
    for start in ink:
        if start in seen:
            continue
        comp = []
        q = deque([start])
        seen.add(start)
        while q:
            x, y = q.popleft()
            comp.append((x, y))
            for a in (-1, 0, 1):
                for b in (-1, 0, 1):
                    n = (x + a, y + b)
                    if n in ink and n not in seen:
                        seen.add(n)
                        q.append(n)
        if len(comp) < min_size:
            continue
        if max_half is not None and max(to_bg[p] for p in comp) > max_half:
            continue
        covered = sum(1 for x, y in comp if mpx[x, y] > 0)
        if covered / len(comp) < max_cover:
            missed.append(comp)
    return missed


# How far past the ink's own half-thickness a stroke may pass and still
# count as stitching that ink (source px; P1-24). A centerline lies in the
# middle of its mark, so ink is covered when the stroke comes within the
# mark's local half-thickness — the 15 px donut of
# docs/evidence/P1-8/test_image.png from its centerline, a 3 px letter stroke
# only from a line through it. A fixed reach (the 9 px coverage mask) let
# stray centerline fragments crossing 4 mm letters "cover" them. Slack
# forgives the centerline being a pixel or so off the medial axis. Tune with
# docs/evidence/P1-24/coverage_controls.py.
UNCOVERED_SLACK_PX = 1.5


def _bfs_distance(w, h, sources, passable=None):
    """8-connected multi-source BFS distance (chessboard metric, px)."""
    dist = {}
    q = deque()
    for p in sources:
        dist[p] = 0
        q.append(p)
    while q:
        x, y = q.popleft()
        d = dist[(x, y)] + 1
        for a in (-1, 0, 1):
            for b in (-1, 0, 1):
                n = (x + a, y + b)
                if n in dist or not (0 <= n[0] < w and 0 <= n[1] < h):
                    continue
                if passable is not None and n not in passable:
                    continue
                dist[n] = d
                q.append(n)
    return dist


def local_half_thickness(ink: set, to_bg: dict) -> dict:
    """Per ink pixel: radius of the largest ink disk containing it.

    to_bg[q] = distance from ink pixel q to the background; every pixel
    within to_bg[q] of q lies in a disk of that radius inside the ink, so its
    local half-thickness is at least to_bg[q]. Takes the max over all disks.
    """
    out = {p: 0 for p in ink}
    for (qx, qy), r in sorted(((q, to_bg[q]) for q in ink), key=lambda t: t[1]):
        for a in range(-r + 1, r):
            for b in range(-r + 1, r):
                p = (qx + a, qy + b)
                if p in out and out[p] < r:
                    out[p] = r
    return out


def register_strokes(line_px: list, to_bg: dict, search: int | None = None) -> tuple[int, int]:
    """Offset (dx, dy) that puts stroke pixels deepest inside the ink.

    Centerlines belong on the ink's medial axis, where the distance to the
    background peaks; the sum of to_bg over the stroke's pixels is largest
    there. digitize-lineart's step-5 alignment matches the strokes' bbox to
    the ink's bbox, which puts centerlines half a line width outside the
    medial axis (P1-24: 2 px up-left on docs/evidence/P1-8/test_image.png),
    so coverage must not assume the registration either. The search reaches
    as far as the thickest ink's half-width (the largest possible misplacement
    of a centerline that still lies on its mark), at least 4 px.
    """
    if search is None:
        search = max(4, max(to_bg.values(), default=0))
    best, best_off = -1, (0, 0)
    for dx in range(-search, search + 1):
        for dy in range(-search, search + 1):
            score = sum(to_bg.get((x + dx, y + dy), 0) for x, y in line_px)
            if score > best:
                best, best_off = score, (dx, dy)
    return best_off


def _ink_and_depth(img):
    """(ink pixel set, distance of each pixel to the background) in source px."""
    w, h = img.size
    ipx = img.load()
    ink = {(x, y) for y in range(h) for x in range(w) if ipx[x, y] < 128}
    background = [(x, y) for y in range(h) for x in range(w) if (x, y) not in ink]
    return ink, _bfs_distance(w, h, background)


def _line_pixels(size, polys_src):
    """Pixels a 1 px rasterization of the polylines touches."""
    from PIL import Image, ImageDraw
    w, h = size
    lines = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(lines)
    for pts in polys_src:
        if len(pts) >= 2:
            draw.line(pts, fill=255, width=1)
    lpx = lines.load()
    return [(x, y) for y in range(h) for x in range(w) if lpx[x, y]]


def stroke_offset(img, stroke_polys_src) -> tuple[int, int]:
    """Measured (dx, dy), source px, that puts the strokes on the ink's medial axis.

    digitize-lineart's step 5 used to match the strokes' bbox to the ink's
    bbox. A centerline lies half a line width inside its ink, so that moved
    the whole design up-left by half the outermost line's width (P1-35:
    ~3 px at 4.5 px/mm, ~7 px at 8.8 px/mm, where real outlines then scored
    as spurs and were deleted). Registering on the distance field measures
    the offset instead of assuming the bboxes coincide.
    """
    _ink, to_bg = _ink_and_depth(img)
    return register_strokes(_line_pixels(img.size, stroke_polys_src), to_bg)


# Uncovered pixels this close form one patch: stray centerline fragments
# crossing a letter cut its leftover ink into pieces that together are the
# letter (P1-24 controls: 6–37 px pieces of a 4 mm "Ruky" at 4.5 px/mm).
UNCOVERED_GROUP_GAP_MM = 0.6
# Smallest patch reported. On the P1-24 controls every uncovered patch
# outside the text is < 0.6 mm2 (corners the centerline cuts), the text's
# patches 1.3–3.4 mm2. In mm, not px, so it means the same at any scan
# resolution.
UNCOVERED_MIN_MM2 = 1.0
# A patch is a dropped mark only if it reaches farther past stitched ink
# than this many times its own half-thickness, i.e. more than a full line
# width. A centerline rounds corners and stops short of butt ends, leaving
# nubs hanging off covered ink; those never reach past one line width
# (measured: depth 2 px at half-thickness 2-4 px on the square/diagonal
# corner at 50, 80 and 100 mm, where the 100 mm nub is 4 mm2 and passes
# any area test). Dropped letters and lines reach 3.5x and more (7-11 px at
# half-thickness 1-2 for the P1-24 text; 189 px for a lost ellipse). A
# patch touching no stitched ink at all always qualifies.
# docs/evidence/P1-24/coverage_controls.txt prints both per patch.
UNCOVERED_MIN_DEPTH_RATIO = 2.0


def _judge_ink(img, stroke_polys_src, slack=UNCOVERED_SLACK_PX, registered_polys_src=()):
    """(ink, uncovered ink, local half-thickness, registration offset).

    An ink pixel is covered when a stroke (registered onto the medial axis)
    passes within the mark's local half-thickness + slack.
    """
    w, h = img.size
    ink, to_bg = _ink_and_depth(img)
    line_px = _line_pixels(img.size, stroke_polys_src)
    dx, dy = register_strokes(line_px, to_bg)
    on_line = [(x + dx, y + dy) for x, y in line_px
               if 0 <= x + dx < w and 0 <= y + dy < h]
    if registered_polys_src:
        on_line += _line_pixels(img.size, registered_polys_src)
    to_line = _bfs_distance(w, h, on_line)
    half = local_half_thickness(ink, to_bg)
    left = {p for p in ink if to_line.get(p, 10 ** 9) > half[p] + slack}
    return ink, left, half, (dx, dy)


def uncovered_ink(img, stroke_polys_src, px_per_mm: float,
                  slack: float = UNCOVERED_SLACK_PX,
                  min_mm2: float = UNCOVERED_MIN_MM2, registered_polys_src=(),
                  gap_mm: float = UNCOVERED_GROUP_GAP_MM,
                  min_depth_ratio: float = UNCOVERED_MIN_DEPTH_RATIO):
    """Ink no stroke stitches: (groups of >= min_size pixels, registration offset).

    uncovered_ink_components judges whole ink components against a fixed
    9 px mask, so a mark merged into a covered shape — text touching a
    triangle's edge — hides in that shape's coverage (P1-24: R, k, y of
    "Ruky" dropped with gate_ok true). Here each ink PIXEL is judged: covered
    when a stroke (registered onto the ink, register_strokes) passes within
    its local half-thickness + slack. `registered_polys_src` are strokes
    already in source px (recovered marks, drawn from the raster itself):
    they count as coverage but take no offset. Patches are kept when at
    least min_mm2 and reaching past stitched ink by more than
    min_depth_ratio x their half-thickness (UNCOVERED_MIN_DEPTH_RATIO).
    """
    gap = max(1, round(gap_mm * px_per_mm))
    min_size = max(1, min_mm2 * px_per_mm ** 2)
    w, h = img.size
    ink, left, half, (dx, dy) = _judge_ink(img, stroke_polys_src, slack, registered_polys_src)
    # how far each leftover pixel lies from stitched ink, through the ink
    covered = [p for p in ink if p not in left]
    depth = _bfs_distance(w, h, covered, passable=ink) if min_depth_ratio > 0 else {}
    seen: set = set()
    out = []
    for start in sorted(left):
        if start in seen:
            continue
        comp = []
        q = deque([start])
        seen.add(start)
        while q:
            x, y = q.popleft()
            comp.append((x, y))
            for a in range(-gap, gap + 1):
                for b in range(-gap, gap + 1):
                    n = (x + a, y + b)
                    if n in left and n not in seen:
                        seen.add(n)
                        q.append(n)
        if len(comp) < min_size:
            continue
        if min_depth_ratio > 0:
            reach = max(depth.get(p, 10 ** 9) for p in comp)
            if reach < min_depth_ratio * max(half[p] for p in comp):
                continue
        out.append(comp)
    return out, (dx, dy)


def component_centerline(comp, simplify_step: int = 6):
    """Polyline through a thin pixel component: BFS farthest-pair walk.

    Two BFS passes find the component's diameter endpoints; walking back
    down the distance field yields a single path through the mark.  Only
    meaningful for thin, elongated components (accent ticks) — a blob
    returns an arbitrary chord.
    """
    pix = set(comp)

    def bfs(src):
        dist = {src: 0}
        q = deque([src])
        far = src
        while q:
            x, y = q.popleft()
            for a in (-1, 0, 1):
                for b in (-1, 0, 1):
                    n = (x + a, y + b)
                    if n in pix and n not in dist:
                        dist[n] = dist[(x, y)] + 1
                        if dist[n] > dist[far]:
                            far = n
                        q.append(n)
        return far, dist

    e1, _ = bfs(next(iter(pix)))
    e2, dist = bfs(e1)
    path = [e2]
    cur = e2
    while dist[cur] > 0:
        cur = min(
            ((cur[0] + a, cur[1] + b) for a in (-1, 0, 1) for b in (-1, 0, 1)
             if (cur[0] + a, cur[1] + b) in dist),
            key=lambda n: dist[n])
        path.append(cur)
    simplified = path[::simplify_step]
    if simplified[-1] != path[-1]:
        simplified.append(path[-1])
    return simplified


# ---- visual verification artifact -------------------------------------------

def overlay_png(img, kept_src=(), suspects_src=(), added_src=(),
                out_path: str | Path | None = None, uncovered_src=()):
    """Render strokes over the source: green kept, red suspect, blue added,
    magenta ink that no stroke reaches (uncovered_ink).

    This is the look-before-you-delete artifact — the deletion decision must
    be verifiable against the drawing, not just a score.
    """
    from PIL import ImageDraw
    vis = img.convert("RGB")
    draw = ImageDraw.Draw(vis)
    for comp in uncovered_src:
        for xy in comp:
            vis.putpixel(xy, (230, 0, 200))
    for pts in kept_src:
        if len(pts) >= 2:
            draw.line(pts, fill=(0, 200, 0), width=1)
    for pts in suspects_src:
        if len(pts) >= 2:
            draw.line(pts, fill=(255, 0, 0), width=3)
    for pts in added_src:
        if len(pts) >= 2:
            draw.line(pts, fill=(0, 90, 255), width=2)
    if out_path:
        vis.save(str(out_path))
    return vis
