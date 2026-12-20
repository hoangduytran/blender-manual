#!/usr/bin/env python3
"""M7 option-2 scorer: applies exactly the frozen option2-proposal.md (its sha256 is printed and written). Separate
from analyze.py; the frozen plan.md rule still governs until the owner chooses option 2.

Usage: option2_score.py M7_DIR
For every run with proctree.csv coverage (runs after 18:17 UTC), the timed window is taken from rounds.jsonl:
  start = the `time` of the last warm-up row before the first counted round (round index < 9000),
  end   = the `time` of the last counted round (round index < 9000; the restore rounds count, the 91xx
          Git-disabled saves and everything after them do not).
Samples of proctree.csv inside [start, end] give the external (non-soak-tree) and own-tree measures.
Writes option2-scores.csv and option2-verdicts.csv; never touches results.csv/analysis.json.
"""
import csv
import json
import statistics
import sys
from datetime import datetime, timezone
from pathlib import Path

D = Path(sys.argv[1])
import hashlib
PROPOSAL_SHA = hashlib.sha256((D / 'option2-proposal.md').read_bytes()).hexdigest()
LIMIT = 100.0                 # frozen proposal: mean external CPU <= 100 %
MAX_EXT_RUNNING = 3                                            # frozen proposal: max external runnable <= 3
MIN_SAMPLES = 2


def ts(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc).timestamp()


samples = []
for name in ('proctree.v1-badnames.csv', 'proctree.csv'):   # v1: names unreliable, numeric columns valid
    p = D / name
    if p.exists():
        for row in csv.DictReader(p.open()):
            samples.append(row)
samples.sort(key=lambda r: r['utc'])
first_sample = ts(samples[0]['utc']) if samples else None

rows = []
for rj in sorted((D / 'runs').glob('*/rounds.jsonl')):
    run = rj.parent.name
    if '.interrupted-' in run:
        continue
    rounds = [json.loads(l) for l in rj.read_text().splitlines()]
    counted = [i for i, r in enumerate(rounds) if r['round'] < 9000]
    if not counted:
        continue
    start = rounds[counted[0] - 1]['time'] if counted[0] > 0 else None
    end = rounds[counted[-1]]['time']
    if start is None or first_sample is None or start < first_sample:
        rows.append(dict(run=run, covered=False))
        continue
    win = [s for s in samples if start <= ts(s['utc']) <= end]
    ext_cpu = [float(s['other_cpu']) for s in win]
    ext_run = [int(s['other_running']) for s in win]
    own_cpu = [float(s['tree_cpu']) for s in win]
    rows.append(dict(
        run=run, covered=True, window_start=datetime.fromtimestamp(start, timezone.utc).strftime('%H:%M:%S'),
        window_s=round(end - start, 1), samples=len(win),
        ext_cpu_mean=round(statistics.mean(ext_cpu), 1) if win else None, ext_cpu_max=max(ext_cpu, default=None),
        ext_running_mean=round(statistics.mean(ext_run), 2) if win else None, ext_running_max=max(ext_run, default=None),
        own_cpu_mean=round(statistics.mean(own_cpu), 1) if win else None, own_cpu_max=max(own_cpu, default=None),
        load1_window_start=win[0]['load1'] if win else None, load1_window_end=win[-1]['load1'] if win else None))

fields = ['run', 'covered', 'window_start', 'window_s', 'samples', 'ext_cpu_mean', 'ext_cpu_max', 'ext_running_mean',
          'ext_running_max', 'own_cpu_mean', 'own_cpu_max', 'load1_window_start', 'load1_window_end']
with open(D / 'option2-scores.csv', 'w', newline='') as fh:
    w = csv.DictWriter(fh, fieldnames=fields)
    w.writeheader()
    w.writerows(rows)
for r in rows:
    if r['covered']:
        print(f"{r['run']:22} win={r['window_s']:5}s n={r['samples']:2} ext_cpu mean/max={r['ext_cpu_mean']}/{r['ext_cpu_max']} "
              f"ext_R mean/max={r['ext_running_mean']}/{r['ext_running_max']} own_cpu mean/max={r['own_cpu_mean']}/{r['own_cpu_max']}")
    else:
        print(f"{r['run']:22} not covered by proctree.csv")
print(f'option2-proposal.md sha256 {PROPOSAL_SHA}')
if True:
    with open(D / 'option2-verdicts.csv', 'w', newline='') as fh:
        w = csv.writer(fh)
        w.writerow([f'# option2-proposal.md sha256 {PROPOSAL_SHA}'])
        w.writerow(['run', 'samples', 'ext_cpu_mean', 'ext_running_max', 'limit_pct', 'max_running', 'option2_valid'])
        for r in rows:
            if r['covered']:
                ok = (r['samples'] >= MIN_SAMPLES and r['ext_cpu_mean'] <= LIMIT
                      and r['ext_running_max'] <= MAX_EXT_RUNNING)
                w.writerow([r['run'], r['samples'], r['ext_cpu_mean'], r['ext_running_max'], LIMIT, MAX_EXT_RUNNING, ok])
                print(f"option2 {r['run']}: {'VALID' if ok else 'INVALID'}")
