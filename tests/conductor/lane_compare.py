"""Compare Reduced Manual soak lanes (e.g. Git compaction off/on).

Usage: lane_compare.py LANE_DIR [LANE_DIR...] > comparison.json
Per lane and language: acknowledgement median/P95/max overall and for the first
and last quarter of measured rounds (warm-up rounds excluded; nearest-rank
percentiles), native fallbacks, Git commit wall time early/late, compaction runs
(count, ms median/max, packs before/after), the final pack count of each private
store, and private storage. Reads only; writes nothing.
"""
import json
import math
import re
import sys
from pathlib import Path


def pct(values, q):
    values = sorted(values)
    return round(values[max(0, math.ceil(q * len(values)) - 1)], 1) if values else None


def stats(values):
    return dict(n=len(values), median=pct(values, .5), p95=pct(values, .95), max=round(max(values), 1) if values else None)


COMMIT = re.compile(r'LiveHTML environment Git committed (\w+) \w+ \((\d+) bytes, ([\d.]+) ms\)')
COMPACT = re.compile(r'LiveHTML environment Git compaction (\w+): (\{.*\})')


def lane(path):
    rounds = [json.loads(line) for line in (path / 'rounds.jsonl').read_text().splitlines() if line.strip()]
    measured = [r for r in rounds if not r.get('warmup') and 'ack_ms' in r]
    result = dict(lane=path.name, rounds=len(measured))
    for code in ('vi', 'fr'):
        acks = [r['ack_ms'][code] for r in measured if code in r.get('ack_ms', {})]
        quarter = max(1, len(acks) // 4)
        result[code] = dict(all=stats(acks), first_quarter=stats(acks[:quarter]), last_quarter=stats(acks[-quarter:]),
                            native=sum(1 for r in measured if r.get('native', {}).get(code)))
    commits, compactions = {}, {}
    for log in sorted(path.glob('watcher-*.log')):
        for line in log.read_text(errors='replace').splitlines():
            if m := COMMIT.search(line):
                commits.setdefault(m[1], []).append(float(m[3]))
            elif m := COMPACT.search(line):
                compactions.setdefault(m[1], []).append(json.loads(m[2]))
    for code, values in commits.items():
        quarter = max(1, len(values) // 4)
        result.setdefault(code, {})['git_commit_ms'] = dict(first_quarter=stats(values[:quarter]),
                                                            last_quarter=stats(values[-quarter:]))
    for code, runs in compactions.items():
        result.setdefault(code, {})['compaction'] = dict(
            runs=len(runs), ms=stats([run['ms'] for run in runs]),
            packs_before_max=max(run['packs_before'] for run in runs),
            packs_after_max=max(run['packs_after'] for run in runs))
    private = path / 'private'
    for code_dir in sorted(private.glob('*')) if private.is_dir() else ():
        for packs in code_dir.rglob('objects/pack'):
            result.setdefault('stores', {})[str(packs.parent.parent.relative_to(private))] = dict(
                packs=len(list(packs.glob('pack-*.pack'))),
                bytes=sum(p.stat().st_size for p in packs.iterdir() if p.is_file()))
    return result


if __name__ == '__main__':
    print(json.dumps([lane(Path(arg)) for arg in sys.argv[1:]], indent=1))
