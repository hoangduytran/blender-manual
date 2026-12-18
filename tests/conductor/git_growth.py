#!/usr/bin/env python3
"""Measure how the environment Git store's per-save cost grows with saves.

Replays the store's exact per-save command sequence (``EnvironmentGit._commit``
with ``retain=True``: fast-import into its own pack, update-ref HEAD, a pin
ref per save, delete the staging ref; same ``-c`` options, same fsync
settings) in a scratch bare repository, and times each Git process. Every
*every* saves it also times the same save on copies of the store after one
remedy each:

* ``midx``       ``git multi-pack-index write`` (what ``maintain()`` does);
* ``pack-refs``  ``git pack-refs --all`` (pin refs into packed-refs);
* ``repack``     ``git repack -a -d`` (what ``retain()`` does, without
                 dropping pins);
* ``both``       pack-refs then repack.

Payload: a fixed-size record like the soak's (about 8.8 KB per save), so only
the store's history grows. Output: one JSON line per measurement.

Usage: git_growth.py SCRATCH_DIR OUT.jsonl [--saves 1200] [--every 200]
``cleanup()`` moves nothing outside SCRATCH_DIR; SCRATCH_DIR must be new.
"""

import argparse
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))

from translations.environment_git import LEGACY_HEAD as HEAD  # noqa: E402
from translations.git_commands import sanitized_git_env  # noqa: E402
from translations.private_git import ZERO  # noqa: E402

OPTIONS = ('-c', 'core.fsync=all', '-c', 'core.fsyncMethod=fsync', '-c', 'core.logAllRefUpdates=false',
           '-c', 'core.hooksPath=' + os.devnull, '-c', 'gc.auto=0', '-c', 'maintenance.auto=false',
           '-c', 'fastimport.unpackLimit=0')


def git(repo, *args, data=None):
    started = time.perf_counter()
    usage = os.times()
    result = subprocess.run(('git', '--git-dir', str(repo), *OPTIONS, *args), input=data,
                            capture_output=True, env=sanitized_git_env(), timeout=300)
    after = os.times()
    if result.returncode:
        raise RuntimeError(result.stderr.decode(errors='replace'))
    return result.stdout, (time.perf_counter() - started) * 1000, (
        (after.children_user + after.children_system) - (usage.children_user + usage.children_system)) * 1000


def save(repo, index, parent):
    staging = f'refs/mihr/{uuid.uuid4().hex}'
    payload = (f'record {index} '.encode() * 700)[:8800]
    body = [f'commit {staging}\nmark :1\ncommitter Manual LiveHTML <livehtml@localhost> {int(time.time())} +0000\n'
            .encode(), b'data 12\nEnvironment\n']
    if parent != ZERO:
        body.append(f'from {parent}\n'.encode())
    body += [f'M 100644 inline manifest.json\ndata {len(payload)}\n'.encode(), payload, b'\n',
             b'\nget-mark :1\n', b'done\n']
    timings = {}
    out, timings['fast_import'], cpu = git(repo, 'fast-import', '--quiet', '--done', '--depth=0', data=b''.join(body))
    revision = out.decode().strip()
    _, timings['update_head'], cpu2 = git(repo, 'update-ref', '--no-deref', HEAD, revision, parent)
    _, timings['pin_ref'], cpu3 = git(repo, 'update-ref', '--no-deref', 'refs/mihr/pin-' + revision, revision, ZERO)
    _, timings['drop_staging'], cpu4 = git(repo, 'update-ref', '-d', staging)
    timings['total'] = sum(timings.values())
    timings['cpu'] = cpu + cpu2 + cpu3 + cpu4
    return revision, timings


def probe(repo, index, parent, repeats=5):
    """Median timings of *repeats* saves on a copy (the copy is moved aside, not reused)."""
    rows = []
    for _ in range(repeats):
        parent, timings = save(repo, index, parent)
        rows.append(timings)
    return {key: round(statistics.median(row[key] for row in rows), 1) for key in rows[0]}


def facts(repo):
    packs = list((repo / 'objects' / 'pack').glob('pack-*.pack'))
    loose_refs = sum(1 for _ in (repo / 'refs' / 'mihr').glob('*')) if (repo / 'refs' / 'mihr').is_dir() else 0
    return dict(packs=len(packs), loose_refs=loose_refs,
                midx=(repo / 'objects' / 'pack' / 'multi-pack-index').is_file(),
                packed_refs=(repo / 'packed-refs').is_file())


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('scratch', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--saves', type=int, default=1200)
    parser.add_argument('--every', type=int, default=200)
    opts = parser.parse_args()
    scratch = opts.scratch.resolve()
    scratch.mkdir(parents=False, exist_ok=False)
    (scratch / '.git-growth-owned').touch()
    repo = scratch / 'store.git'
    subprocess.run(('git', 'init', '--bare', '-q', '--initial-branch=environment', str(repo)), check=True,
                   env=sanitized_git_env())
    head = ZERO
    output = opts.out.open('a')
    window = []
    for index in range(1, opts.saves + 1):
        head, timings = save(repo, index, head)
        window.append(timings)
        if index % opts.every == 0 or index == 1:
            row = dict(kind='live', saves=index, **facts(repo),
                       median={key: round(statistics.median(t[key] for t in window[-50:]), 1) for key in timings})
            output.write(json.dumps(row) + '\n')
            for remedy, commands in (('midx', [('multi-pack-index', 'write')]),
                                     ('pack-refs', [('pack-refs', '--all')]),
                                     ('repack', [('repack', '-a', '-d', '-q')]),
                                     ('both', [('pack-refs', '--all'), ('repack', '-a', '-d', '-q')])):
                copy = scratch / f'copy-{index}-{remedy}.git'
                shutil.copytree(repo, copy)
                started = time.perf_counter()
                for command in commands:
                    git(copy, *command)
                remedy_ms = (time.perf_counter() - started) * 1000
                measured = probe(copy, index, head)
                output.write(json.dumps(dict(kind=remedy, saves=index, remedy_ms=round(remedy_ms, 1),
                                             **facts(copy), median=measured)) + '\n')
                output.flush()
                shutil.move(copy, scratch / 'superseded' / copy.name) if (scratch / 'superseded').is_dir() \
                    else (scratch / 'superseded').mkdir() or shutil.move(copy, scratch / 'superseded' / copy.name)
            print(json.dumps(row), flush=True)
    output.close()


if __name__ == '__main__':
    main()
