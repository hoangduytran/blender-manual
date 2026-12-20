#!/usr/bin/env python3
"""C4p-4 item 1 (b): summarize gate_oracle.py runs (per run: saves, MIHR vs native, gate refusals, oracle identity).

Usage: summarize_runs.py RUNDIR... > runs_summary.txt
"""
import json, re, sys
from pathlib import Path
for run in map(Path, sys.argv[1:]):
    d = json.loads((run / 'oracle-report.json').read_text())
    log = (run / 'watcher-oracle.log').read_text(errors='replace')
    lang = next(iter(d['languages']))
    wl = json.loads((run / 'workloads.json').read_text())[0]
    msgs = sum(len(g['entries']) for g in wl)
    counted = d['rounds'][1:]   # round 0 re-anchors the baseline: native by design
    native = sum(r['native'][lang] for r in counted)
    parts = re.findall(rf'MIHR partition {lang} generation \d+ eligible=(\[.*?\]) refused=(\{{.*?\}})$', log, re.M)
    refused_pages = [len(json.loads(r)) for _, r in parts]
    pages = d['languages'][lang]
    print(f"{run.name}: lang={lang} pages={len(pages)} messages={msgs} counted_saves={len(counted)} "
          f"mihr_no_native={len(counted) - native} native_fallback={native} "
          f"published_lines={log.count('MIHR multi-document state published')} "
          f"gate_refusals(page-level)={log.count('gains a reading hint')} partition_refused_pages={refused_pages} "
          f"body_identical={sum(p['body_identical'] for p in pages.values())}/{len(pages)} "
          f"doctree_identical={sum(p['doctree_identical'] for p in pages.values())}/{len(pages)} "
          f"edited_text_in_native={sum(p['edited_text_in_native'] for p in pages.values())}/{len(pages)} "
          f"served_find_identical={d['served_find'][lang]['identical']} disk_find_records_identical={d['find'][lang]['records_identical']} "
          f"ok={d['ok']} catalogue_restored={d['catalogue_restored']} ack_ms={[r['ack_ms'][lang] for r in d['rounds']]}")
