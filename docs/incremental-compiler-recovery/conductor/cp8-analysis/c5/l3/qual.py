"""L3 qualification: a synchronized LiveHTML session's control-socket folder after stop, SIGTERM, SIGKILL + restart.

Disposable Reduced Manual clone only (argv[1]); evidence directory argv[2]. Counts only folders of
/tmp/manual-view-* that carry an owner file (new format); legacy folders are counted to prove they stay.
"""
import fcntl
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
import urllib.request

CHECKOUT = Path(sys.argv[1]).resolve()
OUT = Path(sys.argv[2]).resolve()
OUT.mkdir(parents=True, exist_ok=True)
TMP = Path('/tmp')
FLAGS = ('BF_LIVEHTML_MIHR', 'BF_LIVEHTML_MIHR_SYNC_FIND', 'BF_LIVEHTML_INCREMENTAL_RECOVERY',
         'BF_LIVEHTML_MIHR_DOM', 'BF_LIVEHTML_ENVIRONMENT_GIT', 'BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE')
ENV = {**os.environ, 'BF_MANAGED_BUILD': '1', 'BF_NO_TOUCH_RST': '1', 'PYTHONDONTWRITEBYTECODE': '1',
       'BF_PATH_FOR_PRIVATE_GIT_LIVEHTML': str(OUT / 'private'), **dict.fromkeys(FLAGS, '1')}


def folders():
    owned, legacy = set(), set()
    for path in TMP.glob('manual-view-*'):
        (owned if (path / '.serving-owner').exists() else legacy).add(path.name)
    return owned, legacy


def start(label, langs):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    log = (OUT / f'{label}.log').open('w')
    proc = subprocess.Popen([sys.executable, '-B', str(CHECKOUT / 'tools' / 'launcher.py'), 'liveall',
                             '--build-root', 'build/l3', '--langs', langs, '--local', '--no-open', '--port', str(port)],
                            cwd=CHECKOUT, env=ENV, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    deadline = time.monotonic() + 900
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f'{label}: LiveHTML exited {proc.returncode}')
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/vi/index.html', timeout=5) as reply:
                if reply.status == 200:
                    break
        except OSError:
            pass
        time.sleep(1)
    else:
        raise RuntimeError(f'{label}: not ready')
    return proc


def group_gone(proc, timeout=120):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        proc.poll()
        try:
            os.killpg(proc.pid, 0)
        except (ProcessLookupError, PermissionError):
            return True
        time.sleep(0.2)
    return False


def session_free(timeout=300):
    """Wait until no orphan (renderers run in their own sessions) holds the session lock; seconds waited."""
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        with open(CHECKOUT / 'build' / 'l3' / '.stage6-session.lock', 'a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return round(time.monotonic() - started, 1)
            except BlockingIOError:
                pass
        time.sleep(0.5)
    raise RuntimeError('session lock still held')


results = []
langs = 'en,vi,fr'
for stop in sys.argv[3].split(','):
    owned0, legacy0 = folders()
    proc = start(f'{stop}-first', langs)
    owned1, _ = folders()
    mine = owned1 - owned0
    os.killpg(proc.pid, getattr(signal, stop)) if stop != 'SIGTERM' else os.kill(proc.pid, signal.SIGTERM)
    proc.wait(timeout=120)
    kept_while_children_live = None
    if stop == 'SIGTERM':
        # The watcher only, unwinding nothing: its children (serving, renderers) hold the owner lock.
        time.sleep(3)
        alive = subprocess.run(['/bin/ps', '-o', 'pid=', '-g', str(proc.pid)], capture_output=True, text=True).stdout.split()
        kept_while_children_live = dict(children=len(alive), folder_kept=all((TMP / name).is_dir() for name in mine))
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    gone = group_gone(proc)
    orphans_seconds = session_free()
    owned2, _ = folders()
    left = mine & owned2
    proc = start(f'{stop}-restart', langs)
    owned3, legacy3 = folders()
    swept = left - owned3
    os.killpg(proc.pid, signal.SIGINT)
    proc.wait(timeout=120)
    group_gone(proc)
    owned4, legacy4 = folders()
    results.append(dict(stop=stop, created=sorted(mine), group_gone=gone, orphans_exited_after_s=orphans_seconds, after_sigterm=kept_while_children_live, left_after_stop=sorted(left),
                        removed_by_restart=sorted(swept), restart_session_removed_on_sigint=not (owned3 - owned0 - mine) & owned4,
                        owned_after=len(owned4 - owned0), legacy_before=len(legacy0), legacy_after=len(legacy4),
                        legacy_unchanged=legacy0 <= legacy4))
    print(json.dumps(results[-1]), flush=True)
(OUT / 'qual.json').write_text(json.dumps(results, indent=2))
