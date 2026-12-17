#!/usr/bin/env python3
"""Recoverable, resumable benchmark transactions for the Full Manual harness.

Why: the harness (``bench/matrix.sh``) moves the fixture's warm root aside,
overlays candidate code, and restores both only if it reaches its own restore
step. A killed run leaves the fixture displaced (17 Dec 2026). A shell trap or
``finally`` cannot run after SIGKILL, so recovery must not depend on them.

How:

* ``prepare-fixture ORIGINAL CLONE`` makes an owned APFS clone of the shared
  fixture once. Benchmarks only ever displace the clone; the shared fixture is
  never mutated. Run one native build in the clone afterwards to re-anchor it
  (``normalize`` does that and then records the baseline). Transaction state
  lives beside the clone in ``<clone>.conductor-bench/`` because the harness
  refuses to write output inside the checkout it benchmarks.
* Every run first writes a manifest under ``<clone>.conductor-bench/runs/``
  (atomic write and fsync) recording the clone's root identity, PO checksums,
  RST digest and the run's lanes, *before* the first mutation, and advances it
  after each lane.
* ``run`` refuses to start while any manifest is unfinished, while the clone's
  root identity differs from its baseline, or while the shared fixture differs
  from the identity recorded at preparation.
* ``recover`` is idempotent and works from the manifest and the filesystem
  alone: it finds the displaced warm root by its recorded identity, moves the
  interrupted root and benchmark-only files aside (never deletes), restores the
  backed-up files and verifies identity, PO and RST. It refuses while a lock or
  live recorded process still uses the root.
* ``run --detach`` runs the lanes in a new session (``os.setsid``) so the
  agent's process group can end without killing it; progress, PID and exit
  status are in the manifest. ``run --resume RUN_ID`` continues with the lanes
  not yet completed.

``cleanup()`` removes nothing: interrupted outputs are evidence.
"""

from __future__ import annotations

import argparse
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import time
import uuid

STATE_SUFFIX = '.conductor-bench'  # sibling of the clone: the harness refuses output inside its checkout


def state_dir(clone: Path) -> Path:
    clone = Path(clone).resolve()
    return clone.parent / (clone.name + STATE_SUFFIX)
OWNED = '.conductor-fixture-owned'
FINAL = {'finished', 'recovered'}
ROOT = 'author-preview'


# ----- small durable helpers ----------------------------------------------------

