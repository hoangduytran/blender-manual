"""Measure the two durability policies on a real volume (owner 18:52 UTC).

For each folder given (a scratch folder on each APFS drive under test):

1. one write + sync of 4 KiB and of 1 MiB, under ``standard`` (fsync) and
   ``strict`` (F_FULLFSYNC), through ``common.durability.sync_fd``;
2. one ``git fast-import`` of a blob of the size of a Sphinx environment
   pickle (5.9 MB by default) with our Git settings, under
   ``core.fsyncMethod=fsync`` and ``core.fsyncMethod=writeout-only``. If
   Git's ``fsync`` method uses F_FULLFSYNC on macOS, it costs about what
   ``strict`` costs here and ``writeout-only`` about what ``standard`` costs.

Run with nothing else competing for the drives. Every folder is a new
temporary folder inside the given one, removed by :func:`cleanup` (also on
an exception or KeyboardInterrupt; not on SIGKILL).

    python3 tests/conductor/durability_benchmark.py DIR [DIR ...] [--rounds 20] [--git-bytes 5900000]
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'tools'))
from common import durability  # noqa: E402
from translations.git_commands import GIT_CONFIG, sanitized_git_env  # noqa: E402

OWNED: list[Path] = []


def cleanup() -> None:
    """Remove the temporary folders this run created, and nothing else."""
    while OWNED:
        folder = OWNED.pop()
        if folder.is_dir() and folder.name.startswith('durability-bench-'):
            shutil.rmtree(folder)


def timed_sync(folder: Path, size: int, mode: str, rounds: int) -> list[float]:
    os.environ[durability.ENV_DURABILITY] = mode
    data = os.urandom(size)
    times = []
    for index in range(rounds):
        path = folder / f'{mode}-{size}-{index}'
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            os.write(fd, data)
            started = time.perf_counter()
            durability.sync_fd(fd)
            times.append((time.perf_counter() - started) * 1000)
        finally:
            os.close(fd)
    return times


def timed_git(folder: Path, size: int, method: str, rounds: int) -> list[float]:
    repo = folder / f'git-{method}'
    env = sanitized_git_env()
    subprocess.run(['git', 'init', '-q', '--bare', str(repo)], check=True, env=env)
    config = [item for setting in GIT_CONFIG for item in ('-c', setting)]
    config = [item.replace('core.fsyncMethod=fsync', f'core.fsyncMethod={method}') for item in config]
    times = []
    for index in range(rounds):
        blob = os.urandom(size)  # incompressible and new each round: a full object write
        stream = b'blob\nmark :1\ndata %d\n' % len(blob) + blob + (
            b'\ncommit refs/heads/bench%d\nmark :2\ncommitter b <b> 0 +0000\ndata 1\nx\n'
            b'M 100644 :1 env.pickle\n\n' % index)
        started = time.perf_counter()
        subprocess.run(['git', *config, '--git-dir', str(repo), 'fast-import', '--quiet'],
                       input=stream, check=True, env=env)
        times.append((time.perf_counter() - started) * 1000)
    return times


def summary(times: list[float]) -> dict:
    ordered = sorted(times)
    return {'n': len(times), 'median_ms': round(statistics.median(times), 2),
            'p90_ms': round(ordered[int(0.9 * (len(ordered) - 1))], 2), 'min_ms': round(ordered[0], 2)}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('folders', nargs='+', type=Path)
    parser.add_argument('--rounds', type=int, default=20)
    parser.add_argument('--git-rounds', type=int, default=10)
    parser.add_argument('--git-bytes', type=int, default=5_900_000)
    args = parser.parse_args()
    results = {}
    try:
        for base in args.folders:
            folder = Path(tempfile.mkdtemp(prefix='durability-bench-', dir=base))
            OWNED.append(folder)
            row = results[str(base)] = {}
            for size in (4096, 1 << 20):
                for mode in durability.POLICIES:
                    row[f'sync {mode} {size} B'] = summary(timed_sync(folder, size, mode, args.rounds))
            for method in ('fsync', 'writeout-only'):
                row[f'git fast-import {method} {args.git_bytes} B'] = summary(
                    timed_git(folder, args.git_bytes, method, args.git_rounds))
            print(json.dumps({str(base): row}, indent=1), flush=True)
    finally:
        cleanup()
    return 0


if __name__ == '__main__':
    sys.exit(main())
