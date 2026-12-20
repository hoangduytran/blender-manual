"""L3b qualification after the reviews (L3 B1, L3b B1/B2/S4) on a disposable Reduced Manual clone.

Rows: A/B kill every process during publication / the actual-static worker (synchronized); B2 kills only the
watcher during the actual-static worker, so the worker is orphaned (L3b B1); C restarts to ready; D kills only
the watcher of an UNSYNCHRONIZED session during a prewarmed render, so the worker is orphaned (L3b B2); E
restarts unsynchronized and serves an edit. Logs are unbuffered (S4: A and B logs were empty).

argv: CHECKOUT (marked .reduced-manual-owned) OUT
"""
import fcntl
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import time
import urllib.request

CHECKOUT = Path(sys.argv[1]).resolve()
OUT = Path(sys.argv[2]).resolve()
OUT.mkdir(parents=True, exist_ok=True)
if not (CHECKOUT / '.reduced-manual-owned').is_file():
    raise SystemExit('not a marked disposable clone')
ROOT_REL = 'build/l3bfix2'
ROOT = CHECKOUT / ROOT_REL
PO = CHECKOUT / 'tests/locale/vi/LC_MESSAGES/blender_manual.po'
FLAGS = ('BF_LIVEHTML_MIHR', 'BF_LIVEHTML_MIHR_SYNC_FIND', 'BF_LIVEHTML_INCREMENTAL_RECOVERY',
         'BF_LIVEHTML_MIHR_DOM', 'BF_LIVEHTML_ENVIRONMENT_GIT', 'BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE')
ENV = {**os.environ, 'BF_MANAGED_BUILD': '1', 'BF_NO_TOUCH_RST': '1', 'PYTHONDONTWRITEBYTECODE': '1',
       'PYTHONUNBUFFERED': '1', 'BF_PATH_FOR_PRIVATE_GIT_LIVEHTML': str(OUT / 'private'), **dict.fromkeys(FLAGS, '1')}
UNSYNCHRONIZED = ('BF_LIVEHTML_MIHR_SYNC_FIND', 'BF_LIVEHTML_INCREMENTAL_RECOVERY', 'BF_LIVEHTML_MIHR_DOM')
ENV_UNSYNC = {name: value for name, value in ENV.items() if name not in UNSYNCHRONIZED}
POLL = 0.002


def families():
    """Counts of every L3b family in the root and the checkout."""
    shared_tmp = [str(p) for kind in ('_images', '_static') for p in (ROOT / 'shared' / kind).rglob('tmp*')] \
        if (ROOT / 'shared').is_dir() else []
    static_tmp = [str(p) for lang in ('en', 'vi', 'fr') for p in (ROOT / lang / '_static').glob('tmp*')] \
        if ROOT.is_dir() else []
    return dict(
        publication=sorted(p.name for p in ROOT.glob('.shared-publication-*')),
        shared_tmp=shared_tmp, static_tmp=static_tmp,
        link_staging=sorted(str(p.relative_to(ROOT)) for p in ROOT.glob('*/.link-*')),
        actual_static=sorted(p.name for p in CHECKOUT.glob('.actual-static-*')),
        environment_stages=sorted(str(p.relative_to(ROOT)) for p in ROOT.glob('.doctrees/*/.prewarmed-environment-*')))


def descendants(pid):
    rows = subprocess.run(['/bin/ps', '-axo', 'pid=,ppid='], capture_output=True, text=True).stdout.split('\n')
    children = {}
    for row in rows:
        parts = row.split()
        if len(parts) == 2:
            children.setdefault(int(parts[1]), []).append(int(parts[0]))
    found, todo = [], [pid]
    while todo:
        for child in children.get(todo.pop(), []):
            found.append(child)
            todo.append(child)
    return found


def kill_all(proc):
    """SIGKILL the watcher and every descendant (renderers run in their own sessions)."""
    victims = [proc.pid, *descendants(proc.pid)]
    for pid in victims:
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    proc.wait(timeout=60)
    return len(victims)