def write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    staging = path.with_name(f'.{path.name}.{os.getpid()}.tmp')
    with open(staging, 'w') as stream:
        json.dump(data, stream, indent=2, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(staging, path)
    fd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def identity(path: Path) -> list[int]:
    info = os.lstat(path)
    return [info.st_dev, info.st_ino]


def digest_files(paths) -> dict[str, str]:
    return {str(path): sha256(Path(path).read_bytes()).hexdigest() for path in paths}


def rst_digest(manual: Path) -> str:
    total = sha256()
    for path in sorted(manual.rglob('*')):
        if path.is_file() and path.name.endswith(('.rst', '.rst.frag')):
            total.update(path.relative_to(manual).as_posix().encode() + b'\0' + sha256(path.read_bytes()).digest())
    return total.hexdigest()


def po_files(fixture: Path):
    return sorted((fixture / 'locale').glob('*/LC_MESSAGES/blender_manual.po'))


def snapshot(fixture: Path) -> dict:
    return dict(root_identity=identity(fixture / ROOT),
                po=digest_files(po_files(fixture)),
                rst=rst_digest(fixture / 'manual'))


def pid_alive(pid) -> bool:
    if not pid:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def root_locked(root: Path) -> str | None:
    """Return the name of a lock held on *root*, or None."""
    for name in ('.stage6-session.lock', '.manual-warm-benchmark.lock'):
        try:
            handle = os.open(root / name, os.O_RDWR | os.O_NOFOLLOW)
        except FileNotFoundError:
            continue
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(handle, fcntl.LOCK_UN)
        except BlockingIOError:
            return name
        finally:
            os.close(handle)
    return None


# ----- fixture ----------------------------------------------------------------------

class Fixture:
    def __init__(self, clone: Path):
        self.clone = clone.resolve()
        self.state = state_dir(self.clone)
        self.runs = self.state / 'runs'

    @property
    def baseline_path(self):
        return self.state / 'baseline.json'

    def baseline(self):
        return json.loads(self.baseline_path.read_text())

    def owned(self):
        return (self.clone / OWNED).is_file() and self.baseline_path.is_file()

    def manifests(self):
        return sorted(self.runs.glob('*/manifest.json'))

    def unfinished(self):
        rows = []
        for path in self.manifests():
            data = json.loads(path.read_text())
            if data['state'] not in FINAL:
                rows.append((path, data))
        return rows

    def check_startable(self):
        problems = []
        if not self.owned():
            problems.append(f'{self.clone} is not an owned, prepared benchmark fixture')
            return problems
        base = self.baseline()
        for path, data in self.unfinished():
            if pid_alive(data.get('runner_pid')):
                problems.append(f'unfinished run {data["run_id"]} ({data["state"]}, runner alive): wait for it')
            else:
                problems.append(f'unfinished run {data["run_id"]} ({data["state"]}, runner dead): '
                                f'run `bench_txn.py recover {self.clone}`')
        root = self.clone / ROOT
        if not root.is_dir() or identity(root) != base['root_identity']:
            problems.append(f'{root} is not the baseline warm root: run `bench_txn.py recover {self.clone}`')
        original = Path(base['original'])
        if (original / ROOT).exists() and identity(original / ROOT) != base['original_root_identity']:
            problems.append(f'shared fixture {original} changed identity since preparation; investigate before benchmarking')
        return problems


def prepare_fixture(original: Path, clone: Path):
    original, clone = original.resolve(), clone.resolve()
    if clone.exists():
        raise SystemExit(f'{clone} already exists')
    if not (original / ROOT / '.resource-only-v1').is_file():
        raise SystemExit(f'{original} is not a benchmark fixture')
    if root_locked(original / ROOT):
        raise SystemExit(f'{original / ROOT} is in use')
    clone.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(['cp', '-c', '-R', '-P', str(original), str(clone)], check=True)
    (clone / OWNED).write_text(f'Owned by Conductor; APFS clone of {original}\n')
    write_json(state_dir(clone) / 'origin.json', dict(original=str(original), original_root_identity=identity(original / ROOT),
                                                         prepared=time.time()))
    print(f'cloned {original} -> {clone}; now run: bench_txn.py normalize {clone}')


def normalize(clone: Path):
    """One native build at the clone's path, then record the baseline."""
    clone = clone.resolve()
    origin = json.loads((state_dir(clone) / 'origin.json').read_text())
    env = {**os.environ, 'BF_MANAGED_BUILD': '1', 'BF_NO_TOUCH_RST': '1', 'PYTHONDONTWRITEBYTECODE': '1'}
    for name in list(env):
        if name.startswith('BF_LIVEHTML_'):
            env.pop(name)
    log = state_dir(clone) / 'normalize.log'
    with open(log, 'w') as stream:
        subprocess.run([sys.executable, '-B', 'tools/launcher.py', 'build', '--build-root', ROOT,
                        '--langs', 'en,vi,fr', '--jobs', 'auto', '--local'],
                       cwd=clone, env=env, stdout=stream, stderr=subprocess.STDOUT, check=True)
    write_json(state_dir(clone) / 'baseline.json', dict(origin, **snapshot(clone), clone=str(clone), recorded=time.time()))
    print(f'baseline recorded for {clone}')


# ----- transactions -------------------------------------------------------------------

def prepare_harness(source: Path, destination: Path, clone: Path):
    if destination.exists():
        return
    destination.mkdir(parents=True)
    for item in source.iterdir():
        if item.name.startswith('full-manual.'):
            continue
        subprocess.run(['cp', '-c', '-R', '-P', str(item), str(destination / item.name)], check=True)
    script = destination / 'matrix.sh'
    text = script.read_text()
    text, count = re.subn(r'^fixture=".*"$', f'fixture="{clone}"', text, count=1, flags=re.M)
    if count != 1:
        raise SystemExit('matrix.sh has no fixture= line to redirect')
    script.unlink()
    script.write_text(text)


def lane_command(harness: Path, revision: str, language: str):
    return ['bash', str(harness / 'matrix.sh'), revision, 'chrome'], {'MIHR_TIMED_LANGUAGES': language}


def execute(fixture: Fixture, manifest_path: Path):
    manifest = json.loads(manifest_path.read_text())
    manifest.update(state='running', runner_pid=os.getpid(), runner_pgid=os.getpgid(0), host_started=time.time())
    write_json(manifest_path, manifest)
    harness = Path(manifest['harness'])
    status = 0
    for lane in manifest['lanes']:
        if lane['state'] == 'done':
            continue
        command, extra = lane_command(harness, manifest['revision'], lane['language'])
        env = {**os.environ, **manifest['environment'], **extra}
        lane.update(state='running', started=time.time())
        write_json(manifest_path, manifest)
        log = manifest_path.parent / f'lane-{lane["language"]}.log'
        with open(log, 'a') as stream:
            result = subprocess.run(command, env=env, stdout=stream, stderr=subprocess.STDOUT)
        text = log.read_text(errors='replace')
        runs = re.findall(r'^(\S*/full-manual\.\w+)$', text, re.M)
        lane.update(exit=result.returncode, finished=time.time(), run_dir=runs[-1] if runs else None,
                    state='done' if result.returncode == 0 else 'failed')
        write_json(manifest_path, manifest)
        problems = [p for p in fixture.check_startable() if 'unfinished run' not in p]
        if result.returncode != 0 or problems:
            status = 1
            manifest['problems'] = problems
            break
    manifest['state'] = 'finished' if status == 0 else 'failed'
    write_json(manifest_path, manifest)
    return status


def start_run(fixture: Fixture, harness_source: Path, revision: str, languages, environment, detach: bool):
    fixture.state.mkdir(parents=True, exist_ok=True)
    guard = os.open(fixture.state / 'start.lock', os.O_RDWR | os.O_CREAT, 0o644)
    fcntl.flock(guard, fcntl.LOCK_EX)  # released when this process exits or after the manifest exists
    problems = fixture.check_startable()
    if problems:
        raise SystemExit('Refusing to start:\n  ' + '\n  '.join(problems))
    run_id = time.strftime('%Y%m%dT%H%M%SZ', time.gmtime()) + '-' + uuid.uuid4().hex[:6]
    run_dir = fixture.runs / run_id
    harness = run_dir / 'bench'
    manifest = dict(run_id=run_id, state='prepared', revision=revision, clone=str(fixture.clone),
                    baseline=fixture.baseline(), harness=str(harness), environment=environment,
                    lanes=[dict(language=language, state='pending') for language in languages], created=time.time())
    write_json(run_dir / 'manifest.json', manifest)  # before the first mutation of the fixture
    fcntl.flock(guard, fcntl.LOCK_UN)
    os.close(guard)
    prepare_harness(harness_source, harness, fixture.clone)
    return launch(fixture, run_dir / 'manifest.json', detach)


def launch(fixture: Fixture, manifest_path: Path, detach: bool):
    if not detach:
        return execute(fixture, manifest_path)
    log = manifest_path.parent / 'runner.log'
    command = [sys.executable, '-B', str(Path(__file__).resolve()), '_execute', str(fixture.clone), str(manifest_path)]
    with open(log, 'a') as stream:
        process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                                   start_new_session=True, close_fds=True)
    print(json.dumps(dict(run=str(manifest_path.parent), pid=process.pid, log=str(log))))
    return 0


