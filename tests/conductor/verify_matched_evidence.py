"""Independently re-derive the matched Full Manual MIHR evidence from raw cases.

Reads only. It recomputes, from each benchmark root's per-save ``cases.jsonl``
and the lab's ``matched-results.json``, the facts that the qualification
report states: save counts, generation agreement across HTTP HTML, resident
Find and every Chrome tab, eligible reloads, sidebar warm-ups and worker
queue time, HTML/Find readiness separation, and per-cell median and
nearest-rank P95 latencies.

Usage::

    python3 -I tests/conductor/verify_matched_evidence.py \
        ~/Downloads/BLENDER-MIHR-QUAL.91KDOr > verification.json
"""

from __future__ import annotations

from collections import defaultdict
import json
import math
from pathlib import Path
import statistics
import sys

PHASES = {
    'profile-before-git': ('git', 'control'),
    'profile-after-git': ('git', 'candidate'),
    'profile-before-native': ('native', 'control'),
    'profile-after-native': ('native', 'candidate'),
}
TIMED_LAYOUTS = {'concentrated', 'distributed'}


def nearest_rank(values, percentile):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(percentile / 100 * len(ordered)) - 1)]


def cleanup():
    """This verifier creates no files or processes; nothing to remove."""


def _cases(root: Path, language: str):
    path = root / f'timed-{language}' / 'cases.jsonl'
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def verify(lab: Path) -> dict:
    matched = json.loads((lab / 'matched-results.json').read_text())['saves']
    problems: list[str] = []
    totals = defaultdict(int)
    skews, header_skews = [], []
    cells = defaultdict(lambda: defaultdict(list))
    for phase, (backend, side) in PHASES.items():
        root = Path((lab / f'{phase}.log').read_text().splitlines()[0])
        for language in ('vi', 'fr'):
            for case in _cases(root, language):
                if case.get('layout') not in TIMED_LAYOUTS or 'new_generation' not in case:
                    continue
                key = f'{phase}/{language}/{case["case"]}/{case.get("trial")}'
                totals[f'{backend}/{side}'] += 1
                generation = case['new_generation']
                if case.get('status') != 'PASS':
                    problems.append(f'{key}: status {case.get("status")}')
                for route, endpoint in case['endpoints'].items():
                    if endpoint.get('generation') != generation:
                        problems.append(f'{key}: endpoint {route} at {endpoint.get("generation")}')
                for tab, observed in case['chrome'].items():
                    if observed.get('generation') != generation:
                        problems.append(f'{key}: tab {tab} at {observed.get("generation")}')
                    if observed.get('eligible_reloads', 0):
                        problems.append(f'{key}: tab {tab} reloaded')
                        totals['eligible_reloads'] += observed['eligible_reloads']
                skews.append(case['observed_skew_ms'])
                header_skews.append(case.get('independent_header_windows_bound_skew_ms'))
        for row in matched[phase]:
            metrics = row['metrics']
            if side == 'candidate' and (metrics['worker_sidebar_ms'] or metrics['prior_sidebar_in_queue_ms']):
                problems.append(f'{phase}: sidebar work in candidate {row["label"]} {row["trial"]}')
            totals[f'max_queue_ms/{backend}/{side}'] = max(
                totals[f'max_queue_ms/{backend}/{side}'], metrics['request_queue_ms'])
            cell = (backend, row['language'], row['layout'], row['messages'])
            for name in ('html_ms', 'find_ms', 'dom_ms', 'ack_ms', 'batch_ms'):
                cells[cell][f'{side}/{name}'].append(metrics[name])
    table = {}
    for (backend, language, layout, messages), series in sorted(cells.items()):
        table[f'{backend}/{language}/{layout}/{messages}'] = {
            name: {'n': len(values), 'median': round(statistics.median(values), 1),
                   'p95_nearest_rank': round(nearest_rank(values, 95), 1)}
            for name, values in sorted(series.items())}
    header = [value for value in header_skews if isinstance(value, (int, float))]
    return {
        'saves': {key: value for key, value in totals.items() if '/' in key and not key.startswith('max')},
        'max_worker_queue_ms': {key.split('/', 1)[1]: round(value, 3)
                                for key, value in totals.items() if key.startswith('max_queue_ms')},
        'eligible_reloads': totals['eligible_reloads'],
        'generation_or_status_problems': problems,
        'html_find_observed_skew_ms': {
            'n': len(skews), 'median': round(statistics.median(skews), 2),
            'p95_nearest_rank': round(nearest_rank(skews, 95), 2), 'max': round(max(skews), 2),
            'over_10_ms': sum(value > 10 for value in skews)},
        'verified_header_bound_skew_ms': {
            'n': len(header), 'median': round(statistics.median(header), 2),
            'max': round(max(header), 2), 'over_10_ms': sum(value > 10 for value in header)} if header else None,
        'cells': table,
    }


def main(argv: list[str]) -> int:
    try:
        result = verify(Path(argv[1]).expanduser())
        json.dump(result, sys.stdout, indent=2, sort_keys=True)
        print()
        return 1 if result['generation_or_status_problems'] or result['eligible_reloads'] else 0
    finally:
        cleanup()


if __name__ == '__main__':
    sys.exit(main(sys.argv))
