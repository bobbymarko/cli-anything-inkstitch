import sys, vtracer
from cli_anything_inkstitch.trace import lineart
src, out, variant = sys.argv[1], sys.argv[2], sys.argv[3]
img = lineart.threshold_image(src); img.save(out + ".bw.png")
if variant == "old":
    vtracer.convert_image_to_svg_py(out + ".bw.png", out, colormode="binary", mode="spline")
else:
    kw = dict(clustering="bw", mode="spline")
    if variant.startswith("opt"):
        kw["optimize"] = int(variant[3:])
    vtracer.convert_file(out + ".bw.png", out, vtracer.Config(**kw))
