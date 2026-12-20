#!/usr/bin/env python3
"""Kill real environment-Git retention mid-repack and verify exact-SHA recovery.

Usage: maintenance_interrupt.py PRIVATE_PARENT RECEIPTS OUT [--fractions F,...] [--pin LANG=REVISION]

PRIVATE_PARENT is a soak's ``BF_PATH_FOR_PRIVATE_GIT_LIVEHTML`` directory and
RECEIPTS a directory of ``<lang>.compile-receipt.json`` copies whose
``environment_git`` pins name its commits (the soak saves them before its
Git-disabled rollback clears the pins). Nothing
there is modified: for every language store the parent is APFS-cloned into
OUT, and all maintenance runs on the clones. Every store lives in the
installation's single ``mihr.git`` (refs per build root and language).

For each store:

1. a reference clone runs ``retain()`` uninterrupted (its duration sets the
   kill points) and recovers the receipt's pinned environment;
2. for each kill point (fractions of that duration) a fresh clone runs
   ``retain()`` in its own process group, which is killed with SIGKILL while
   ``git pack-refs`` or ``git repack`` works; the clone must then pass
   ``git fsck --full``, keep every pin it had (none is ever deleted: owner
   2026-12-19 23:25) and the receipt pin's exact SHA as a ref, verify it
   authoritatively and recover an environment identical (all document
   timestamps) to the reference;
3. a second ``retain()`` completes the interrupted maintenance, leaving one
   pack and every pin.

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
# Seconds allowed for one Git query, one APFS clone and one process listing.
COMMAND_TIMEOUT_SECONDS = 120

_RETAIN = r'''
import json, sys
sys.path.insert(0, sys.argv[1])
from pathlib import Path
from translations.environment_git import EnvironmentGit
parent, checkout, build, language, revision = sys.argv[2:7]
store = EnvironmentGit(Path(parent), Path(checkout), Path(build), language)
print(json.dumps(store.retain({revision}, minimum_packs=1)), flush=True)
'''

Identity = tuple[Path, Path, str]


def pinned_identity(parent: Path, revision: str) -> Identity | None:
    """Checkout, build root and language recorded in a pinned environment commit."""
    for repo in sorted(parent.glob('*/mihr.git')):
        shown = subprocess.run(['git', '--git-dir', str(repo), 'cat-file', 'blob', f'{revision}:manifest.json'],
                               capture_output=True, timeout=COMMAND_TIMEOUT_SECONDS, check=False)
        if shown.returncode == 0:
            manifest = json.loads(shown.stdout)
            return Path(manifest['checkout'][0]), Path(manifest['build'][0]), manifest['language']
    return None


def store_at(parent: Path, identity: Identity) -> EnvironmentGit:
    """Open the environment store of one identity under a (cloned) private parent."""
    checkout, build, language = identity
    return EnvironmentGit(parent, checkout, build, language)


def clone(parent: Path, destination: Path) -> None:
    """APFS-clone the private parent so maintenance never touches the original."""
    subprocess.run(['cp', '-c', '-R', '-P', str(parent), str(destination)], check=True,
                   timeout=COMMAND_TIMEOUT_SECONDS)
    os.chmod(destination, 0o700)


def facts(store: EnvironmentGit, pin: dict) -> dict:
    """Pins, packs, size and temporary files of one store, and whether the pin's exact SHA is a ref."""
    listed = store._git('for-each-ref', '--format=%(refname)', store.ref_prefix).stdout.decode().split()
    refs = [name for name in listed if name.startswith(store.ref_prefix + 'pin-')]
    packs = list((store.repo / 'objects' / 'pack').glob('pack-*.pack'))
    size = sum(path.stat().st_size for path in store.repo.rglob('*') if path.is_file())
    exact = store._git('show-ref', '--verify', '--hash', store.ref_prefix + 'pin-' + pin['revision'],
                       check=False).stdout.decode().strip() == pin['revision']
    temporary = [path for path in (store.repo / 'objects' / 'pack').glob('tmp_*') if path.is_file()]
    return dict(pins=len(refs), packs=len(packs), bytes=size, receipt_pin_exact=exact,
                temporary_files=len(temporary), temporary_bytes=sum(path.stat().st_size for path in temporary))


def recovered_state(store: EnvironmentGit, pin: dict) -> dict:
    """Verify the pin authoritatively and return every document's recovered timestamp."""
    store.verify_authoritative(pin)
    return dict(store.recover(pin['revision']).all_docs)


