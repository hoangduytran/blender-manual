#!/usr/bin/env python3
"""Separate serving inconsistency from observation latency in HTML/Find skew.

The benchmark observer polls each endpoint (page HTML and Find) in its own
thread. For each save it records, per endpoint, when the last response that
still showed the old generation was *requested* and when the first response
showing the new generation was *received*.

- A publication defect would show as an old response requested after another
  endpoint's new response had already arrived: then no single switch instant
  explains the observations, and ``common_switch_window_ms`` is negative.
- Otherwise the "observed skew" (spread of first-new receipt times) is
  explained by observation latency when it does not exceed the later
  endpoint's own observation window (last old request -> first new receipt),
  which bounds how late that endpoint could have noticed a switch that
  happened at one instant.

Reads ``cases.jsonl`` files only; writes JSON to stdout. ``cleanup()`` is a
no-op because nothing is created.

Usage: skew_attribution.py CASES.jsonl [CASES.jsonl ...]
"""

import json
from pathlib import Path
import statistics
import sys


def nearest_rank(values, fraction):
    ordered = sorted(values)
    return ordered[max(0, -(-int(fraction * 100) * len(ordered) // 100) - 1)]


def attribute(paths):
    rows = []
    for path in paths:
        for line in Path(path).read_text().splitlines():
            case = json.loads(line)
            if case.get('layout') not in ('concentrated', 'distributed') or 'endpoints' not in case:
                continue
            endpoints = case['endpoints']
            first_new = {name: value['first_new_ms'] for name, value in endpoints.items()}
            later = max(first_new, key=lambda name: first_new[name])
            skew = first_new[later] - min(first_new.values())
            window = endpoints[later]['observation_ms']
            rows.append(dict(skew=skew, window=window, switch=case['common_switch_window_ms'],
                             later_is_find=later == 'find', unexplained=max(0.0, skew - window)))
    if not rows:
        return dict(saves=0)
    skews = [row['skew'] for row in rows]
    windows = [row['window'] for row in rows]
    return dict(
        saves=len(rows),
        publication_inconsistencies=sum(row['switch'] < 0 for row in rows),
        minimum_common_switch_window_ms=round(min(row['switch'] for row in rows), 3),
        observed_skew_ms=dict(median=round(statistics.median(skews), 2),
                              p95_nearest_rank=round(nearest_rank(skews, .95), 2),
                              max=round(max(skews), 2), over_10_ms=sum(value > 10 for value in skews)),
        later_endpoint_observation_window_ms=dict(median=round(statistics.median(windows), 2),
                                                  p95_nearest_rank=round(nearest_rank(windows, .95), 2)),
        find_observed_last=sum(row['later_is_find'] for row in rows),
        skew_unexplained_by_observation_window=sum(row['unexplained'] > 0 for row in rows),
    )


def cleanup():
    """Nothing to remove: the script only reads its inputs."""


if __name__ == '__main__':
    try:
        print(json.dumps(attribute(sys.argv[1:]), indent=2))
    finally:
        cleanup()
