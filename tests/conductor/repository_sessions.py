#!/usr/bin/env python3
"""Qualify the single private MIHR repository across successive LiveHTML sessions.

Usage: repository_sessions.py CHECKOUT OUT [--build-root build/tests] [--english RST]

CHECKOUT is the Reduced Manual (an owned fixture with a completed build).
Sessions run one after another with ``launcher.py liveall`` and the soak's
switches, all sharing OUT/private as ``BF_PATH_FOR_PRIVATE_GIT_LIVEHTML``:

1. vi                 first registration
2. en,vi,fr           fr registered; unchanged vi makes no commit
   (English file edited while no session runs)
3. fr                 records the English change for fr only; vi untouched
4. fr                 restart with nothing changed: no commit
5. vi                 picks up the English change made while it was inactive
   (English file restored)
6. vi, Git disabled   the repository is not touched
7. vi                 records the restored English file

After each session the repository is read directly (refs, commit counts,
pending paths, storage, lock-wait log lines, durable acknowledgements).
Results go to OUT/repository-sessions.json; exit status 0 only if every
expectation holds.

The edited English file and the catalogues are checked against their
original SHA-256 at the end. ``cleanup()`` stops the LiveHTML process group
this tool started (SIGINT, then SIGKILL after a timeout) and restores the
English file from the bytes read at start; it cannot run if this tool is
itself killed with SIGKILL.
"""

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

TOOLS = Path(__file__).resolve().parents[2] / 'tools'
sys.path.insert(0, str(TOOLS))
from translations.mihr_repository import MihrRepository, build_key  # noqa: E402

FLAGS = ('BF_LIVEHTML_MIHR', 'BF_LIVEHTML_MIHR_FRAGMENT', 'BF_LIVEHTML_MIHR_AUTHORITATIVE',
         'BF_LIVEHTML_MIHR_GROUPED', 'BF_LIVEHTML_MIHR_MULTIDOC', 'BF_LIVEHTML_MIHR_SYNC_FIND',
         'BF_LIVEHTML_INCREMENTAL_RECOVERY', 'BF_LIVEHTML_MIHR_DOM', 'BF_LIVEHTML_FAST',
         'BF_LIVEHTML_MIHR_MARKERS', 'BF_LIVEHTML_PARALLEL_LANGUAGES')
GIT_FLAGS = ('BF_LIVEHTML_ENVIRONMENT_GIT', 'BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE')
ACK = re.compile(r'MIHR durable acknowledgement (\S+) ([0-9a-f]+) created=(True|False) '
                 r'visible_to_durable_ms=([0-9.]+) capture_to_durable_ms=([0-9.]+)')
LOCK_WAIT = re.compile(r'MIHR repository lock wait (\S+) (shared|exclusive) ([0-9.]+) ms')
READY_TIMEOUT_SECONDS = 1800
SETTLE_SECONDS = 5
STOP_TIMEOUT_SECONDS = 120
POLL_SECONDS = 0.2
EDIT_MARKER = b'\n.. MIHR repository sessions qualification (temporary edit)\n'
SESSIONS = (
    ('1-first', 'vi', True, None),
    ('2-all', 'en,vi,fr', True, 'edit'),
    ('3-fr-english-changed', 'fr', True, None),
    ('4-fr-restart', 'fr', True, None),
    ('5-vi-catches-up', 'vi', True, 'restore'),
    ('6-vi-git-disabled', 'vi', False, None),
    ('7-vi-restored', 'vi', True, None),
)

_LIVE = []
_RESTORE = {}


def digest(path: Path) -> str:
    """SHA-256 of one file's bytes."""
    return sha256(path.read_bytes()).hexdigest()


def free_port() -> int:
    """A local TCP port that is free now."""
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def http_ok(port: int, path: str) -> bool:
    """Whether the LiveHTML server answers *path* with HTTP 200."""
    try:
        with urlopen(f'http://127.0.0.1:{port}{path}', timeout=10) as response:
            return response.status == 200
    except OSError:
        return False


