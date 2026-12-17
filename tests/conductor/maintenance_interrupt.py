#!/usr/bin/env python3
"""Kill real environment-Git retention mid-repack and verify exact-SHA recovery.

Usage: maintenance_interrupt.py PRIVATE_PARENT RECEIPTS OUT [--keep 16]

PRIVATE_PARENT is a soak's ``BF_PATH_FOR_PRIVATE_GIT_LIVEHTML`` directory and
RECEIPTS a directory of ``<lang>.compile-receipt.json`` copies whose
``environment_git`` pins name its commits (the soak saves them before its
Git-disabled rollback clears the pins). Nothing
there is modified: for every language store the parent is APFS-cloned into
OUT, and all maintenance runs on the clones.

For each store:

1. a reference clone runs ``retain()`` uninterrupted (its duration sets the
   kill points) and recovers the receipt's pinned environment;
2. for each kill point (fractions of that duration) a fresh clone runs
   ``retain()`` in its own process group, which is killed with SIGKILL while
   ``git repack`` works; the clone must then pass ``git fsck --full``, keep
   the receipt pin's exact SHA as a ref, verify it authoritatively and recover
   an environment identical (all document timestamps) to the reference;
3. a second ``retain()`` completes the interrupted maintenance, leaving one
   pack and at most *keep* pins plus the protected pin.

Results go to OUT/maintenance-interrupt.json. ``cleanup()`` kills only the
process group this tool started if it is still running; the clones stay as
evidence.
"""

import argparse
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

TOOLS = Path(__file__).resolve().parents[2] / 'tools'
sys.path.insert(0, str(TOOLS))
from translations.environment_git import EnvironmentGit  # noqa: E402

_LIVE = []

_RETAIN = r'''
import json, sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from translations.environment_git import EnvironmentGit
store = EnvironmentGit.__new__(EnvironmentGit)
repo = Path(sys.argv[2])
store.parent, store.checkout_dir, store.build_dir = repo.parents[2], repo.parents[1], repo.parent
store.repo, store.lock_file = repo, repo.parent / f'.{repo.name.removesuffix(".git")}.lock'
manifest = json.loads(next(iter(store._blobs(sys.argv[3], ['manifest.json']))))
store.identity = {key: manifest[key] for key in ('schema', 'checkout', 'build', 'language')}
print(json.dumps(store.retain({sys.argv[3]}, keep=int(sys.argv[4]), minimum_packs=1)), flush=True)
'''


def store_at(repo: Path):
    store = EnvironmentGit.__new__(EnvironmentGit)
    store.parent, store.checkout_dir, store.build_dir = repo.parents[2], repo.parents[1], repo.parent
    store.repo, store.lock_file = repo, repo.parent / f'.{repo.name.removesuffix(".git")}.lock'
    # The store's identity (schema, checkout, build root, language) as the
    # pinned commit records it; EnvironmentGit derives the same from paths.
    head = store._git('rev-parse', 'HEAD', check=False).stdout.decode().strip()
    if head:
        manifest = json.loads(next(iter(store._blobs(head, ['manifest.json']))))
        store.identity = {key: manifest[key] for key in ('schema', 'checkout', 'build', 'language')}
    return store


def clone(parent: Path, destination: Path):
    subprocess.run(['cp', '-c', '-R', '-P', str(parent), str(destination)], check=True)
    os.chmod(destination, 0o700)


def facts(store, pin):
    refs = store._git('for-each-ref', '--format=%(objectname)', 'refs/mihr/').stdout.decode().split()
    packs = list((store.repo / 'objects' / 'pack').glob('pack-*.pack'))
    size = sum(path.stat().st_size for path in store.repo.rglob('*') if path.is_file())
    exact = store._git('show-ref', '--verify', '--hash', 'refs/mihr/pin-' + pin['revision'],
                       check=False).stdout.decode().strip() == pin['revision']
    temporary = [path for path in (store.repo / 'objects' / 'pack').glob('tmp_*') if path.is_file()]
    return dict(pins=len(refs), packs=len(packs), bytes=size, receipt_pin_exact=exact,
                temporary_files=len(temporary), temporary_bytes=sum(path.stat().st_size for path in temporary))


def recovered_state(store, pin):
    store.verify_authoritative(pin)
    return dict(store.recover(pin['revision']).all_docs)


