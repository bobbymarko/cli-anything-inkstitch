"""Color raster import: PNG/JPG -> color-reduced, traced, px-unit SVG.

Pure logic for `document import-image` (roadmap P5-1).  Stages, each with
the reason it exists:

1. flatten alpha onto white and remember which pixels were transparent
   (a transparent background is the clearest background signal there is);
2. median-filter, then cluster to at most N colors (weighted k-means in
   Lab, no dithering) -- JPG noise and dithering both turn one flat region
   into confetti;
3. fold slivers (fold_slivers) -- anti-aliased edges otherwise become a
   thin ring of an in-between color around every shape, which would trace
   as a hairline outline layer nobody drew;
4. fold colors covering less than ``min_color_frac`` of the image into
   their nearest surviving color;
5. pick the background (transparent pixels, else the most common border
   color) and drop it -- fabric shows there, nothing gets stitched;
6. order the remaining colors by area, largest first (stitch order:
   big areas underneath, details on top), and let each layer run
   ``overlap_px`` under the layers stitched after it, so fabric pull
   cannot open a gap at the seam;
7. merge regions too small or too thin to stitch into their surroundings
   (merge_specks, P5-3: the engine's own Small Fill area, the narrowest
   satin's width) -- specks dropped, pinholes closed;
8. trace each color's regions as sub-pixel iso-lines of the blurred mask
   (iso_contours, marching squares: no pixel staircase), refit the
   outlines within FIT_TOL_MM into curves and lines
   (simplify_d), and place the paths in a px-user-unit document, one group
   per color, fill = the layer's color.

Every layer is traced from its own mask, so adjacent layers share the
same pixel boundary instead of each guessing at it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from lxml import etree

from cli_anything_inkstitch.svg.curvefit import FIT_TOL_MM
from cli_anything_inkstitch.trace.lineart import (
    INKSTITCH_NS,
    PX_PER_MM,
    SVG_NS,
)

_SEG = re.compile(r"[LCQSTAHVlcqstahv]")
ALPHA_TRANSPARENT = 128     # alpha below this counts as "no art here"
MIX_MAX_FRAC = 0.05         # edge_mixtures: a blend cluster is small...
MIX_NEAR_PX = 3             # ...and lies within this of both its end colors
MIX_EDGE_SHARE = 0.6        # ...for at least this share of its pixels
MIX_SEG_DE = 25.0           # ...and is within this (CIE76) of their blend
# Specks (P5-3).  The engine calls a fill under 20 px^2 a "Small Fill": it
# cannot fill it and sews a running stitch round its outline instead
# (lib/elements/fill_stitch.py validation_warnings, SmallShapeWarning,
# ``self.shape.area < 20`` in px user units) -> 20 * (25.4/96)^2 mm^2.
SPECK_AREA_MM2 = 20 * (25.4 / 96) ** 2      # 1.40 mm^2
# A region thinner than the narrowest satin the gate accepts
# (artifact/gate.py SATIN_MIN_WIDTH_MM) can't be sewn as a fill either.
SPECK_WIDTH_MM = 0.5
# Node simplification: refit within svg/curvefit.py FIT_TOL_MM (0.05 mm):
# with the engine's own flattening that stays under the 0.1 mm DST step, so
# no stitch moves by a step the machine file can represent.  0.1 mm cut
# more nodes (badge 1200 -> 382 vs 474) but visibly bowed straight edges.
SIMPLIFY_MM = FIT_TOL_MM
# ...but no tighter than this many source pixels.  A raster places an edge
# only to within about half a pixel: a straight 43-degree slope comes out
# of the mask with a one-pixel kink every ~17 px, and a fit at 0.4 px kept
# each kink as a visible tick (and the engine's underlay rows broke up on
# them).  0.6 px straightened them, 0.75 px leaves a margin; 0.8 px cut
# the summit logo to 151 anchors with 99.8 % pixel agreement.
QUANT_PX = 0.75
SMOOTH_PX = 1.0             # trace_layers: Gaussian blur (source px) before tracing
SLIVER_OPEN_PX = 3          # opening size: removes slivers <= 2 px wide (stage 3)
MIN_COLOR_FRAC = 0.0         # stage 4 (off: merge_specks judges size physically)
MERGE_DELTA_E = 12.0        # CIE76; ~2 is "just noticeable", JPG whites sit < 5


@dataclass
class ColorLayer:
    rgb: tuple
    pixels: int                       # pixel count before overlap growth
    paths: list = field(default_factory=list)   # (d, transform) in source px

    @property
    def hex(self) -> str:
        return "#{:02x}{:02x}{:02x}".format(*self.rgb)


@dataclass
class ImportResult:
    size: tuple                        # source (w, h) px
    background: tuple | None           # rgb dropped as background
    layers: list                       # ColorLayer, stitch order
    index: object = None               # PIL "L" image of palette indices
    palette: list = field(default_factory=list)   # index -> rgb
    specks: list = field(default_factory=list)    # merged regions (P5-3)
    nodes: dict = field(default_factory=dict)     # anchors before/after simplify


# ---- raster -> palette indices ----------------------------------------------

def load_flat(image_path):
    """Open an image; return (RGB image on white, transparency mask or None)."""
    from PIL import Image
    img = Image.open(str(image_path))
    img.load()
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        alpha = rgba.getchannel("A")
        flat = Image.new("RGB", rgba.size, (255, 255, 255))
        flat.paste(rgba, mask=alpha)
        clear = alpha.point(lambda a: 255 if a < ALPHA_TRANSPARENT else 0)
        if clear.getbbox() is None:
            clear = None
        return flat, clear
    return img.convert("RGB"), None


def srgb_to_lab(rgb):
    """(..., 3) uint8/float sRGB -> CIE Lab (D65), float64."""
    import numpy as np
    c = np.asarray(rgb, dtype=np.float64) / 255.0
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    m = np.array([[0.4124564, 0.3575761, 0.1804375],
                  [0.2126729, 0.7151522, 0.0721750],
                  [0.0193339, 0.1191920, 0.9503041]])
    xyz = c @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 216 / 24389, np.cbrt(xyz), (24389 / 27 * xyz + 16) / 116)
    return np.stack([116 * f[..., 1] - 16,
                     500 * (f[..., 0] - f[..., 1]),
                     200 * (f[..., 1] - f[..., 2])], axis=-1)


def kmeans_colors(lab, counts, k, iters=30, seed=0):
    """Weighted k-means (k-means++ init) over unique colors. Returns centers."""
    import numpy as np
    rng = np.random.default_rng(seed)
    w = counts / counts.sum()
    centers = [lab[int(np.argmax(counts))]]        # most common color first
    for _ in range(1, min(k, len(lab))):
        d2 = np.min(((lab[:, None, :] - np.array(centers)[None]) ** 2).sum(-1), 1)
        p = d2 * w
        if p.sum() <= 0:
            break
        centers.append(lab[rng.choice(len(lab), p=p / p.sum())])
    centers = np.array(centers)
    for _ in range(iters):
        lbl = np.argmin(((lab[:, None, :] - centers[None]) ** 2).sum(-1), 1)
        new = np.array([np.average(lab[lbl == j], axis=0, weights=counts[lbl == j])
                        if np.any(lbl == j) else centers[j]
                        for j in range(len(centers))])
        if np.allclose(new, centers, atol=0.01):
            break
        centers = new
    return centers


def reduce_colors(rgb, colors: int, min_color_frac: float = MIN_COLOR_FRAC,
                  clear=None, merge_delta_e: float = MERGE_DELTA_E):
    """Quantize to <= colors flat regions. Returns (index "L" image, palette).

    Clustering is weighted k-means in Lab, so "same color to the eye" is
    what gets merged (median cut in RGB split a JPG's white into four
    near-identical whites and folded a blue box into a red ring).
    Centers closer than merge_delta_e (CIE76) are merged afterwards.

    ``clear`` (transparency mask) pixels are excluded from the fit and come
    back as their own index -- the last palette entry, with rgb None -- so
    the background pick can see them.
    """
    import numpy as np
    from PIL import Image, ImageFilter
    if colors < 1:
        raise ValueError("colors must be >= 1")
    smooth = rgb.filter(ImageFilter.MedianFilter(3))
    arr = np.asarray(smooth, dtype=np.uint8).reshape(-1, 3)
    clr = (np.asarray(clear).reshape(-1) > 0) if clear is not None else None
    fit = arr[~clr] if clr is not None else arr
    if len(fit) == 0:
        raise ValueError("image is fully transparent")
    uniq, inv_counts = np.unique(fit, axis=0, return_counts=True)
    lab_u = srgb_to_lab(uniq)
    centers = kmeans_colors(lab_u, inv_counts.astype(np.float64), colors)
    # merge centers the eye can't tell apart
    merged = []
    for c in centers:
        if all(np.linalg.norm(c - m) >= merge_delta_e for m in merged):
            merged.append(c)
    centers = np.array(merged)

    def assign(lab_px, cs):
        return np.argmin(((lab_px[:, None, :] - cs[None]) ** 2).sum(-1), 1)

    # assign every distinct color once, then map pixels through it
    all_u, all_inv = np.unique(arr, axis=0, return_inverse=True)
    lbl = assign(srgb_to_lab(all_u), centers)[all_inv.reshape(-1)]

    w, h = rgb.size
    kc = None
    if clr is not None:
        # transparency is a "color" for the blend and sliver tests: a
        # half-transparent red edge, flattened onto white, is a pink blend
        # of red and nothing (measured: a pink layer round a red ring on a
        # transparent PNG).  Its stand-in is the color alpha was flattened
        # onto; it never becomes a palette entry with rgb.
        kc = len(centers)
        centers = np.vstack([centers, srgb_to_lab(np.array([[255, 255, 255]],
                                                           dtype=np.uint8))])
        lbl = np.where(clr, kc, lbl)
    lab_px = None
    for _ in range(len(centers)):
        # one at a time, smallest first: folding one blend can expose the
        # next (a JPG badge's off-navy band only qualified once the
        # off-yellow band beside it had joined the yellow)
        mixes = [m for m in edge_mixtures(lbl.reshape(h, w), centers)
                 if m[0] != kc]
        if not mixes:
            break
        counts_now = np.bincount(lbl, minlength=len(centers))
        c, a, b = min(mixes, key=lambda t: counts_now[t[0]])
        # each blend pixel goes to whichever end color it is closer to
        if lab_px is None:
            lab_px = srgb_to_lab(arr)
        sel = lbl == c
        da = ((lab_px[sel] - centers[a]) ** 2).sum(-1)
        db = ((lab_px[sel] - centers[b]) ** 2).sum(-1)
        lbl[sel] = np.where(da <= db, a, b)
    lbl = fold_slivers(lbl.reshape(h, w), len(centers)).reshape(-1)
    if kc is not None:
        clr = lbl == kc
        centers = centers[:kc]
        lbl = np.where(clr, 0, lbl)       # placeholder; restored below

    counted = lbl[~clr] if clr is not None else lbl
    counts = np.bincount(counted, minlength=len(centers))
    keep = [i for i in range(len(centers))
            if counts[i] / max(1, counts.sum()) >= min_color_frac]
    if not keep:
        keep = [int(np.argmax(counts))]
    remap = np.array([keep.index(i) if i in keep else
                      int(np.argmin([np.linalg.norm(centers[i] - centers[j])
                                     for j in keep]))
                      for i in range(len(centers))])
    lbl = remap[lbl]
    # palette rgb = mean source color of each region (not the Lab center,
    # which would need a lossy round trip)
    palette = []
    for k in range(len(keep)):
        sel = (lbl == k) if clr is None else ((lbl == k) & ~clr)
        mean = arr[sel].mean(axis=0) if sel.any() else np.zeros(3)
        palette.append(tuple(round(v) for v in mean))
    if clr is not None:
        lbl = np.where(clr, len(palette), lbl)
        palette.append(None)
    index = Image.fromarray(lbl.reshape(h, w).astype(np.uint8), "L")
    return index, palette


def edge_mixtures(lbl, centers, max_frac: float = MIX_MAX_FRAC,
                  near_px: int = MIX_NEAR_PX,
                  edge_share: float = MIX_EDGE_SHARE):
    """Clusters that are only the blend at the boundary of two others.

    A soft or JPG-ringing edge between navy and yellow leaves a band of
    off-navy that k-means happily gives its own cluster (measured on a JPG
    badge: 20 specks of #3d4d50 round the letters, traced as their own
    color layer).  Such a cluster (c) is (1) small, (2) found almost only
    where two bigger clusters a and b meet -- most of its pixels have
    both an a and a b pixel within near_px -- and (3) in Lab within
    MIX_SEG_DE of the segment from a to b (a blend of the two plus
    noise).  Test (2) spares a real in-between color, an orange between
    red and yellow say, whose interior touches neither; test (3) spares
    a real thin outline, a black rule between yellow and white, whose
    color is nowhere near their blend.
    Returns [(c, a, b)].
    """
    import numpy as np
    from PIL import Image, ImageFilter
    k = len(centers)
    counts = np.bincount(lbl.reshape(-1), minlength=k)
    total = counts.sum()
    near = {}

    def near_mask(i):
        if i not in near:
            m = Image.fromarray(((lbl == i) * 255).astype(np.uint8), "L")
            near[i] = np.asarray(m.filter(
                ImageFilter.MaxFilter(2 * near_px + 1))) > 0
        return near[i]

    out = []
    for c in range(k):
        if counts[c] == 0 or counts[c] / total > max_frac:
            continue
        mine = lbl == c
        # the two bigger colors most often found next to c
        around = sorted((i for i in range(k)
                         if i != c and counts[i] > counts[c]),
                        key=lambda i: -near_mask(i)[mine].sum())[:2]
        if len(around) < 2:
            continue
        a, b = around
        if (near_mask(a) & near_mask(b))[mine].mean() < edge_share:
            continue
        ab = centers[b] - centers[a]
        t = min(1.0, max(0.0, float(np.dot(centers[c] - centers[a], ab)
                                    / np.dot(ab, ab))))
        if np.linalg.norm(centers[a] + t * ab - centers[c]) < MIX_SEG_DE:
            out.append((c, a, b))
    return out


def fold_slivers(lbl, k, size: int = SLIVER_OPEN_PX):
    """Reassign pixels that vanish under a size x size opening of their color.

    Anti-aliased edges cluster into a 1-2 px ring of an in-between color
    around shapes (measured on a JPG logo: a pink fringe of 850 px round a
    red ring, a navy one round a blue box), which would trace as hairline
    layers nobody drew.  A morphological opening removes exactly the parts
    of a region thinner than ``size``; those pixels take the color most of
    their surviving neighbours have -- but only where two other colors are
    within reach, i.e. the sliver is a seam between colors, not the tip
    of a shape.  A mode filter did the same job but
    rounded every convex corner (a 5x5 mode filter visibly rounded a
    rectangle's corners), and the opening keeps square corners square.
    """
    import numpy as np
    from PIL import Image, ImageFilter
    survive = np.zeros(lbl.shape, dtype=bool)
    near = np.zeros(lbl.shape, dtype=np.int32)
    for c in range(k):
        m = Image.fromarray(((lbl == c) * 255).astype(np.uint8), "L")
        o = m.filter(ImageFilter.MinFilter(size)).filter(ImageFilter.MaxFilter(size))
        survive |= np.asarray(o) > 0
        near += np.asarray(m.filter(ImageFilter.MaxFilter(2 * size - 1))) > 0
    # Only a sliver that sits between two OTHER colors is a blend.  A star
    # tip or a thin real line touches one other color only and keeps its
    # pixels (folding them blunted a star's tips by ~3 px).
    survive |= near < 3
    if survive.all() or not survive.any():
        return lbl
    out = lbl.copy()
    todo = ~survive
    for radius in range(1, 50):
        if not todo.any():
            break
        votes = np.zeros((k,) + lbl.shape, dtype=np.float32)
        for c in range(k):
            m = Image.fromarray((((out == c) & ~todo) * 255).astype(np.uint8), "L")
            votes[c] = np.asarray(m.filter(ImageFilter.BoxBlur(radius)),
                                  dtype=np.float32)
        best = votes.argmax(0)
        has = votes.max(0) > 0
        fix = todo & has
        out[fix] = best[fix]
        todo &= ~has
    return out


def _dist2(a, b):
    return sum((x - y) ** 2 for x, y in zip(a, b))


def pick_background(index, palette):
    """Palette index of the background, or None.

    Transparent pixels win outright; otherwise the most common color on
    the 1 px border, provided it covers at least half the border (a logo
    that bleeds off the edge has no background to drop).
    """
    if palette and palette[-1] is None:
        return len(palette) - 1
    w, h = index.size
    px = index.load()
    border = ([px[x, 0] for x in range(w)] + [px[x, h - 1] for x in range(w)]
              + [px[0, y] for y in range(h)] + [px[w - 1, y] for y in range(h)])
    best = max(set(border), key=border.count)
    return best if border.count(best) * 2 >= len(border) else None


def layer_masks(index, palette, background, overlap_px: int = 0, first=()):
    """[(palette idx, pixel count, mask "1"-ish L image)] in stitch order.

    The palette indexes in `first` lead, in that order; the rest follow,
    largest area first.  A raster can't say which shape lies behind which
    (the sun behind the mountain), and the colour sewn later covers the
    seam, so the shape that should look in front has to sew last.  With
    overlap_px > 0 each mask also claims the
    pixels of LATER layers within overlap_px of itself (they are stitched
    on top, so the underlap stays hidden and the seam can't open).
    """
    from PIL import ImageChops, ImageFilter
    hist = index.histogram()
    order = sorted((i for i in range(len(palette))
                    if i != background and hist[i] > 0),
                   key=lambda i: -hist[i])
    lead = [i for i in dict.fromkeys(first) if i in order]
    order = lead + [i for i in order if i not in lead]
    masks = {i: index.point(lambda v, i=i: 255 if v == i else 0) for i in order}
    out = []
    for n, i in enumerate(order):
        m = masks[i]
        if overlap_px > 0 and n + 1 < len(order):
            later = masks[order[n + 1]]
            for j in order[n + 2:]:
                later = ImageChops.lighter(later, masks[j])
            grown = m.filter(ImageFilter.MaxFilter(2 * overlap_px + 1))
            m = ImageChops.lighter(m, ImageChops.multiply(grown, later))
        out.append((i, hist[i], m))
    return out


# ---- specks (P5-3) -------------------------------------------------------------

def merge_specks(index, palette, min_area_px: float, min_width_px: float):
    """Merge regions too small or too thin to stitch into their surroundings.

    A region is one connected (8-way) patch of one color -- background and
    transparency included, so a speck-sized hole in a fill is closed and a
    speck of fill on bare fabric is dropped.  It is a speck when its area is
    under min_area_px, or when nothing of it survives an opening of
    min_width_px (it is thin everywhere: a hairline, a JPEG halo).  A speck
    takes the color most of its border pixels have.  Smallest first, so a
    speck inside a speck resolves the way the eye reads it.

    Returns (new index image, [{"color", "area_px", "bbox_px", "reason"}]).
    """
    import numpy as np
    from PIL import Image, ImageFilter
    from scipy import ndimage

    lbl = np.asarray(index).astype(np.int32).copy()
    k = len(palette)
    size = max(1, 2 * round((min_width_px - 1) / 2) + 1)
    found = []
    eight = np.ones((3, 3), dtype=bool)
    for _pass in range(4):
        cands = []
        for c in range(k):
            comp, n = ndimage.label(lbl == c, structure=eight)
            if n == 0:
                continue
            areas = np.bincount(comp.ravel())[1:]
            if size > 1:
                m = Image.fromarray(((lbl == c) * 255).astype(np.uint8), "L")
                opened = np.asarray(m.filter(ImageFilter.MinFilter(size))
                                    .filter(ImageFilter.MaxFilter(size))) > 0
                keeps = np.bincount(comp[opened].ravel(), minlength=n + 1)[1:]
            else:
                keeps = areas
            objs = ndimage.find_objects(comp)
            for j in range(n):
                small = areas[j] < min_area_px
                thin = keeps[j] == 0
                if (small or thin) and objs[j] is not None:
                    ys, xs = objs[j]
                    # work in the region's bbox + 1 px: a whole-image mask
                    # per speck made a speckled photo quadratic
                    sl = (slice(max(0, ys.start - 1), ys.stop + 1),
                          slice(max(0, xs.start - 1), xs.stop + 1))
                    cands.append((int(areas[j]), c, sl, comp[sl] == j + 1,
                                  "area" if small else "width"))
        if not cands:
            break
        changed = False
        for area, c, sl, mine, why in sorted(cands, key=lambda t: t[0]):
            win = lbl[sl]
            mine = mine & (win == c)
            if not mine.any():
                continue
            ring = ndimage.binary_dilation(mine, structure=eight) & ~mine
            around = win[ring]
            around = around[around != c]
            if around.size == 0:
                continue            # nothing else touches it (whole image)
            new = int(np.bincount(around).argmax())
            ys, xs = np.nonzero(mine)
            win[mine] = new
            changed = True
            y0, x0 = sl[0].start, sl[1].start
            found.append({"color": palette[c], "into": palette[new],
                          "area_px": area, "reason": why,
                          "bbox_px": [x0 + int(xs.min()), y0 + int(ys.min()),
                                      x0 + int(xs.max()) + 1,
                                      y0 + int(ys.max()) + 1]})
        if not changed:
            break
    return Image.fromarray(lbl.astype(np.uint8), "L"), found


# ---- node simplification (P5-3) ------------------------------------------------

def simplify_d(d: str, tol: float, min_ring_pts: int = 3):
    """Refit every sub-path of an absolute d within tol. (new d, before, after).

    Anchors are counted the way an editor shows them: one per segment end
    plus the sub-path start.  svg/curvefit.fit_polyline keeps corners as
    corners and bounds the error both ways (curve to polyline and back).
    """
    from cli_anything_inkstitch.artifact.design_model import split_subpaths
    from cli_anything_inkstitch.artifact.gate import flatten_path
    from cli_anything_inkstitch.svg.curvefit import fit_polyline_d
    out, before, after = [], 0, 0
    for sub in split_subpaths(d):
        before += 1 + len(_SEG.findall(sub))
        pts = flatten_path(sub, per_curve=8)
        if len(pts) < min_ring_pts:
            continue
        fitted, nodes = fit_polyline_d(pts, tol, closed=True)
        out.append(fitted)
        after += nodes
    return " ".join(out), before, after


# ---- tracing + document -------------------------------------------------------

def trace_layers(index, palette, background, overlap_px=0, workdir=None,
                 smooth_px: float = SMOOTH_PX, first=()):
    """Trace every non-background color. Returns ImportResult.

    Each connected region of a layer's mask is blurred by smooth_px and its
    0.5 iso-line taken with marching squares (iso_contours): sub-pixel
    outlines with no pixel staircase.  vtracer did this stage first, and
    on edges near 45 degrees it kept short runs of the staircase as
    "corners": 1-2 px notches every few px along a slope (visible at 4x),
    and the engine's 45-degree underlay rows, running nearly parallel to
    such a slope, broke into 0.18 mm stitches -- 13 in a row, a needle
    hammering one spot (P5-4 cap logo; the vector original had none).
    The outlines are dense polylines; build_document's refit turns them
    into curves and straight lines.
    """
    import numpy as np
    from PIL import Image, ImageFilter
    from scipy import ndimage
    pad = 2 + int(np.ceil(3 * smooth_px))
    eight = np.ones((3, 3), dtype=bool)
    layers = []
    for i, count, mask in layer_masks(index, palette, background, overlap_px, first):
        m = np.asarray(mask) > 127
        comp, _n = ndimage.label(m, structure=eight)
        paths = []
        for k, sl in enumerate(ndimage.find_objects(comp), start=1):
            if sl is None:
                continue
            y0, x0 = sl[0].start, sl[1].start
            sub = (comp[sl] == k).astype(np.uint8) * 255
            sub = np.pad(sub, pad)
            img = Image.fromarray(sub, "L")
            if smooth_px > 0:
                img = img.filter(ImageFilter.GaussianBlur(smooth_px))
            f = np.asarray(img, dtype=np.float64) / 255.0
            ox, oy = x0 - pad, y0 - pad
            rings = [[(x + ox, y + oy) for x, y in r] for r in iso_contours(f)]
            if smooth_px > 0:
                rings = [sharpen_corners(r, scale=smooth_px) for r in rings]
            for shell, holes in nest_rings(rings):
                paths.append((_rings_d([shell] + holes), None))
        layers.append(ColorLayer(rgb=palette[i], pixels=count, paths=paths))
    bg = palette[background] if background is not None else None
    return ImportResult(size=index.size, background=bg, layers=layers,
                        index=index, palette=palette)


CORNER_WINDOW_PX = 3.0    # direction measured this far either side of a vertex
CORNER_TURN_DEG = 40.0    # windowed turn above this is inside a rounded corner
CORNER_RUN_PX = 4.0       # straight run each side fitted to find the true corner
CORNER_MAX_MOVE_PX = 2.5  # never move the outline further than this


def sharpen_corners(ring, scale: float = 1.0):
    """Put back the corners the blur rounded (P5-4 review: the Ms).

    The blur that removes the pixel staircase also rounds every corner over
    about a blur radius, and the refit then turns each corner into a curve
    that runs several px down the edge.  The satin planner cuts letters into
    columns at their corners, so a rounded corner moved the cut and left an
    M's diagonal fanning into its stem.  Where the direction turns by more
    than CORNER_TURN_DEG across +-CORNER_WINDOW_PX (a cluster of such
    vertices is one rounded corner), the cluster is replaced by the
    intersection of lines fitted to the CORNER_RUN_PX of outline either
    side, unless that would move it more than CORNER_MAX_MOVE_PX.  A curve
    gentler than the window (a circle over ~4 px radius) has no cluster,
    and a ring that turns everywhere (a dot) is left alone.  Lengths scale
    with the blur radius.  ring: closed, dense (about a vertex per px).
    """
    import numpy as np
    window, run, max_move = (CORNER_WINDOW_PX * max(1.0, scale), CORNER_RUN_PX * max(1.0, scale),
                             CORNER_MAX_MOVE_PX * max(1.0, scale))
    p = np.asarray(ring, dtype=float)
    n = len(p)
    if n < 12:
        return ring
    seg = np.linalg.norm(np.roll(p, -1, 0) - p, axis=1)
    cum = np.concatenate([[0.0], np.cumsum(seg)])
    total = cum[-1]

    def at(s):
        s %= total
        i = min(int(np.searchsorted(cum, s, "right")) - 1, n - 1)
        t = (s - cum[i]) / seg[i] if seg[i] else 0.0
        return p[i] + t * (p[(i + 1) % n] - p[i])

    def line(pts):
        q = np.asarray(pts)
        c = q.mean(0)
        return c, np.linalg.svd(q - c)[2][0]

    hot = np.zeros(n, dtype=bool)
    for i in range(n):
        u, v = p[i] - at(cum[i] - window), at(cum[i] + window) - p[i]
        nu, nv = np.linalg.norm(u), np.linalg.norm(v)
        if nu and nv:
            hot[i] = np.degrees(np.arccos(np.clip(u @ v / nu / nv, -1, 1))) > CORNER_TURN_DEG
    if not hot.any() or hot.all():
        return ring
    start = int(np.argmin(hot))                 # a cold vertex: clusters don't wrap
    clusters, cur = [], []
    for i in [(start + k) % n for k in range(n)]:
        if hot[i]:
            cur.append(i)
        elif cur:
            clusters.append(cur)
            cur = []
    if cur:
        clusters.append(cur)
    corner_at, drop = {}, set()
    for cl in clusters:
        sa, sb = cum[cl[0]], cum[cl[-1]]
        c1, d1 = line([at(sa - run + k * run / 8) for k in range(9)])
        c2, d2 = line([at(sb + k * run / 8) for k in range(9)])
        m = np.array([d1, -d2]).T
        if abs(np.linalg.det(m)) < 1e-9:
            continue
        q = c1 + np.linalg.solve(m, c2 - c1)[0] * d1
        if np.linalg.norm(q - p[cl[len(cl) // 2]]) > max_move:
            continue
        corner_at[cl[0]] = (float(q[0]), float(q[1]))
        drop.update(cl)
    if not corner_at:
        return ring
    return [corner_at[i] if i in corner_at else tuple(p[i]) for i in range(n)
            if i in corner_at or i not in drop]


def _signed_area(r) -> float:
    return 0.5 * sum(x0 * y1 - x1 * y0
                     for (x0, y0), (x1, y1) in zip(r, r[1:] + r[:1]))


def _rings_d(rings) -> str:
    """Shell first, holes wound the other way: a renderer using the SVG
    default nonzero rule (Inkscape, the editor) then shows the holes too.
    The engine doesn't care (biggest sub-path = shell, rest = holes)."""
    want = 1.0
    out = []
    for n, r in enumerate(rings):
        sign = want if n == 0 else -want
        out.append(r if _signed_area(r) * sign > 0 else r[::-1])
    rings = out
    return " ".join("M" + " L".join(f"{x:.3f},{y:.3f}" for x, y in r) + " Z"
                    for r in rings)


def _ring_area(r) -> float:
    return 0.5 * abs(sum(x0 * y1 - x1 * y0
                         for (x0, y0), (x1, y1) in zip(r, r[1:] + r[:1])))


def _inside(pt, ring) -> bool:
    x, y = pt
    hit = False
    for (x0, y0), (x1, y1) in zip(ring, ring[1:] + ring[:1]):
        if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
            hit = not hit
    return hit


def nest_rings(rings):
    """[(shell, [holes])]: one entry per element the engine should get.

    The engine makes a fill's shape from its biggest sub-path as the shell
    and every other sub-path as a hole (lib/elements/fill_stitch.py
    original_shape), so a path must hold exactly one shell.  A ring nested
    in an even number of others is a shell; an odd number, a hole of the
    smallest shell around it.
    """
    order = sorted(range(len(rings)), key=lambda j: _ring_area(rings[j]))
    depth, parent = {}, {}
    for j in order:
        around = [k for k in order if k != j
                  and _ring_area(rings[k]) > _ring_area(rings[j])
                  and _inside(rings[j][0], rings[k])]
        depth[j] = len(around)
        parent[j] = min(around, key=lambda k: _ring_area(rings[k])) if around else None
    out = {j: (rings[j], []) for j in range(len(rings)) if depth[j] % 2 == 0}
    for j in range(len(rings)):
        if depth[j] % 2 == 1 and parent[j] in out:
            out[parent[j]][1].append(rings[j])
    return [out[j] for j in sorted(out, key=lambda j: -_ring_area(rings[j]))]


# segments per case: pairs of edges (T, R, B, L); saddles 5/10 decided by centre
_SEGS = {1: [("L", "B")], 2: [("B", "R")], 3: [("L", "R")], 4: [("T", "R")],
         6: [("T", "B")], 7: [("L", "T")], 8: [("L", "T")], 9: [("T", "B")],
         11: [("T", "R")], 12: [("L", "R")], 13: [("B", "R")], 14: [("L", "B")]}
_SADDLE = {5: ([("L", "T"), ("B", "R")], [("T", "R"), ("L", "B")]),
           10: ([("T", "R"), ("L", "B")], [("L", "T"), ("B", "R")])}


def iso_contours(f, t=0.5):
    """Closed iso-lines of field f at level t (marching squares).

    f[i, j] sits at the pixel centre (j + 0.5, i + 0.5); returned rings are
    lists of (x, y) in that pixel space.  f must be below t on its border
    (pad it), so every line closes."""
    import numpy as np
    inside = f > t
    a, b = inside[:-1, :-1], inside[:-1, 1:]
    c, d = inside[1:, 1:], inside[1:, :-1]
    case = a * 8 + b * 4 + c * 2 + d * 1
    pt = {}

    def edge(i, j, e):
        if e == "T":
            k = ("h", i, j)
        elif e == "B":
            k = ("h", i + 1, j)
        elif e == "L":
            k = ("v", i, j)
        else:
            k = ("v", i, j + 1)
        if k not in pt:
            kind, ii, jj = k
            if kind == "h":
                f0, f1 = f[ii, jj], f[ii, jj + 1]
                s = (t - f0) / (f1 - f0)
                pt[k] = (jj + 0.5 + s, ii + 0.5)
            else:
                f0, f1 = f[ii, jj], f[ii + 1, jj]
                s = (t - f0) / (f1 - f0)
                pt[k] = (jj + 0.5, ii + 0.5 + s)
        return k

    adj = {}
    ys, xs = np.nonzero((case != 0) & (case != 15))
    for i, j in zip(ys.tolist(), xs.tolist()):
        cs = int(case[i, j])
        if cs in _SADDLE:
            centre = (f[i, j] + f[i, j + 1] + f[i + 1, j] + f[i + 1, j + 1]) / 4
            segs = _SADDLE[cs][0 if centre > t else 1]
        else:
            segs = _SEGS[cs]
        for e1, e2 in segs:
            k1, k2 = edge(i, j, e1), edge(i, j, e2)
            adj.setdefault(k1, []).append(k2)
            adj.setdefault(k2, []).append(k1)
    rings, seen = [], set()
    for start in adj:
        if start in seen:
            continue
        ring = [start]
        seen.add(start)
        prev, cur = None, start
        while True:
            nxt = [n for n in adj[cur] if n != prev]
            if not nxt:
                break
            n = nxt[0]
            if n == start:
                break
            if n in seen:
                break
            ring.append(n)
            seen.add(n)
            prev, cur = cur, n
        if len(ring) >= 3:
            rings.append([pt[k] for k in ring])
    return rings


def build_document(result: ImportResult, width_mm=None, height_mm=None,
                   simplify_mm: float = SIMPLIFY_MM):
    """ImportResult -> (etree tree, kd) in px user units.

    kd maps source px -> document px.  One <g> per color layer, in stitch
    order; each path is a plain filled shape the engine treats as a fill.
    """
    from cli_anything_inkstitch.svg.geometry import (
        matrix_multiply,
        parse_transform,
        transform_d,
    )
    src_w, src_h = result.size
    if width_mm is None and height_mm is None:
        raise ValueError("one of width_mm/height_mm is required")
    if width_mm is None:
        width_mm = height_mm * src_w / src_h
    if height_mm is None:
        height_mm = width_mm * src_h / src_w
    doc_w, doc_h = width_mm * PX_PER_MM, height_mm * PX_PER_MM
    kd = doc_h / src_h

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
    nodes = [0, 0]
    for k, layer in enumerate(result.layers, start=1):
        if not layer.paths:
            continue
        g = etree.SubElement(out, f"{{{SVG_NS}}}g")
        g.set("id", f"color_{k}")
        g.set("{http://www.inkscape.org/namespaces/inkscape}label",
              f"color {k} {layer.hex}")
        for d, transform in layer.paths:
            n += 1
            el = etree.SubElement(g, f"{{{SVG_NS}}}path")
            el.set("id", f"elem_{n}")
            # source px -> document px (paths carry no transform of their own)
            m = matrix_multiply((kd, 0, 0, kd, 0, 0), parse_transform(transform))
            d_doc = transform_d(d, m)
            if simplify_mm > 0:
                # never tighter than the raster can place an edge
                tol = max(simplify_mm * PX_PER_MM, QUANT_PX * kd)
                d_doc, b, a = simplify_d(d_doc, tol)
                nodes[0] += b
                nodes[1] += a
            if not d_doc.strip():
                g.remove(el)
                n -= 1
                continue
            el.set("d", d_doc)
            el.set("style", f"fill:{layer.hex};stroke:none")
    if n == 0:
        raise ValueError("trace produced no paths (image is all background?)")
    result.nodes = {"before": nodes[0], "after": nodes[1]} if simplify_mm > 0 else {}
    return etree.ElementTree(out), kd


def import_image(image_path, colors=6, width_mm=None, height_mm=None,
                 background="auto", overlap_mm=0.0,
                 min_color_frac=MIN_COLOR_FRAC, smooth_px=SMOOTH_PX,
                 speck_area_mm2=SPECK_AREA_MM2, speck_width_mm=SPECK_WIDTH_MM,
                 simplify_mm=SIMPLIFY_MM, sew_first=()):
    """Whole pipeline. Returns (tree, kd, ImportResult).

    background: "auto" (transparent, else dominant border color), "none"
    (stitch every color), or a "#rrggbb" color to drop.  sew_first:
    "#rrggbb" colors (nearest layer each) that sew first, in that order;
    the shapes that should look in front sew last.
    """
    rgb, clear = load_flat(image_path)
    index, palette = reduce_colors(rgb, colors, min_color_frac, clear)
    if background == "auto":
        bg = pick_background(index, palette)
    elif background == "none":
        bg = len(palette) - 1 if palette[-1] is None else None
    else:
        want = _parse_hex(background)
        real = [i for i, c in enumerate(palette) if c is not None]
        bg = min(real, key=lambda i: _dist2(palette[i], want))
    # px per mm of the source at the requested physical size
    src_w, src_h = rgb.size
    if width_mm is not None:
        src_px_per_mm = src_w / width_mm
    elif height_mm is not None:
        src_px_per_mm = src_h / height_mm
    else:
        raise ValueError("one of width_mm/height_mm is required")
    overlap_px = round(overlap_mm * src_px_per_mm)
    specks = []
    if speck_area_mm2 > 0 or speck_width_mm > 0:
        index, specks = merge_specks(index, palette,
                                     speck_area_mm2 * src_px_per_mm ** 2,
                                     speck_width_mm * src_px_per_mm)
    real = [i for i, c in enumerate(palette) if c is not None and i != bg]
    first = [min(real, key=lambda i: _dist2(palette[i], _parse_hex(h)))
             for h in sew_first] if real else []
    result = trace_layers(index, palette, bg, overlap_px, smooth_px=smooth_px,
                          first=first)
    mm2 = 1 / src_px_per_mm ** 2
    result.specks = [dict(sp, area_mm2=round(sp["area_px"] * mm2, 3))
                     for sp in specks]
    tree, kd = build_document(result, width_mm, height_mm,
                              simplify_mm=simplify_mm)
    return tree, kd, result


def _parse_hex(s: str):
    s = s.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    if len(s) != 6:
        raise ValueError(f"not a #rrggbb color: {s!r}")
    return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))