def session_free(timeout=300):
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        with open(ROOT / '.stage6-session.lock', 'a') as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return round(time.monotonic() - started, 1)
            except BlockingIOError:
                pass
        time.sleep(0.2)
    raise RuntimeError('session lock still held')


def start(label, env=None):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    log = (OUT / f'{label}.log').open('w')
    proc = subprocess.Popen([sys.executable, '-B', str(CHECKOUT / 'tools' / 'launcher.py'), 'liveall', '--build-root',
                             ROOT_REL, '--langs', 'en,vi,fr', '--local', '--no-open', '--port', str(port)],
                            cwd=CHECKOUT, env=env or ENV, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    proc.port = port
    proc.log = OUT / f'{label}.log'
    return proc


def ready(proc, timeout=1200):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f'LiveHTML exited {proc.returncode}: see {proc.log}')
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{proc.port}/vi/index.html', timeout=5) as reply:
                if reply.status == 200:
                    return
        except OSError:
            pass
        time.sleep(1)
    raise RuntimeError('not ready')


def kill_when(proc, predicate, timeout=1200):
    """SIGKILL everything as soon as *predicate()* holds; returns seconds waited, or None (not reached)."""
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        if predicate():
            seconds = round(time.monotonic() - started, 3)
            kill_all(proc)
            return seconds
        if proc.poll() is not None:
            return None
        time.sleep(POLL)
    kill_all(proc)
    return None


def pick_entry(text):
    """A single-line, single-reference translated entry of a small page."""
    for match in re.finditer(r'\n#: \.\./\.\./manual/(?P<doc>[\w/]+)\.rst:\d+\nmsgid "(?P<id>[^"\n]+)"\nmsgstr "(?P<str>[^"\n]+)"\n', text):
        if 'glossary' not in match['doc'] and (CHECKOUT / 'tests/manual' / (match['doc'] + '.rst')).is_file():
            return match
    raise RuntimeError('no entry')


def edit(marker):
    text = PO.read_text(encoding='utf-8')
    match = pick_entry(text)
    line = f'msgstr "{match["str"]}"'
    assert text.count(line) >= 1
    start = match.start('str')
    PO.write_text(text[:start] + match['str'] + marker + text[match.end('str'):], encoding='utf-8')
    return match['doc']


def served_contains(proc, doc, marker):
    try:
        with urllib.request.urlopen(f'http://127.0.0.1:{proc.port}/vi/{doc}.html', timeout=5) as reply:
            return marker in reply.read().decode('utf-8', 'replace')
    except OSError:
        return False




def lock_held(path):
    with open(path, 'a') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return False
        except BlockingIOError:
            return True


def wait_free(path, timeout=300):
    started = time.monotonic()
    while lock_held(path):
        if time.monotonic() - started > timeout:
            raise RuntimeError(f'{path} still held')
        time.sleep(0.05)
    return round(time.monotonic() - started, 2)


def kill_watcher_only(proc, predicate, timeout=1200):
    """SIGKILL only the watcher once *predicate()* holds; its descendants (by pid) at that moment, and seconds."""
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        if predicate():
            below = descendants(proc.pid)
            os.kill(proc.pid, signal.SIGKILL)
            proc.wait(timeout=60)
            return round(time.monotonic() - started, 3), below
        if proc.poll() is not None:
            return None, []
        time.sleep(POLL)
    raise RuntimeError('not reached')


def command_of(pid):
    return subprocess.run(['/bin/ps', '-o', 'command=', '-p', str(pid)], capture_output=True, text=True).stdout.strip()


def stop_leftovers(pids):
    """SIGTERM what this run started and still runs (the unsynchronized HTTP server)."""
    left = {}
    for pid in pids:
        command = command_of(pid)
        if command:
            left[pid] = command[:160]
            os.kill(pid, signal.SIGTERM)
    return left