def run_retain(parent: Path, identity: Identity, pin: dict, kill_after: float | None = None) -> dict:
    """Run retention in its own process group, optionally killed with SIGKILL after *kill_after* seconds."""
    checkout, build, language = identity
    process = subprocess.Popen([sys.executable, '-B', '-c', _RETAIN, str(TOOLS), str(parent), str(checkout), str(build),
                                language, pin['revision']],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    _LIVE.append(process)
    started = time.monotonic()
    repacking = False
    if kill_after is not None:
        try:
            process.wait(timeout=kill_after)
        except subprocess.TimeoutExpired:
            pass
        if process.poll() is None:
            listed = subprocess.run(['ps', '-o', 'command=', '-g', str(process.pid)], capture_output=True, text=True,
                                    timeout=COMMAND_TIMEOUT_SECONDS, check=False).stdout
            repacking = any(command in listed for command in ('repack', 'pack-objects', 'pack-refs'))
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                # macOS refuses to signal a group whose leader has just exited (a zombie).
                if process.poll() is None:
                    raise
    out, err = process.communicate()
    _LIVE.remove(process)
    return dict(returncode=process.returncode, seconds=round(time.monotonic() - started, 3),
                killed_during_repack=repacking, result=out.strip(), stderr=err.strip()[-400:])


def protected_pin(parent: Path, receipt_path: Path, explicit: dict) -> tuple[Identity, dict] | None:
    """The receipt's (or an explicitly named) pin of this private parent, with its compiler identity."""
    language = receipt_path.name.split('.', 1)[0]
    pin = json.loads(receipt_path.read_text()).get('environment_git')
    if language in explicit:
        pin = dict(revision=explicit[language])
    if not pin:
        return None
    identity = pinned_identity(parent, pin['revision'])
    if identity is None or identity[2] != language:
        return None  # the receipt pins a commit of another private parent
    if 'compiler' not in pin:
        manifest = json.loads(next(iter(store_at(parent, identity)._blobs(pin['revision'], ['manifest.json']))))
        pin = dict(revision=pin['revision'], compiler=manifest['compiler'])
    if not facts(store_at(parent, identity), pin)['receipt_pin_exact']:
        return None
    return identity, pin


def interrupt_language(parent: Path, out: Path, identity: Identity, pin: dict, fractions: list[float]) -> dict:
    """Reference retention, then one killed and completed retention per kill point, each on its own clone."""
    language = identity[2]
    reference_parent = out / f'{language}-reference'
    clone(parent, reference_parent)
    reference = store_at(reference_parent, identity)
    before = facts(reference, pin)
    baseline = run_retain(reference_parent, identity, pin)
    if baseline['returncode'] != 0:
        raise SystemExit(f'reference retention failed: {baseline}')
    expected = recovered_state(reference, pin)
    baseline['fsck_ok'] = reference._git('fsck', '--full', '--no-dangling', check=False).returncode == 0
    rows = []
    for fraction in fractions:
        work_parent = out / f'{language}-kill-{fraction:g}'
        clone(parent, work_parent)
        store = store_at(work_parent, identity)
        killed = run_retain(work_parent, identity, pin, kill_after=baseline['seconds'] * fraction)
        after_kill = facts(store, pin)
        fsck = store._git('fsck', '--full', '--no-dangling', check=False)
        same = recovered_state(store, pin) == expected
        completed = run_retain(work_parent, identity, pin)
        rows.append(dict(fraction=fraction, kill=killed, after_kill=after_kill, fsck_ok=fsck.returncode == 0,
                         recovered_identical=same, completion=completed, final=facts(store, pin),
                         recovered_identical_after_completion=recovered_state(store, pin) == expected))
    return dict(receipt_revision=pin['revision'], documents=len(expected), before=before,
                reference=dict(retain=baseline, after=facts(reference, pin)), interrupted=rows)


def passed(report: dict) -> bool:
    """Every interrupted retention kept every pin, passed fsck and recovered the identical environment."""
    return bool(report) and all(
        row['fsck_ok'] and row['recovered_identical'] and row['recovered_identical_after_completion']
        and row['after_kill']['receipt_pin_exact'] and row['final']['packs'] == 1
        and row['after_kill']['pins'] == row['final']['pins'] == value['before']['pins']
        for value in report.values() for row in value['interrupted'])


def main() -> int:
    """Interrupt retention on clones of every pinned store and write the evidence report."""
    parser = argparse.ArgumentParser()
    parser.add_argument('parent', type=Path)
    parser.add_argument('receipts', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--fractions', default='0.2,0.5,0.8,0.95')
    parser.add_argument('--pin', action='append', default=[], metavar='LANG=REVISION',
                        help='protect this retained commit instead of the receipt pin (for example the last '
                             'pin of a run whose receipt a later native build replaced)')
    opts = parser.parse_args()
    explicit = dict(item.split('=', 1) for item in opts.pin)
    parent = opts.parent.resolve()
    opts.out.mkdir(parents=True, exist_ok=True)
    fractions = [float(value) for value in opts.fractions.split(',')]
    report = {}
    for receipt_path in sorted(opts.receipts.glob('*.compile-receipt.json')):
        found = protected_pin(parent, receipt_path, explicit)
        if found is not None:
            identity, pin = found
            report[identity[2]] = interrupt_language(parent, opts.out, identity, pin, fractions)
    (opts.out / 'maintenance-interrupt.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    return 0 if passed(report) else 1


def cleanup() -> None:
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