# ---- verification: traced document -> source pixels ---------------------------

def rasterize_layers(tree, kd: float, size):
    """Paint the document's color layers back onto the source pixel grid.

    Returns an "L" image: 0 = nothing stitched, n = layer n (1-based, the
    <g id="color_n"> order, later layers painted over earlier ones).  A
    pixel (i, j) spans [i, i+1] x [j, j+1], as in SVG and vtracer, and is
    painted when its centre lies inside the path under the even-odd rule
    (so a traced hole stays a hole).  This is the measuring stick for
    fidelity(): it needs neither Inkscape nor the engine, so it runs in CI.
    PIL's polygon fill was tried first and rejected: it also paints the
    outline, which bloated a known 10 x 20 px square to 231 px.
    """
    import numpy as np
    from PIL import Image

    from cli_anything_inkstitch.artifact.design_model import split_subpaths
    from cli_anything_inkstitch.artifact.gate import flatten_path
    w, h = size
    out = np.zeros((h, w), dtype=np.uint8)
    for g in tree.getroot().iter(f"{{{SVG_NS}}}g"):
        gid = g.get("id") or ""
        if not gid.startswith("color_"):
            continue
        n = int(gid.split("_")[1])
        for p in g.iter(f"{{{SVG_NS}}}path"):
            rings = []
            for sub in split_subpaths(p.get("d")):
                pts = [(x / kd, y / kd) for x, y in flatten_path(sub)]
                if len(pts) >= 3:
                    rings.append(pts)
            out[fill_evenodd(rings, w, h)] = n
    return Image.fromarray(out, "L")