def run_session(opts: argparse.Namespace, label: str, langs: str, git_enabled: bool) -> tuple[str, float]:
    """Start LiveHTML for *langs*, wait until startup is recorded, stop it; return its log."""
    env = {**os.environ, 'BF_MANAGED_BUILD': '1', 'BF_NO_TOUCH_RST': '1', 'PYTHONDONTWRITEBYTECODE': '1',
           'BF_PATH_FOR_PRIVATE_GIT_LIVEHTML': str(opts.out / 'private')}
    env.update(dict.fromkeys(FLAGS, '1'))
    env.update(dict.fromkeys(GIT_FLAGS, '1' if git_enabled else '0'))
    port = free_port()
    log_path = opts.out / f'session-{label}.log'
    first = next(code for code in langs.split(',') if code != 'en')
    with log_path.open('w') as stream:
        process = subprocess.Popen(
            [sys.executable, '-B', str(opts.checkout / 'tools' / 'launcher.py'), 'liveall',
             '--build-root', opts.build_root, '--langs', langs, '--jobs', 'auto', '--local', '--no-open',
             '--port', str(port)],
            cwd=opts.checkout, env=env, stdout=stream, stderr=subprocess.STDOUT, start_new_session=True)
    _LIVE.append(process)
    started = time.monotonic()
    try:
        deadline = started + READY_TIMEOUT_SECONDS
        while not http_ok(port, f'/{first}/index.html'):
            if process.poll() is not None:
                raise RuntimeError(f'LiveHTML exited {process.returncode} during session {label}')
            if time.monotonic() > deadline:
                raise TimeoutError(f'session {label} not ready')
            time.sleep(POLL_SECONDS)
        ready = time.monotonic() - started
        # Startup snapshots are recorded after the first generation is
        # visible: wait until no acknowledgement arrives for SETTLE_SECONDS.
        seen, quiet_since = -1, time.monotonic()
        while time.monotonic() - quiet_since < SETTLE_SECONDS and time.monotonic() < deadline:
            count = len(ACK.findall(log_path.read_text(errors='replace')))
            if count != seen:
                seen, quiet_since = count, time.monotonic()
            time.sleep(POLL_SECONDS)
    finally:
        stop(process)
    return log_path.read_text(errors='replace'), round(ready, 2)


