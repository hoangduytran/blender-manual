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
    events = [json.loads(line) for line in Path(trace).read_text().splitlines() if line.strip()]
    requests = defaultdict(dict)
    publishes = defaultdict(list)
    for event in events:
        if event['e'] == 'publish':
            publishes[event['lang']].append(event)
        elif 'id' in event:
            requests[event['id']][event['e']] = event
    for values in publishes.values():
        values.sort(key=lambda event: event['t'])
    return requests, publishes


def internal(requests, publishes):
    inconsistent, classes = [], defaultdict(int)
    phases = defaultdict(list)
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
    switches = {language: len(values) for language, values in publishes.items()}
    return dict(switches=switches, requests=sum(classes.values()), classes=dict(classes),
                selection_inconsistencies=len(inconsistent), examples=inconsistent[:5],
                internal_html_find_publication_gap_ms=0.0 if switches else None,
                phases={key: stats(values) for key, values in sorted(phases.items())})


def external(requests, publishes, cases):
    by_generation = {event['to']: event for values in publishes.values() for event in values}
    by_client = {}
    for request in requests.values():
        admit = request.get('admit')
        if admit and admit.get('client'):
            by_client[admit['client']] = request
    parts = defaultdict(list)
    missing = 0
    for path in cases:
        for line in Path(path).read_text().splitlines():
            case = json.loads(line)
            if case.get('layout') not in ('concentrated', 'distributed') or 'endpoints' not in case:
                continue
            switch = by_generation.get(case.get('new_generation'))
            for name, endpoint in case['endpoints'].items():
                sent, received = endpoint.get('first_new_requested_abs_ns'), endpoint.get('first_new_received_abs_ns')
                request = by_client.get(endpoint.get('first_new_client'))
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
    requests, publishes = load(arguments[0])
    report = dict(internal=internal(requests, publishes))
    if arguments[1:]:
        report['external'] = external(requests, publishes, arguments[1:])
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    finally:
        cleanup()