report = {}
original_po = PO.read_bytes()
try:
    # A: cold start, everything killed while a shared copy is staged (R1/R4).
    proc = start('a-cold')
    report['a_killed_after_s'] = kill_when(proc, lambda: any(ROOT.glob('.shared-publication-*')))
    report['a_after_kill'] = families()
    report['a_orphans_exit_s'] = session_free()
    # B: restart, everything killed while the actual-static worker runs (R3).
    proc = start('b-restart')
    report['b_killed_after_s'] = kill_when(proc, lambda: any((p / '.serving-owner').exists()
                                                             for p in CHECKOUT.glob('.actual-static-*')))
    report['b_after_kill'] = families()
    report['b_orphans_exit_s'] = session_free()
    # B2: restart, only the watcher killed while the actual-static worker runs: the worker is orphaned (L3b B1).
    earlier = {p.name for p in CHECKOUT.glob('.actual-static-*')}   # row B's, swept by this start
    proc = start('b2-parent-only')
    owners = lambda: [p / '.serving-owner' for p in CHECKOUT.glob('.actual-static-*')
                      if p.name not in earlier and (p / '.serving-owner').exists()]
    worker_runs = lambda: any('sphinx_static_assets' in command_of(pid) for pid in descendants(proc.pid))
    seconds, below = kill_watcher_only(proc, lambda: bool(owners()) and worker_runs())
    report['b2_killed_after_s'] = seconds
    report['b2_orphans'] = {pid: command_of(pid)[:120] for pid in below if command_of(pid)}
    held = owners()
    report['b2_scratch_after_kill'] = [str(p.parent.name) for p in held]
    report['b2_owner_lock_held_by_orphan'] = [lock_held(p) for p in held]
    report['b2_owner_lock_free_after_s'] = [wait_free(p) for p in held]
    report['b2_after_orphan_exit'] = families()
    report['b2_leftover_processes'] = stop_leftovers(below)
    report['b2_session_free_s'] = session_free()
    # C: restart to ready: every abandoned resource temporary is gone, nobody deleted anything by hand.
    proc = start('c-restart')
    ready(proc)
    report['c_ready'] = families()
    os.killpg(proc.pid, signal.SIGINT)
    proc.wait(timeout=120)
    report['c_session_free_s'] = session_free()
    # D: UNSYNCHRONIZED session; a vi save; only the watcher killed while its environment stage exists (L3b B2).
    proc = start('d-unsync', ENV_UNSYNC)
    ready(proc)
    time.sleep(5)
    doc = edit(' L3BFIX-ONE')
    stages = lambda: list(ROOT.glob('.doctrees/vi/.prewarmed-environment-*'))
    seconds, below = kill_watcher_only(proc, lambda: bool(stages()), timeout=300)
    report['d_doc'] = doc
    report['d_killed_after_s'] = seconds
    report['d_orphans'] = {pid: command_of(pid)[:120] for pid in below if command_of(pid)}
    report['d_after_kill'] = families()
    session = ROOT / '.stage6-session.lock'
    report['d_session_lock_held_by_orphan'] = lock_held(session)
    report['d_session_free_after_s'] = wait_free(session)
    report['d_after_orphan_exit'] = families()
    report['d_leftover_processes'] = stop_leftovers(below)
    # E: restart unsynchronized; the next prewarmed renderer start removes the abandoned stage.
    proc = start('e-unsync-restart', ENV_UNSYNC)
    ready(proc)
    time.sleep(5)
    PO.write_bytes(original_po)
    edit(' L3BFIX-TWO')
    deadline = time.monotonic() + 300
    while time.monotonic() < deadline and not served_contains(proc, doc, 'L3BFIX-TWO'):
        time.sleep(0.5)
    report['e_served_edit'] = served_contains(proc, doc, 'L3BFIX-TWO')
    report['e_after_render'] = families()
    log = proc.log.read_text(errors='replace')
    report['e_log_removed_lines'] = [line for line in log.splitlines()
                                     if 'abandoned environment stage' in line or 'stale edit stage' in line]
    os.killpg(proc.pid, signal.SIGINT)
    proc.wait(timeout=120)
    report['e_session_free_s'] = session_free()
    report['e_after_stop'] = families()
finally:
    PO.write_bytes(original_po)
(OUT / 'qual.json').write_text(json.dumps(report, indent=2))
print(json.dumps(report, indent=2))