def run_retain(repo, pin, keep, kill_after=None):
    process = subprocess.Popen([sys.executable, '-B', '-c', _RETAIN, str(TOOLS), str(repo), pin['revision'], str(keep)],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    _LIVE.append(process)
    started = time.monotonic()
    repacking = False
    if kill_after is not None:
        deadline = started + kill_after
        while process.poll() is None and time.monotonic() < deadline:
            time.sleep(.002)
        if process.poll() is None:
            listed = subprocess.run(['ps', '-o', 'command=', '-g', str(process.pid)], capture_output=True, text=True).stdout
            repacking = 'repack' in listed or 'pack-objects' in listed
            os.killpg(process.pid, signal.SIGKILL)
    out, err = process.communicate()
    _LIVE.remove(process)
    return dict(returncode=process.returncode, seconds=round(time.monotonic() - started, 3),
                killed_during_repack=repacking, result=out.strip(), stderr=err.strip()[-400:])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('parent', type=Path)
    parser.add_argument('receipts', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--keep', type=int, default=16)
    parser.add_argument('--fractions', default='0.2,0.5,0.8,0.95')
    parser.add_argument('--pin', action='append', default=[], metavar='LANG=REVISION',
                        help='protect this retained commit instead of the receipt pin (for example the last '
                             'pin of a run whose receipt a later native build replaced)')
    opts = parser.parse_args()
    explicit = dict(item.split('=', 1) for item in opts.pin)
    parent = opts.parent.resolve()
    opts.out.mkdir(parents=True, exist_ok=True)
    report = {}
    for repo in sorted(parent.glob('*/*/*.git')):
        language = repo.name.removesuffix('.git')
        receipt_path = opts.receipts / f'{language}.compile-receipt.json'
        pin = json.loads(receipt_path.read_text()).get('environment_git') if receipt_path.is_file() else None
        if language in explicit:
            manifest = json.loads(next(iter(store_at(repo)._blobs(explicit[language], ['manifest.json']))))
            pin = dict(revision=explicit[language], compiler=manifest['compiler'])
        if not pin or not facts(store_at(repo), pin)['receipt_pin_exact']:
            continue  # this store is not the one the receipt pins (another root, or no Git pin)
        relative = repo.relative_to(parent)
        rows = []
        reference_parent = opts.out / f'{language}-reference'
        clone(parent, reference_parent)
        reference = store_at(reference_parent / relative)
        before = facts(reference, pin)
        baseline = run_retain(reference.repo, pin, opts.keep)
        if baseline['returncode'] != 0:
            raise SystemExit(f'reference retention failed: {baseline}')
        expected = recovered_state(reference, pin)
        baseline['fsck_ok'] = reference._git('fsck', '--full', '--no-dangling', check=False).returncode == 0
        duration = baseline['seconds']
        for fraction in map(float, opts.fractions.split(',')):
            work_parent = opts.out / f'{language}-kill-{fraction:g}'
            clone(parent, work_parent)
            store = store_at(work_parent / relative)
            killed = run_retain(store.repo, pin, opts.keep, kill_after=duration * fraction)
            after_kill = facts(store, pin)
            fsck = store._git('fsck', '--full', '--no-dangling', check=False)
            same = recovered_state(store, pin) == expected
            completed = run_retain(store.repo, pin, opts.keep)
            final = facts(store, pin)
            rows.append(dict(fraction=fraction, kill=killed, after_kill=after_kill, fsck_ok=fsck.returncode == 0,
                             recovered_identical=same, completion=completed, final=final,
                             recovered_identical_after_completion=recovered_state(store, pin) == expected))
        report[language] = dict(receipt_revision=pin['revision'], documents=len(expected), before=before,
                                reference=dict(retain=baseline, after=facts(reference, pin)), interrupted=rows)
    (opts.out / 'maintenance-interrupt.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    ok = all(row['fsck_ok'] and row['recovered_identical'] and row['recovered_identical_after_completion']
             and row['after_kill']['receipt_pin_exact'] and row['final']['packs'] == 1
             and row['final']['pins'] <= opts.keep + 1
             for value in report.values() for row in value['interrupted'])
    return 0 if ok and report else 1


def cleanup():
    """Kill the retention process group this tool started, if one is still running."""
    for process in list(_LIVE):
        if process.poll() is None:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()


if __name__ == '__main__':
    try:
        sys.exit(main())
    finally:
        cleanup()
