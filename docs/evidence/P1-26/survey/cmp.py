import json,sys
a={(x['font'],x['h'],x['ch']):x for x in json.load(open(sys.argv[1]))}
b={(x['font'],x['h'],x['ch']):x for x in json.load(open(sys.argv[2]))}
print('fail before',sum(not x['ok'] for x in a.values()),'after',sum(not x['ok'] for x in b.values()))
print('newly failing',[k for k in a if a[k]['ok'] and not b[k]['ok']])
print('fixed',[k for k in a if not a[k]['ok'] and b[k]['ok']])
