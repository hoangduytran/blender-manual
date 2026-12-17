#!/usr/bin/env python3
"""Compare timed Full Manual lanes cell by cell (median and nearest-rank P95).

Each argument is LABEL=DIRECTORY, where DIRECTORY is a matrix.sh run folder
(``full-manual.*``) containing ``timed-<lang>/cases.jsonl``. The backend is
taken from the cases: receipt-pinned (Git) when ``environment_pin`` is set.
Prints a Markdown table to stdout; creates nothing, so ``cleanup()`` is a no-op.
"""

import json
from pathlib import Path
import statistics
import sys


def nearest_rank(values, fraction=.95):
    ordered = sorted(values)
    return ordered[-(-int(fraction * 100) * len(ordered) // 100) - 1]


def load(directory):
    cells, backend = {}, 'native'
    for path in sorted(Path(directory).glob('timed-*/cases.jsonl')):
        language = path.parent.name.removeprefix('timed-')
        for line in path.read_text().splitlines():
            case = json.loads(line)
            if case.get('layout') not in ('concentrated', 'distributed') or 'endpoints' not in case:
                continue
            backend = 'git' if case.get('environment_pin') else backend
            html = max(value['first_new_ms'] for name, value in case['endpoints'].items() if name != 'find')
            key = (language, case['layout'], case['messages'])
            cells.setdefault(key, []).append((html, case['phase_observed_ms']['durable_ack']))
    return backend, cells


def cleanup():
    """Nothing to remove: the script only reads its inputs."""


def main(arguments):
    runs = [(label, *load(directory)) for label, directory in (item.split('=', 1) for item in arguments)]
    labels = ' / '.join(label for label, *_ in runs)
    print(f'Backend: {", ".join(sorted({backend for _, backend, _ in runs}))}. Columns are {labels}.\n')
    print('| Cell | n | HTML median | HTML P95 | Ack median | Ack P95 |\n| --- | --- | ---: | ---: | ---: | ---: |')
    for key in sorted(set().union(*(cells for *_, cells in runs)), key=lambda k: (k[0], k[1], k[2])):
        values = [cells.get(key, []) for *_, cells in runs]
        def column(index, function):
            return ' / '.join(f'{function([row[index] for row in rows]):.0f}' if rows else '-' for rows in values)
        counts = '/'.join(str(len(rows)) for rows in values)
        print(f'| {"/".join(map(str, key))} | {counts} | {column(0, statistics.median)} | '
              f'{column(0, nearest_rank)} | {column(1, statistics.median)} | {column(1, nearest_rank)} |')


if __name__ == '__main__':
    try:
        main(sys.argv[1:])
    finally:
        cleanup()