def resume(fixture: Fixture, run_id: str, detach: bool):
    manifest_path = fixture.runs / run_id / 'manifest.json'
    manifest = json.loads(manifest_path.read_text())
    if manifest['state'] not in ('recovered', 'failed'):
        raise SystemExit(f'run {run_id} is {manifest["state"]}; recover it first')
    others = [p for p in fixture.check_startable() if run_id not in p]
    if others:
        raise SystemExit('Refusing to resume:\n  ' + '\n  '.join(others))
    for lane in manifest['lanes']:
        if lane['state'] != 'done':
            lane['state'] = 'pending'
    manifest['state'] = 'prepared'
    write_json(manifest_path, manifest)
    return launch(fixture, manifest_path, detach)


# ----- recovery ------------------------------------------------------------------

def find_by_identity(search: Path, wanted) -> Path | None:
    for candidate in search.glob('full-manual.*/original-warm-root'):
        if identity(candidate) == wanted:
            return candidate
    return None


def restore_files(clone: Path, run: Path, aside: Path):
    listed = run / 'overlay-files.txt'
    if not listed.is_file():
        return 0
    restored = 0
    for rel in listed.read_text().splitlines():
        target, backup = clone / rel, run / 'original-code' / rel
        if backup.is_file():
            if not target.is_file() or target.read_bytes() != backup.read_bytes():
                shutil.copy2(backup, target)
                restored += 1
        elif target.exists() or target.is_symlink():
            (aside / rel).parent.mkdir(parents=True, exist_ok=True)
            os.replace(target, aside / rel)
            restored += 1
    created = run / 'created-directories.txt'
    if created.is_file():
        for rel in reversed(created.read_text().splitlines()):
            directory = clone / rel
            if not directory.is_dir():
                continue
            cache = directory / '__pycache__'
            if cache.is_dir() and set(directory.iterdir()) == {cache}:
                (aside / rel).mkdir(parents=True, exist_ok=True)
                os.replace(cache, aside / rel / '__pycache__')
            if not any(directory.iterdir()):
                directory.rmdir()
    return restored


