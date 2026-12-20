#!/usr/bin/env python3
"""Quiet-window latency (read-only): ack per language of MIHR saves per run and pooled per variant.

Usage: lat_analyze.py Q4_DIR [OUT.json]. A run is labelled LOADED when the 1-minute load in its
uptime before or after is above 4 (the coordinator's rule); LOADED runs are left out of the pools.
Warm-up rounds and native saves are excluded from the MIHR ack (a base save that renders natively
is counted separately as native).
"""
import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path


def pct(values, q):
    values = sorted(values)
    return values[max(0, math.ceil(q * len(values)) - 1)]


def stats(values):
    if not values:
        return None
    return dict(n=len(values), p50=round(pct(values, .5), 1), p90=round(pct(values, .9), 1),
                p95=round(pct(values, .95), 1), max=round(max(values), 1))


def load_of(path):
    match = re.search(r'load averages?: ([\d.]+)', path.read_text()) if path.is_file() else None
    return float(match[1]) if match else None


def main():
    root = Path(sys.argv[1])
    runs, pools = {}, defaultdict(lambda: defaultdict(list))
    for run in sorted((root / 'runs').iterdir()):
        rounds = run / 'rounds.jsonl'
        if not rounds.is_file():
            continue
        rows = [json.loads(line) for line in rounds.read_text().splitlines() if line.strip()]
        mihr, native = defaultdict(list), defaultdict(list)
        for row in rows:
            if row.get('warmup'):
                continue
            for lang, ms in row['ack_ms'].items():
                (native if row['native'][lang] else mihr)[lang].append(ms)
        before, after = load_of(run / 'uptime-before.txt'), load_of(run / 'uptime-after.txt')
        loaded = any(load is not None and load > 4 for load in (before, after))
        name = run.name.removesuffix('-auth')
        kind, _, variant = name.partition('-')
        kind = re.sub(r'\d+$', '', kind)
        runs[run.name] = dict(load_before=before, load_after=after, label='LOADED' if loaded else 'quiet',
                              mihr={lang: stats(v) for lang, v in mihr.items()},
                              native={lang: stats(v) for lang, v in native.items()})
        if not loaded:
            for lang, values in mihr.items():
                pools[f'{kind}-{variant}'][lang] += values
            for lang, values in native.items():
                pools[f'{kind}-{variant}'][f'{lang}/native'] += values
    pooled = {key: {lang: stats(values) for lang, values in langs.items()} for key, langs in pools.items()}
    for name, run in runs.items():
        print(f"{name:22} load {run['load_before']} -> {run['load_after']} {run['label']:6} "
              f"MIHR {run['mihr']} native {run['native']}")
    print('pooled (quiet runs only):')
    for key, langs in sorted(pooled.items()):
        print(f'  {key}: {langs}')
    if len(sys.argv) > 2:
        Path(sys.argv[2]).write_text(json.dumps(dict(runs=runs, pooled=pooled), indent=1))


if __name__ == '__main__':
    main()
