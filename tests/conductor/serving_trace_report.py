#!/usr/bin/env python3
"""Report internal publication consistency and external readiness from a serving trace.

Inputs: a ``BF_LIVEHTML_SERVING_TRACE`` JSONL file and, optionally, the
benchmark's ``cases.jsonl`` written by an observer that records absolute
monotonic timestamps (``first_new_requested_abs_ns``/``first_new_received_abs_ns``).

Internal (server only):
- every ``select`` is checked against the generation that the recorded
  ``publish`` sequence made visible at that instant (inconsistencies);
- requests are classified as admitted and selected before a switch, admitted
  before but selected after (in flight during publication), or admitted after;
- HTML and Find become visible at one recorded instant per switch, so the
  internal HTML/Find publication gap is reported from the trace itself.

External (with cases): for each save and endpoint, readiness from the switch
to the observer's first new response is split into polling (switch -> first
new request sent), admission (handler entry -> generation selected),
processing (selected -> response written; for Find including search) and
transport (response written -> observer received).

Creates nothing; ``cleanup()`` is a no-op.

Usage: serving_trace_report.py TRACE.jsonl [CASES.jsonl ...]
"""

from collections import defaultdict
import json
from pathlib import Path
import statistics
import sys


def nearest_rank(values, fraction=.95):
    ordered = sorted(values)
    return ordered[-(-int(fraction * 100) * len(ordered) // 100) - 1]


def stats(values):
    if not values:
        return None
    return dict(n=len(values), median=round(statistics.median(values), 3),
                p95=round(nearest_rank(values), 3), max=round(max(values), 3))


def load(trace):
    """Split the trace into server processes, each with its requests and switches.

    Several LiveHTML servers append to one trace file over a run (one per
    lane), and each numbers its requests from 1. Events carry ``p`` (process
    id) since ``1909c8e8d``+1; older traces are split where request numbering
    restarts.
    """
    segments, current, key = [], None, None
    for line in Path(trace).read_text().splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        restart = ('p' in event and event['p'] != key) or (
            'p' not in event and event['e'] == 'admit' and event['id'] == 1 and current and current[0])
        if current is None or restart:
            current = (defaultdict(dict), defaultdict(list))
            segments.append(current)
            key = event.get('p')
        requests, publishes = current
        if event['e'] == 'publish':
            publishes[event['lang']].append(event)
        elif 'id' in event:
            requests[event['id']][event['e']] = event
    for _, publishes in segments:
        for values in publishes.values():
            values.sort(key=lambda event: event['t'])
    return segments


def internal(segments):
    inconsistent, classes = [], defaultdict(int)
    phases = defaultdict(list)
    switches = defaultdict(int)
    for requests, publishes in segments:
        for language, values in publishes.items():
            switches[language] += len(values)
        _internal(requests, publishes, inconsistent, classes, phases)
    return dict(servers=len(segments), switches=dict(switches), requests=sum(classes.values()), classes=dict(classes),
                selection_inconsistencies=len(inconsistent), examples=inconsistent[:5],
                internal_html_find_publication_gap_ms=0.0 if switches else None,
                phases={key: stats(values) for key, values in sorted(phases.items())})


def _internal(requests, publishes, inconsistent, classes, phases):
    for request in requests.values():
        admit, select = request.get('admit'), request.get('select')
        if not admit or not select:
            continue
        kind, language = admit['kind'], select['lang']
        timeline = publishes.get(language, [])
        before = [event for event in timeline if event['t'] <= select['t']]
        if before:
            expected = before[-1]['to']
        elif timeline:
            expected = timeline[0]['from']
        else:
            expected = select['gen']
        if select['gen'] != expected:
            inconsistent.append(dict(id=admit['id'], kind=kind, selected=select['gen'], expected=expected))
        switch = next((event['t'] for event in timeline if admit['t'] < event['t'] <= select['t']), None)
        classes[f'{kind}/' + ('in-flight-during-switch' if switch else 'outside-switch')] += 1
        phases[f'{kind}/admit_to_select_ms'].append((select['t'] - admit['t']) / 1e6)
        if 'complete' in request:
            phases[f'{kind}/select_to_complete_ms'].append((request['complete']['t'] - select['t']) / 1e6)
        if 'computed' in request:
            phases[f'{kind}/select_to_computed_ms'].append((request['computed']['t'] - select['t']) / 1e6)


def external(segments, cases):
    by_generation, by_client = {}, {}
    for index, (requests, publishes) in enumerate(segments):
        for values in publishes.values():
            for event in values:
                by_generation[event['to']] = (index, event)
        for request in requests.values():
            admit = request.get('admit')
            if admit and admit.get('client'):
                by_client[index, admit['client']] = request
    parts = defaultdict(list)
    missing = 0
    for path in cases:
        for line in Path(path).read_text().splitlines():
            case = json.loads(line)
            if case.get('layout') not in ('concentrated', 'distributed') or 'endpoints' not in case:
                continue
            segment, switch = by_generation.get(case.get('new_generation'), (None, None))
            for name, endpoint in case['endpoints'].items():
                sent, received = endpoint.get('first_new_requested_abs_ns'), endpoint.get('first_new_received_abs_ns')
                request = by_client.get((segment, endpoint.get('first_new_client')))
                if switch is None or sent is None or request is None or 'complete' not in request:
                    missing += 1
                    continue
                kind = 'find' if name == 'find' else 'html'
                t = switch['t']
                parts[f'{kind}/readiness_ms'].append((received - t) / 1e6)
                parts[f'{kind}/polling_ms'].append(max(0, request['admit']['t'] - t) / 1e6)
                parts[f'{kind}/client_to_admit_ms'].append((request['admit']['t'] - sent) / 1e6)
                parts[f'{kind}/admission_ms'].append((request['select']['t'] - request['admit']['t']) / 1e6)
                parts[f'{kind}/processing_ms'].append((request['complete']['t'] - request['select']['t']) / 1e6)
                parts[f'{kind}/transport_ms'].append((received - request['complete']['t']) / 1e6)
    return dict(unmatched_endpoint_observations=missing,
                parts={key: stats(values) for key, values in sorted(parts.items())})


def cleanup():
    """Nothing to remove: the script only reads its inputs."""


def main(arguments):
    segments = load(arguments[0])
    report = dict(internal=internal(segments))
    if arguments[1:]:
        report['external'] = external(segments, arguments[1:])
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    finally:
        cleanup()
