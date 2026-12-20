#!/usr/bin/env python3
"""M7 analysis (plan.md §5, fixed rule): per-run medians, paired differences, sign-test CI, verdicts.

Usage: analyze.py M7_DIR  -> writes results.csv and analysis.json in M7_DIR, prints a summary table.
Pilot pairs (p00-*) and invalid pairs are excluded from the statistics and listed separately.
"""
import csv
import json
import math
import statistics
import sys
from pathlib import Path

D = Path(sys.argv[1])
LANGS = ('vi', 'fr')
CONTROL = {'A': 'base', 'B': 'warn'}


def run_stats(run):
    s = json.loads((D / 'runs' / run / 'summary.json').read_text())['rounds']
    out = {}
    for lang in LANGS:
        pc, ack = s.get(f'concurrent/{lang}/page_current', {}), s.get(f'concurrent/{lang}', {})
        out[lang] = dict(page_current_median=pc.get('median'), page_current_p95=pc.get('p95'),
                         page_current_max=pc.get('max'), n=pc.get('n'), ack_median=ack.get('median'))
    done = json.loads((D / 'runs' / run / 'DONE').read_text())
    return out, done


def sign_ci(values):
    """Widest symmetric order-statistic interval (d_(k), d_(n+1-k)) with coverage >= 95 %."""
    d, n = sorted(values), len(values)
    best = None
    for k in range(1, n // 2 + 1):
        cover = 1 - 2 * sum(math.comb(n, i) for i in range(k)) / 2 ** n
        if cover >= .95:
            best = (k, cover)
    if best is None:
        return None, None, None
    k, cover = best
    return d[k - 1], d[n - k], round(cover, 4)


def quantiles(values):
    q = statistics.quantiles(values, n=4, method='inclusive') if len(values) > 1 else [values[0]] * 3
    return dict(median=statistics.median(values), q1=q[0], q3=q[2], iqr=q[2] - q[0], min=min(values),
                max=max(values))


from datetime import datetime
lines = [json.loads(l) for l in (D / 'state.jsonl').read_text().splitlines()]
breaches = [b for b in lines if b.get('breach')]
pairs = [p for p in lines if not p.get('breach')]
WINDOWS = [tuple(datetime.fromisoformat(t) for t in b['window_utc']) + (b['pair'],) for b in breaches]


def soak_window(run):
    # R95-2: a timed run is screened by time overlap of its soak window (row.zsh load.txt, UTC) with breach windows.
    marks = [l.split() for l in (D / 'runs' / run / 'load.txt').read_text().splitlines()] \
        if (D / 'runs' / run / 'load.txt').exists() else []
    t = {m[0]: datetime.fromisoformat(m[1]) for m in marks}
    return t.get('before'), t.get('after')


for p in pairs:
    hits = []
    for run in p['runs']:
        start, end = soak_window(run)
        for b0, b1, name in WINDOWS:
            if start and end and start <= b1 and b0 <= end:
                hits.append(f'{run} soak {start:%H:%M:%S}-{end:%H:%M:%S} overlaps {name} {b0:%H:%M:%S}-{b1:%H:%M:%S}')
    for b in breaches:
        if any(r in b.get('affects', ()) for r in p['runs']):
            hits.append(f"contaminated: {b['pair']} {b['window_utc'][0][11:]}-{b['window_utc'][1][11:]} during "
                        f"{[r for r in p['runs'] if r in b['affects']]} ({b['note']})")
    if hits:
        p['contamination'] = hits
        if any('overlaps' in h for h in hits):
            p['valid'] = False
            p['reasons'] = p['reasons'] + [h for h in hits if 'overlaps' in h]
rows, groups, excluded = [], {}, []
for p in pairs:
    head_run = next(r for r in p['runs'] if r.endswith('-head'))
    ctrl_run = next(r for r in p['runs'] if not r.endswith('-head'))
    have = all((D / 'runs' / r / 'summary.json').exists() for r in p['runs'])
    hs, hd = run_stats(head_run) if have else ({}, {})
    cs, cd = run_stats(ctrl_run) if have else ({}, {})
    for lang in LANGS:
        if not have:
            continue
        rows.append(dict(pair=p['pair'], comparison=p['comparison'], cls=p['cls'], order='>'.join(p['order']),
                         valid=p['valid'], pilot=p['pair'].startswith('p00'), lang=lang,
                         head_page_current_median=hs[lang]['page_current_median'],
                         control_page_current_median=cs[lang]['page_current_median'],
                         d_ms=round(hs[lang]['page_current_median'] - cs[lang]['page_current_median'], 2),
                         head_p95=hs[lang]['page_current_p95'], control_p95=cs[lang]['page_current_p95'],
                         head_max=hs[lang]['page_current_max'], control_max=cs[lang]['page_current_max'],
                         head_ack_median=hs[lang]['ack_median'], control_ack_median=cs[lang]['ack_median'],
                         head_n=hs[lang]['n'], control_n=cs[lang]['n'],
                         head_load_before=hd.get('load_before'), head_load_after=hd.get('load_after'),
                         control_load_before=cd.get('load_before'), control_load_after=cd.get('load_after'),
                         head_project_records=json.dumps(hd.get('project_records')),
                         control_project_records=json.dumps(cd.get('project_records')),
                         reasons='; '.join(p['reasons']),
                         contamination='; '.join(p.get('contamination', ()))))
    if p['pair'].startswith('p00') or not p['valid']:
        excluded.append(dict(pair=p['pair'], valid=p['valid'], reasons=p['reasons'],
                             contamination=p.get('contamination', [])))
with open(D / 'results.csv', 'w', newline='') as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)

