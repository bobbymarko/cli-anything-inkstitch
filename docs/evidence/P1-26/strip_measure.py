"""Measurement copy for top-layer crossings (P1-26): every satin's underlay off
(as P1-10/strip_underlay.py) and, with --no-ties, its lock stitches off too.

Readers: lib/elements/satin_column.py contour_underlay / center_walk_underlay /
zigzag_underlay (get_boolean_param); lib/elements/element.py `ties`
(get_int_param, dropdown index: 0 both, 1 before, 2 after, 3 neither).

    python strip_measure.py in.svg out.svg [--no-ties]
"""
import sys
from lxml import etree

NS = '{http://inkstitch.org/namespace}'
t = etree.parse(sys.argv[1])
for e in t.getroot().iter():
    if (e.get(NS + 'satin_column') or '').lower() == 'true':
        for k in ('contour_underlay', 'center_walk_underlay', 'zigzag_underlay'):
            e.set(NS + k, 'False')
        if '--no-ties' in sys.argv[3:]:
            e.set(NS + 'ties', '3')
t.write(sys.argv[2])
