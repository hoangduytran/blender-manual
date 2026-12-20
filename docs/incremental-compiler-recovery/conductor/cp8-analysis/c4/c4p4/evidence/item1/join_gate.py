#!/usr/bin/env python3
"""C4p-4 item 1 (a): join eligibility_gate.py rows of base (fee3681b8) and head (e17494ad5).

Usage: join_gate.py rows_base.json rows_head.json OUT.json
"""
import json, sys
from collections import Counter
base = json.load(open(sys.argv[1]))['rows']; head = json.load(open(sys.argv[2]))['rows']
key = lambda r: (r['lang'], r['doc'], r['msgid'])
B = {key(r): r for r in base}; H = {key(r): r for r in head}
assert B.keys() == H.keys(), 'message sets differ'
out = {}
for lang in ('vi', 'fr'):
    c = Counter(); samples = []
    for k, h in H.items():
        if k[0] != lang:
            continue
        b = B[k]
        c['messages'] += 1
        c['methods_disagree'] += b['gate_marker'] != b['gate_probe']
        gate = b['gate_probe']
        c['gate_refused_any_shape'] += gate
        for path in ('fragment', 'marker', 'marker_live'):
            c[f'{path}_head'] += h[path]
            c[f'{path}_base_shape'] += b[path]
            c[f'{path}_base_after_gate'] += b[path] and not gate
            new = h[path] and gate
            c[f'newly_eligible_{path}'] += new
        c['shape_changed'] += any(h[p] != b[p] for p in ('fragment', 'marker', 'marker_live'))
        if h['marker_live'] and gate:
            c['newly_' + h['kind'] + '/' + h['parent']] += 1
            samples.append(dict(doc=k[1], msgid=k[2], text=h['text'], kind=h['kind'], parent=h['parent'],
                                fragment=h['fragment']))
    pct = {k2: round(100 * v / c['messages'], 2) for k2, v in c.items()
           if k2.endswith(('_head', '_base_shape', '_base_after_gate'))}
    out[lang] = dict(counts=dict(c), percent=pct, newly_eligible_marker_live=samples)
json.dump(out, open(sys.argv[3], 'w'), ensure_ascii=False, indent=1)
for lang, r in out.items():
    print(lang, json.dumps(r['counts'], ensure_ascii=False)); print(lang, json.dumps(r['percent']))
