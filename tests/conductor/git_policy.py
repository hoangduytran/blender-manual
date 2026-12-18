#!/usr/bin/env python3
"""Simulate in-session pack maintenance policies for the environment Git store.

Replays *saves* environment saves (the store's exact per-save Git commands,
see ``git_growth.py``) under one policy and records every save's cost and
every maintenance run's duration:

* ``none``                 one pack per save, nothing else (today's session);
* ``geometric:N``          after every N saves ``git repack --geometric=2 -d``
                           then ``git multi-pack-index write``;
* ``full:N``               after every N saves ``git repack -a -d`` (what
                           startup retention does, without dropping pins).

All pins stay referenced, so every policy keeps every pinned revision
readable; the script verifies that at the end with ``git cat-file -e`` on a
sample of pins and ``git fsck --connectivity-only``.

Usage: git_policy.py SCRATCH_DIR OUT.json --policy geometric:32 [--saves 1200]
"""

import argparse
import json
from pathlib import Path
import random
import statistics
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))

from git_growth import ZERO, sanitized_git_env, git, save  # noqa: E402


def nearest_rank(values, fraction):
    ordered = sorted(values)
    return ordered[max(0, int(-(-fraction * len(ordered) // 1)) - 1)]


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('scratch', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--policy', required=True)
    parser.add_argument('--saves', type=int, default=1200)
    opts = parser.parse_args()
    kind, _, every = opts.policy.partition(':')
    every = int(every or 0)
    scratch = opts.scratch.resolve()
    scratch.mkdir(parents=False, exist_ok=False)
    (scratch / '.git-policy-owned').touch()
    repo = scratch / 'store.git'
    subprocess.run(('git', 'init', '--bare', '-q', '--initial-branch=environment', str(repo)), check=True,
                   env=sanitized_git_env())
    head, saves, maintenance, pins = ZERO, [], [], []
    for index in range(1, opts.saves + 1):
        head, timings = save(repo, index, head)
        pins.append(head)
        saves.append(timings['total'])
        if kind != 'none' and index % every == 0:
            started = time.perf_counter()
            if kind == 'geometric':
                git(repo, 'repack', '--geometric=2', '-d', '-q')
                git(repo, 'multi-pack-index', 'write')
            else:
                git(repo, 'repack', '-a', '-d', '-q')
            maintenance.append(dict(after=index, ms=round((time.perf_counter() - started) * 1000, 1),
                                    packs=len(list((repo / 'objects' / 'pack').glob('pack-*.pack')))))
    sample = random.Random(1).sample(pins, min(50, len(pins)))
    readable = all(subprocess.run(('git', '--git-dir', str(repo), 'cat-file', '-e', f'{pin}:manifest.json'),
                                  env=sanitized_git_env()).returncode == 0 for pin in sample)
    fsck = subprocess.run(('git', '--git-dir', str(repo), 'fsck', '--connectivity-only', '--no-progress'),
                          capture_output=True, env=sanitized_git_env()).returncode == 0
    quarter = len(saves) // 4

    def stats(values):
        return dict(n=len(values), median=round(statistics.median(values), 1),
                    p95=round(nearest_rank(values, .95), 1), max=round(max(values), 1))

    result = dict(policy=opts.policy, saves=len(saves), first_quarter=stats(saves[:quarter]),
                  last_quarter=stats(saves[-quarter:]), all=stats(saves),
                  maintenance=stats([m['ms'] for m in maintenance]) if maintenance else None,
                  maintenance_runs=maintenance[-3:],
                  final_packs=len(list((repo / 'objects' / 'pack').glob('pack-*.pack'))),
                  pins_readable_sample=readable, fsck_connectivity=fsck)
    opts.out.write_text(json.dumps(result, indent=2))
    print(json.dumps(result))


if __name__ == '__main__':
    main()