def recover(fixture: Fixture):
    base = fixture.baseline()
    clone = fixture.clone
    report = []
    unfinished = fixture.unfinished()
    for path, data in unfinished:
        if data['state'] == 'running' and pid_alive(data.get('runner_pid')):
            raise SystemExit(f'run {data["run_id"]} is still running (pid {data["runner_pid"]}); stop it first')
    root = clone / ROOT
    if root.exists() and (held := root_locked(root)):
        raise SystemExit(f'{root} is still in use ({held}); refusing to move it')
    runs = [Path(path).parent for path, _ in unfinished] or [Path(p).parent for p in fixture.manifests()[-1:]]
    aside = fixture.state / 'recovered' / time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())
    if not root.exists() or identity(root) != base['root_identity']:
        archive = None
        for run in runs:
            archive = archive or find_by_identity(run / 'bench', base['root_identity'])
        if archive is None:
            raise SystemExit('The baseline warm root was not found under any run; manual investigation needed')
        if root.exists():
            aside.mkdir(parents=True, exist_ok=True)
            os.replace(root, aside / 'interrupted-root')
            report.append(f'moved interrupted root to {aside / "interrupted-root"}')
        os.replace(archive, root)
        report.append(f'restored warm root from {archive}')
    for run in runs:
        for matrix_run in sorted((run / 'bench').glob('full-manual.*')):
            count = restore_files(clone, matrix_run, aside / 'files')
            if count:
                report.append(f'restored {count} runtime files from {matrix_run}')
    after = snapshot(clone)
    mismatched = [key for key in ('root_identity', 'po', 'rst') if after[key] != base[key]]
    if mismatched:
        raise SystemExit(f'Recovery verification failed for {mismatched}; nothing marked recovered')
    for path, data in unfinished:
        data.update(state='recovered', recovered=time.time(), recovery=report)
        write_json(path, data)
    print(json.dumps(dict(recovered=[d['run_id'] for _, d in unfinished], actions=report, verified=True), indent=2))


def cleanup():
    """Remove nothing: interrupted runs are evidence and the fixture is restored by ``recover``."""


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('prepare-fixture'); p.add_argument('original', type=Path); p.add_argument('clone', type=Path)
    p = sub.add_parser('normalize'); p.add_argument('clone', type=Path)
    p = sub.add_parser('status'); p.add_argument('clone', type=Path)
    p = sub.add_parser('recover'); p.add_argument('clone', type=Path)
    p = sub.add_parser('run'); p.add_argument('clone', type=Path); p.add_argument('harness', type=Path)
    p.add_argument('revision'); p.add_argument('--languages', default='vi,fr')
    p.add_argument('--env', action='append', default=[], help='NAME=VALUE passed to every lane')
    p.add_argument('--detach', action='store_true')
    p = sub.add_parser('resume'); p.add_argument('clone', type=Path); p.add_argument('run_id')
    p.add_argument('--detach', action='store_true')
    p = sub.add_parser('_execute'); p.add_argument('clone', type=Path); p.add_argument('manifest', type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == 'prepare-fixture':
            return prepare_fixture(args.original, args.clone)
        if args.command == 'normalize':
            return normalize(args.clone)
        fixture = Fixture(args.clone)
        if args.command == 'status':
            rows = [json.loads(p.read_text()) for p in fixture.manifests()]
            print(json.dumps(dict(startable=not fixture.check_startable(), problems=fixture.check_startable(),
                                  runs=[dict(run_id=r['run_id'], state=r['state'], runner_pid=r.get('runner_pid'),
                                             alive=pid_alive(r.get('runner_pid')),
                                             lanes=[(lane['language'], lane['state']) for lane in r['lanes']])
                                        for r in rows]), indent=2))
            return 0
        if args.command == 'recover':
            return recover(fixture)
        if args.command == 'run':
            environment = dict(item.split('=', 1) for item in args.env)
            return start_run(fixture, args.harness.resolve(), args.revision, args.languages.split(','),
                             environment, args.detach)
        if args.command == 'resume':
            return resume(fixture, args.run_id, args.detach)
        if args.command == '_execute':
            signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
            return execute(fixture, args.manifest)
    finally:
        cleanup()


if __name__ == '__main__':
    sys.exit(main())
