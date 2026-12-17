#!/usr/bin/env python3
"""Attribute acknowledgement drift in a soak to MIHR phases.

Reads a soak's ``watcher-*.log`` (``MIHR phase profile`` JSON lines) and
``rounds.jsonl``, keeps measured rounds only (no warm-up), splits each
language's requests into equal slices in time order and prints, per phase,
the median wall time of each slice and the last-minus-first change. The
phases whose change adds up to the acknowledgement change are the drift.

Also reports, per slice: peak RSS of the worker child, GC collections and
GC wall time per request, block writes per request; and from
``samples.jsonl`` (when present) the private Git store's file count and
bytes at the start of each slice.

Usage: drift_phases.py EVIDENCE_DIR [--slices 3] [--log watcher-1.log] [--markdown OUT.md]
Read-only.
"""

import argparse
import bisect
import collections
import json
from pathlib import Path
import statistics

PROFILE = 'MIHR phase profile '


def requests(log: Path):
    """request id -> {'language', 'start_ns', 'phases': {phase: [wall_ms]}, 'gc': [...]}"""
    table = collections.defaultdict(lambda: dict(phases=collections.defaultdict(float), gc=[], rss=0,
                                                 writes=0, language=None, start_ns=None))
    with log.open(errors='replace') as stream:
        for line in stream:
            if not line.startswith(PROFILE):
                continue
            try:
                event = json.loads(line[len(PROFILE):])
            except json.JSONDecodeError:
                continue
            row = table[event.get('request')]
            phase = event['phase']
            if phase == 'reconcile_started':
                row['language'] = event.get('language')
            if phase == 'coordinator_worker_request':
                row['start_ns'] = event['start_ns']
            if phase == 'gc':
                row['gc'].append(event.get('wall_ns', 0) / 1e6)
                continue
            if 'wall_ns' in event:
                row['phases'][phase] += event['wall_ns'] / 1e6
            row['rss'] = max(row['rss'], event.get('peak_rss', 0) or 0)
            row['writes'] += event.get('block_writes', 0) or 0
            if phase == 'durable_receipt' and event.get('language'):
                row['language'] = event['language']
    return {key: value for key, value in table.items() if value['language'] and value['start_ns']}


def median(values):
    return round(statistics.median(values), 1) if values else None


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('evidence', type=Path)
    parser.add_argument('--slices', type=int, default=3)
    parser.add_argument('--log', default='watcher-1.log')
    parser.add_argument('--skip', type=int, default=4, help='requests per language to drop (warm-up)')
    parser.add_argument('--markdown', type=Path)
    opts = parser.parse_args()
    table = requests(opts.evidence / opts.log)
    samples = []
    if (opts.evidence / 'samples.jsonl').is_file():
        samples = [json.loads(line) for line in (opts.evidence / 'samples.jsonl').open() if line.strip()]
    sample_times = [s.get('time', 0) for s in samples]
    out = []
    for language in sorted({row['language'] for row in table.values()}):
        rows = sorted((row for row in table.values() if row['language'] == language), key=lambda r: r['start_ns'])
        rows = rows[opts.skip:]
        size = len(rows) // opts.slices
        slices = [rows[i * size:(i + 1) * size] for i in range(opts.slices)]
        phases = sorted({phase for row in rows for phase in row['phases']})
        out.append(f'\n### {language}: {len(rows)} requests, {opts.slices} slices of {size}\n')
        header = '| Phase | ' + ' | '.join(f'slice {i + 1}' for i in range(opts.slices)) + ' | last − first |'
        out += [header, '|' + ' --- |' * (opts.slices + 2)]
        changes = []
        for phase in phases:
            medians = [median([row['phases'][phase] for row in part if phase in row['phases']]) for part in slices]
            if None in medians:
                continue
            changes.append((medians[-1] - medians[0], phase, medians))
        for change, phase, medians in sorted(changes, key=lambda item: -abs(item[0])):
            if abs(change) >= 1 or phase in ('coordinator_worker_request', 'worker_wait_child'):
                out.append(f'| {phase} | ' + ' | '.join(f'{m:.1f}' for m in medians) + f' | {change:+.1f} |')
        extra = dict(
            peak_rss_mib=[median([row['rss'] / 1048576 for row in part]) for part in slices],
            gc_collections_per_request=[median([len(row['gc']) for row in part]) for part in slices],
            gc_ms_per_request=[median([sum(row['gc']) for row in part]) for part in slices],
            block_writes_per_request=[median([row['writes'] for row in part]) for part in slices],
        )
        for key, values in extra.items():
            out.append(f'| ({key}) | ' + ' | '.join(str(v) for v in values) + ' | |')
        if samples:
            store = []
            for part in slices:
                # sampler time is wall seconds; profile start_ns is monotonic, so use order instead.
                fraction = rows.index(part[0]) / max(1, len(rows))
                sample = samples[min(len(samples) - 1, int(fraction * len(samples)))]
                measured = sample.get('measured') or sample.get('dirs') or {}
                store.append(json.dumps(measured)[:120])
            out.append('| (private store at slice start, approx.) | ' + ' | '.join(store) + ' | |')
    text = '\n'.join(out) + '\n'
    print(text)
    if opts.markdown:
        opts.markdown.write_text(text)


if __name__ == '__main__':
    main()
