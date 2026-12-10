# measurement copy: every satin's underlay off (readers: lib/elements/satin_column.py
# contour_underlay / center_walk_underlay / zigzag_underlay, get_boolean_param)
import sys
from lxml import etree
NS='{http://inkstitch.org/namespace}'
t=etree.parse(sys.argv[1])
for e in t.getroot().iter():
    if (e.get(NS+'satin_column') or '').lower()=='true':
        for k in ('contour_underlay','center_walk_underlay','zigzag_underlay'):
            e.set(NS+k,'False')
t.write(sys.argv[2])