def fill_evenodd(rings, w: int, h: int):
    """Boolean (h, w) mask of pixel centres inside ``rings`` (even-odd)."""
    import numpy as np
    mask = np.zeros((h, w), dtype=bool)
    if not rings:
        return mask
    segs = []
    for pts in rings:
        a = np.asarray(pts, dtype=np.float64)
        b = np.roll(a, -1, axis=0)
        segs.append(np.hstack([a, b]))
    e = np.vstack(segs)
    x0, y0, x1, y1 = e[:, 0], e[:, 1], e[:, 2], e[:, 3]
    keep = y0 != y1
    x0, y0, x1, y1 = x0[keep], y0[keep], x1[keep], y1[keep]
    lo, hi = np.minimum(y0, y1), np.maximum(y0, y1)
    j0 = max(0, int(np.floor(lo.min() - 0.5)))
    j1 = min(h - 1, int(np.ceil(hi.max())))
    for j in range(j0, j1 + 1):
        yc = j + 0.5
        on = (lo <= yc) & (yc < hi)          # half-open: a vertex counts once
        if not on.any():
            continue
        xs = np.sort(x0[on] + (yc - y0[on]) * (x1[on] - x0[on]) / (y1[on] - y0[on]))
        for xa, xb in zip(xs[0::2], xs[1::2]):
            i0 = max(0, int(np.ceil(xa - 0.5)))
            i1 = min(w, int(np.ceil(xb - 0.5)))
            if i1 > i0:
                mask[j, i0:i1] ^= True
    return mask