analysis = {'breaches': breaches, 'excluded_pairs': excluded, 'classes': {}}
for comp, cls in [('A', 'C1'), ('B', 'C1'), ('B', 'C2'), ('B', 'C3')]:
    sel = [r for r in rows if r['comparison'] == comp and r['cls'] == cls and r['valid'] and not r['pilot']]
    entry = {}
    verdicts = []
    for lang in LANGS:
        lr = [r for r in sel if r['lang'] == lang]
        if not lr:
            continue
        d = [r['d_ms'] for r in lr]
        head = [r['head_page_current_median'] for r in lr]
        ctrl = [r['control_page_current_median'] for r in lr]
        lo, hi, cover = sign_ci(d)
        t = max(25.0, .05 * statistics.median(ctrl))
        if len(d) < 10 or lo is None:
            v = 'INSUFFICIENT'
        elif hi <= t:
            v = 'PASS'
        elif lo > t:
            v = 'FAIL'
        else:
            v = 'INCONCLUSIVE'
        verdicts.append(v)
        by_order = {o: statistics.median([r['d_ms'] for r in lr if r['order'] == o])
                    for o in sorted({r['order'] for r in lr})}
        entry[lang] = dict(n_pairs=len(d), d=quantiles(d), d_ci=[lo, hi], ci_coverage=cover, threshold_ms=round(t, 1),
                           verdict=v, head=quantiles(head), control=quantiles(ctrl),
                           head_run_p95_max=max(r['head_p95'] for r in lr),
                           head_run_max=max(r['head_max'] for r in lr),
                           s4_head_median_le_1000=statistics.median(head) <= 1000,
                           d_median_by_order=by_order)
    if verdicts:
        entry['verdict'] = ('FAIL' if 'FAIL' in verdicts else 'PASS' if all(v == 'PASS' for v in verdicts)
                            else 'INSUFFICIENT' if 'INSUFFICIENT' in verdicts else 'INCONCLUSIVE')
    analysis['classes'][f'{comp}-{cls}'] = entry
b = [analysis['classes'].get(f'B-{c}', {}).get('verdict') for c in ('C1', 'C2', 'C3')]
analysis['LG1'] = 'PASS' if all(v == 'PASS' for v in b) else 'FAIL' if 'FAIL' in b else 'NOT PASSED: ' + str(b)
(D / 'analysis.json').write_text(json.dumps(analysis, indent=1))
for key, e in analysis['classes'].items():
    for lang in LANGS:
        if lang in e:
            x = e[lang]
            print(f"{key} {lang} n={x['n_pairs']} head med={x['head']['median']:.1f} IQR={x['head']['iqr']:.1f} "
                  f"max={x['head']['max']:.1f} | control med={x['control']['median']:.1f} | d med={x['d']['median']:.1f} "
                  f"IQR={x['d']['iqr']:.1f} CI=[{x['d_ci'][0]}, {x['d_ci'][1]}] T={x['threshold_ms']} -> {x['verdict']}")
print('LG-1:', analysis['LG1'])

# Auditor (after c01): 1-min load rise over each soak, by arm, class and position in its pair (first/second).
# Position: from state.jsonl's order when the pair is recorded, else the R95-1 schedule (p00 and odd cycles: control
# first; even cycles: HEAD first). Informative only; no rule uses it.
import re as _re
order_of = {p['pair']: p['order'] for p in pairs}
rise = {}
for lt in sorted((D / 'runs').glob('*/load.txt')):
    run = lt.parent.name
    if '.interrupted-' in run:
        continue
    m = _re.match(r'(p00|c(\d\d)|r\d\dx\d\d)-([AB])-(C\d)-(\w+)$', run)
    if not m:
        continue
    pair, tree = f'{m[1]}-{m[3]}-{m[4]}', m[5]
    stamps = {l.split()[0]: l for l in lt.read_text().splitlines() if l.split()[0] in ('before', 'after')}
    if len(stamps) < 2:
        continue
    b, a = (float(_re.search(r'\{ ([\d.]+)', stamps[k])[1]) for k in ('before', 'after'))
    if pair in order_of:
        first = order_of[pair][0]
    else:
        first = 'head' if (m[2] and int(m[2]) % 2 == 0) else ('base' if m[3] == 'A' else 'warn')
    pos = 'first' if tree == first else 'second'
    rise.setdefault((m[4], tree, pos), []).append((run, round(a - b, 2)))
print('\n1-min load rise over the soak, by class, arm and position (pilot included, marked p00):')
for (cls, tree, pos), v in sorted(rise.items()):
    vals = [x for _, x in v]
    print(f'{cls} {tree:4} {pos:6} n={len(vals)} median={statistics.median(vals):.2f} '
          f'values={[f"{r.split("-")[0]}:{x}" for r, x in v]}')