def stop(process: subprocess.Popen) -> None:
    """Interrupt the LiveHTML process group, then kill it if it does not stop in time."""
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGINT)
        try:
            process.wait(STOP_TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(STOP_TIMEOUT_SECONDS)
    if process in _LIVE:
        _LIVE.remove(process)


def repository_facts(repository: MihrRepository, build: str) -> dict:
    """Registered languages, observed and published source commits, commit counts, refs and size."""
    facts = {'languages': [], 'observed': {}, 'published': {}, 'commits': {}}
    if not repository.repo.is_dir():
        return facts
    facts['languages'] = repository.languages()
    for code in facts['languages']:
        observed, published = repository.state(code, build)
        facts['observed'][code], facts['published'][code] = observed, published
        count = repository._git('rev-list', '--count', observed).stdout.decode().strip()
        facts['commits'][code] = int(count)
    facts['refs'] = len(repository._git('for-each-ref', '--format=%(refname)').stdout.split())
    facts['bytes'] = sum(path.stat().st_size for path in repository.repo.rglob('*') if path.is_file())
    return facts


def stores(parent: Path) -> list[str]:
    """Every Git repository under the private parent (must be the one mihr.git)."""
    return sorted(str(path.relative_to(parent)) for path in parent.rglob('*.git')
                  if path.is_dir() and '.migrated-' not in path.name)


def session_record(label: str, langs: str, git_enabled: bool, text: str, ready: float,
                   facts: dict, before: dict) -> dict:
    """One session's acknowledgements, lock waits, failures and new commits per language."""
    acks = [dict(language=m[0], commit=m[1], created=m[2] == 'True', visible_to_durable_ms=float(m[3]),
                 capture_to_durable_ms=float(m[4])) for m in ACK.findall(text)]
    waits = [dict(lock=m[0], kind=m[1], ms=float(m[2])) for m in LOCK_WAIT.findall(text)]
    new_commits = {code: facts['commits'].get(code, 0) - before['commits'].get(code, 0)
                   for code in facts['commits']}
    return dict(label=label, langs=langs, git_enabled=git_enabled, ready_s=ready, acknowledgements=acks,
                lock_waits=waits, failures=text.count('MIHR repository could not record'),
                new_commits=new_commits, repository=facts)


def expectations(records: list[dict], english: str) -> dict[str, bool]:
    """Name -> bool for every qualification expectation."""
    by = {record['label']: record for record in records}
    r1, r2, r3, r4, r5, r6, r7 = (by[label] for label, *_ in SESSIONS)

    def obs(record: dict, code: str) -> str | None:
        """The observed source commit of *code* after *record*'s session."""
        return record['repository']['observed'].get(code)

    return {
        'first session registers vi and not fr': 'vi' in r1['repository']['languages']
        and 'fr' not in r1['repository']['languages'],
        'all-language session registers fr': 'fr' in r2['repository']['languages'],
        'unchanged vi makes no commit': obs(r2, 'vi') == obs(r1, 'vi'),
        'English change recorded for active fr': r3['new_commits'].get('fr', 0) >= 1
        and english in r3['pending_vs_previous'].get('fr', []),
        'inactive vi untouched while English changed': obs(r3, 'vi') == obs(r2, 'vi')
        and obs(r4, 'vi') == obs(r2, 'vi'),
        'restart with nothing changed makes no commit': obs(r4, 'fr') == obs(r3, 'fr'),
        'vi catches up with the English change': r5['new_commits'].get('vi', 0) >= 1
        and english in r5['pending_vs_previous'].get('vi', []),
        'every active language published': all(
            record['repository']['published'].get(code) == record['repository']['observed'].get(code)
            for record in records if record['git_enabled'] for code in record['langs'].split(',')
            if code in record['repository']['observed']),
        'Git-disabled session leaves the repository untouched':
        r6['repository'] == r5['repository'] and not r6['acknowledgements'],
        'restored English file recorded for vi': r7['new_commits'].get('vi', 0) >= 1,
        'no failed records': not any(record['failures'] for record in records),
        'one repository only': all(record['stores'] == [record['stores'][0]] for record in records
                                   if record['stores']) and records[-1]['stores'][0].endswith('mihr.git'),
    }


def pending_vs(repository: MihrRepository, before: dict, after: dict) -> dict[str, list[str]]:
    """Paths changed per language between two sessions' observed commits."""
    changed = {}
    for code, commit in after['observed'].items():
        previous = before['observed'].get(code)
        if previous and previous != commit:
            listed = repository._git('diff', '--name-only', '--no-renames', '-z', previous, commit).stdout
            changed[code] = sorted(name for name in listed.decode().split('\0') if name)
    return changed


def run_sessions(opts: argparse.Namespace, repository: MihrRepository, build: str, english: Path) -> list[dict]:
    """Run every session in order, editing or restoring the English file between them."""
    records, before = [], repository_facts(repository, build)
    for label, langs, git_enabled, change in SESSIONS:
        text, ready = run_session(opts, label, langs, git_enabled)
        facts = repository_facts(repository, build)
        record = session_record(label, langs, git_enabled, text, ready, facts, before)
        record['pending_vs_previous'] = pending_vs(repository, before, facts) if before['languages'] else {}
        record['stores'] = stores(opts.out / 'private')
        records.append(record)
        print(json.dumps({key: record[key] for key in ('label', 'ready_s', 'new_commits', 'failures')}),
              flush=True)
        before = facts
        if change == 'edit':
            english.write_bytes(_RESTORE[english] + EDIT_MARKER)
        elif change == 'restore':
            english.write_bytes(_RESTORE[english])
    return records


def main() -> int:
    """Run the seven sessions against one private parent and write the qualification report."""
    parser = argparse.ArgumentParser()
    parser.add_argument('checkout', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--build-root', default='build/tests')
    parser.add_argument('--english', default='tests/manual/interface/undo_redo.rst',
                        help='English source edited between sessions 2 and 3, restored before 6')
    opts = parser.parse_args()
    opts.checkout, opts.out = opts.checkout.resolve(), opts.out.resolve()
    opts.out.mkdir(parents=True, exist_ok=True)
    (opts.out / 'private').mkdir(mode=0o700, exist_ok=True)
    english = opts.checkout / opts.english
    catalogues = sorted((opts.checkout / 'tests' / 'locale').glob('*/LC_MESSAGES/blender_manual.po'))
    originals = {str(path): digest(path) for path in [english, *catalogues]}
    _RESTORE[english] = english.read_bytes()
    repository = MihrRepository((opts.out / 'private'), opts.checkout)
    build = build_key(opts.checkout / opts.build_root)
    records = run_sessions(opts, repository, build, english)
    english_path = Path(opts.english).as_posix()
    checks = expectations(records, english_path)
    final = {path: digest(Path(path)) for path in originals}
    checks['sources and catalogues unchanged at the end'] = final == originals
    report = dict(build=build, english=english_path, sessions=records, checks=checks)
    (opts.out / 'repository-sessions.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(checks, indent=2))
    return 0 if all(checks.values()) else 1


def cleanup() -> None:
    """Stop the LiveHTML process group this tool started and put the English file back."""
    for process in list(_LIVE):
        try:
            stop(process)
        except ProcessLookupError:
            pass
    for path, data in _RESTORE.items():
        if path.read_bytes() != data:
            path.write_bytes(data)


if __name__ == '__main__':
    try:
        sys.exit(main())
    finally:
        cleanup()