def fidelity(result: ImportResult, painted) -> dict:
    """How well the traced layers reproduce the color-reduced source.

    Compares, pixel by pixel, the layer each source pixel was assigned to
    (after color reduction) with the layer painted there by the traced
    document.  ``overlap`` px are excluded: they are hidden under a later
    layer by design, and rasterize_layers paints the later layer on top,
    so they agree anyway.  Returns overall agreement and per-layer IoU.
    """
    import numpy as np
    idx = np.asarray(result.index)
    want = np.zeros(idx.shape, dtype=np.int32)
    for n, layer in enumerate(result.layers, start=1):
        pal_i = result.palette.index(layer.rgb)
        want[idx == pal_i] = n
    got = np.asarray(painted).astype(np.int32)
    per = {}
    for n, layer in enumerate(result.layers, start=1):
        a, b = want == n, got == n
        union = (a | b).sum()
        per[layer.hex] = round(float((a & b).sum() / union), 4) if union else 1.0
    return {"agreement": round(float((want == got).mean()), 4),
            "layer_iou": per}


def preview_png(image_path, result: ImportResult, painted, out_path) -> None:
    """Side by side: source | color-reduced | traced layers (all source px)."""
    import numpy as np
    from PIL import Image
    src, _clear = load_flat(image_path)
    pal = [c if c is not None else (255, 255, 255) for c in result.palette]
    if result.background is not None and result.background in pal:
        pal[pal.index(result.background)] = (255, 255, 255)
    lut = np.array(pal + [(255, 255, 255)] * (256 - len(pal)), dtype=np.uint8)
    reduced = Image.fromarray(lut[np.asarray(result.index)], "RGB")
    layer_rgb = [(255, 255, 255)] + [l.rgb for l in result.layers]
    lut2 = np.array(layer_rgb + [(255, 0, 255)] * (256 - len(layer_rgb)),
                    dtype=np.uint8)
    traced = Image.fromarray(lut2[np.asarray(painted)], "RGB")
    w, h = src.size
    sheet = Image.new("RGB", (3 * w + 20, h), (128, 128, 128))
    for k, im in enumerate((src, reduced, traced)):
        sheet.paste(im, (k * (w + 10), 0))
    sheet.save(str(out_path))
