#!/usr/bin/env python3
"""F1 qualification cell on a disposable Reduced Manual copy (never production; one LiveHTML at a time).

Usage: f1q.py TREE OUT PHASE ACTION
  PHASE  startup | socket | idle | compilation | rendering | publication | git | maintenance
  ACTION sigint-group (a user's Ctrl-C: SIGINT to the session's group, as soak.py does)
         sigterm-pid (SIGTERM to the watcher only) | sigkill-group | sigint-repeat (3 x SIGINT, 100 ms apart)
         | stuck (SIGSTOP the native render child, then SIGINT to the group)
         | stuck-compiler (SIGSTOP the smart_mo_compile child; with F1Q_NO_FAST=1), then SIGINT to the group
         | stuck-worker (SIGSTOP the prewarmed worker during its request, then SIGINT to the group)

v2 (auditor R104-3): a stuck cell SIGSTOPs only a child that ``ps -o stat=`` shows alive and not a zombie, then
requires ``ps`` to show it stopped (T) within STOP_CONFIRM_SECONDS, or the cell fails; the states are recorded in
result.json (``stuck_child_pid``, ``stuck_child_stat_before``, ``stuck_child_stat_after_stop``,
``stuck_child_stopped_after_s``, ``stuck_child_stat_at_signal``, ``stuck_child_timeline``).

Steps: start ``launcher.py liveall`` (MIHR, synchronized Find, DOM, environment Git, as soak.py), wait for the
phase's trigger, signal, time the exit, look for survivors and the log's error signatures, compare every
receipt that claims an acknowledgement with the page on disk (a false acknowledgement fails the cell), restart
and require the pending edit to be served (restart recovery), restore the catalogue, stop cooperatively.

Signals go only to the process this script started (its own session, so its group id is its pid) and to its
descendants, identified by parent links from that pid. cleanup() restores the catalogue it edited and stops
what it started; it removes nothing else. A SIGKILL of this script leaves the copy for the next run's restore.
"""
import fcntl
import glob
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.request import urlopen

TREE, OUT, PHASE, ACTION = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], sys.argv[4]
PY = sys.executable
LANG = 'vi'
PAGE = 'interface/selecting'   # one page of the Reduced Manual; the edited message belongs to it only
PO = TREE / 'tests' / 'locale' / LANG / 'LC_MESSAGES' / 'blender_manual.po'
BUILD = TREE / 'build' / 'tests'
FLAGS = ('BF_LIVEHTML_MIHR', 'BF_LIVEHTML_MIHR_SYNC_FIND', 'BF_LIVEHTML_INCREMENTAL_RECOVERY', 'BF_LIVEHTML_MIHR_DOM',
         'BF_LIVEHTML_FAST', 'BF_LIVEHTML_ENVIRONMENT_GIT', 'BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE')
READY_TIMEOUT = 900
EXIT_TIMEOUT = 120
POLL = 0.005
STOP_CONFIRM_SECONDS = 2.0   # v2: ps must show the SIGSTOPped child in state T within this
SIGNATURES = {'sock_finalizer': "no attribute '_sock'", 'traceback': 'Traceback (most recent call last)',
              'keyboard_interrupt': 'KeyboardInterrupt', 'fatal_python': 'Fatal Python error',
              'broken_pipe': 'BrokenPipeError', 'stop_requested': 'LiveHTML stop requested by',
              'stopped_step': 'LiveHTML step ended by the stop request', 'failed_batch': 'STAGE6 failed batch',
              'exception_ignored': 'Exception ignored', 'repeated_warning': 'LiveHTML stop already requested'}
OUT.mkdir(parents=True, exist_ok=True)
ORIGINAL = OUT / 'original.po'
if not ORIGINAL.exists():
    ORIGINAL.write_bytes(PO.read_bytes())
original = ORIGINAL.read_bytes()
if PO.read_bytes() != original:
    PO.write_bytes(original)   # a previous run of this cell was killed before its restore
env = {**os.environ, 'BF_MANAGED_BUILD': '1', 'BF_NO_TOUCH_RST': '1', 'PYTHONDONTWRITEBYTECODE': '1',
       'BF_PATH_FOR_PRIVATE_GIT_LIVEHTML': str(OUT.parent / f'private-{TREE.name}'),
       **dict.fromkeys(FLAGS, '1')}
if os.environ.get('F1Q_UNSYNCHRONIZED') == '1':
    # RC-1 rows: MIHR and environment Git without synchronized Find, so the HTTP server is unsynchronized.
    for flag in ('BF_LIVEHTML_MIHR_SYNC_FIND', 'BF_LIVEHTML_MIHR_DOM', 'BF_LIVEHTML_INCREMENTAL_RECOVERY'):
        env[flag] = '0'
if os.environ.get('F1Q_NO_FAST') == '1':
    env['BF_LIVEHTML_FAST'] = '0'   # R82-1: the compile then runs as a child, which the stuck-compiler row stops
result_flags = {'rejected_edit': os.environ.get('F1Q_REJECTED_EDIT') == '1'}
result = {'tree': str(TREE), 'phase': PHASE, 'action': ACTION,
          'unsynchronized': os.environ.get('F1Q_UNSYNCHRONIZED') == '1', **result_flags}
proc = None
port = None


def log(text):
    with (OUT / 'driver.txt').open('a') as stream:
        stream.write(f'{time.strftime("%H:%M:%S")} {text}\n')


def ephemeral_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def settle_leftovers(limit=60):
    """Wait until no process started from this copy is left (a killed session's workers leave on their own)."""
    deadline = time.monotonic() + limit
    while tree_processes() and time.monotonic() < deadline:
        time.sleep(0.2)
    return tree_processes()


def start(label):
    global proc, port
    left = settle_leftovers()
    if left:
        raise RuntimeError(f'processes of an earlier session still run: {left}')
    port = ephemeral_port()
    stream = (OUT / f'watcher-{label}.log.txt').open('w')
    command = [PY, '-B', 'tools/launcher.py', 'liveall', '--build-root', 'build/tests',
               '--langs', 'en,vi,fr', '--jobs', 'auto', '--local', '--no-open', '--port', str(port)]
    proc = subprocess.Popen(command, cwd=TREE, env=env, stdout=stream, stderr=subprocess.STDOUT,
                            start_new_session=True)
    log(f'start {label} pid={proc.pid} port={port}')
    return proc


def text(label):
    return (OUT / f'watcher-{label}.log.txt').read_text(errors='replace')


def receipt(lang=LANG):
    data = json.loads((BUILD / '.translation_cache' / f'{lang}.compile-receipt.json').read_bytes())
    state = data['invalidation_state']
    return dict(pending=bool(state['pending']), rendered=state['rendered_generation'],
                compiled=state['compiled_generation'])


def get(path):
    with urlopen(f'http://127.0.0.1:{port}{path}', timeout=10) as response:
        return response.status, response.read()


def ready(label):
    log_text = text(label)
    if log_text.rfind('STAGE6 batch started') > log_text.rfind('STAGE6 batch complete'):
        return False
    try:
        if get(f'/{LANG}/index.html')[0] != 200:
            return False
        return all(not receipt(lang)['pending'] for lang in ('vi', 'fr'))
    except (OSError, ValueError, KeyError):
        return False


def wait(check, timeout, what):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if proc is not None and proc.poll() is not None:
            raise RuntimeError(f'LiveHTML exited {proc.returncode} while waiting for {what}')
        if check():
            return
        time.sleep(0.05)
    raise TimeoutError(what)


def proc_stat(pid):
    """v2: ``ps -o stat=`` of *pid* (e.g. 'S', 'R+', 'T', 'Z'), or None when no such process."""
    out = subprocess.run(['/bin/ps', '-o', 'stat=', '-p', str(pid)], capture_output=True, text=True).stdout.strip()
    return out or None


def watch_stat(pid, timeline, stop_event, period=0.02, limit=180.0):
    """v2: append (seconds since start, stat) to *timeline* at each change of *pid*'s state, until it is gone."""
    started, last = time.monotonic(), object()
    while not stop_event.is_set() and time.monotonic() - started < limit:
        stat = proc_stat(pid)
        if stat != last:
            timeline.append((round(time.monotonic() - started, 3), stat))
            last = stat
        if stat is None:
            return
        time.sleep(period)


def descendants(root_pid):
    """[(pid, ppid, command)] of every live descendant of *root_pid* (parent links), with *root_pid* itself."""
    rows = subprocess.run(['/bin/ps', '-A', '-o', 'pid=,ppid=,command='], capture_output=True, text=True).stdout
    table = {}
    for line in rows.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3:
            table[int(parts[0])] = (int(parts[1]), parts[2])
    found, frontier = {}, {root_pid}
    while frontier:
        found.update({pid: table[pid] for pid in frontier if pid in table})
        frontier = {pid for pid, (ppid, _) in table.items() if ppid in frontier and pid not in found}
    return [(pid, ppid, command) for pid, (ppid, command) in found.items()]


def tree_processes():
    """Live processes started from this copy (its tools/ path in their command line)."""
    rows = subprocess.run(['/bin/ps', '-A', '-o', 'pid=,ppid=,pgid=,stat=,command='], capture_output=True,
                          text=True).stdout
    marker = str(TREE / 'tools')
    return [line.strip() for line in rows.splitlines() if marker in line and 'f1q.py' not in line]


SOCKET_DIRS = '/tmp/manual-view-*'   # read only: listed and tested for existence, never changed


def socket_dirs():
    return set(glob.glob(SOCKET_DIRS))


def lock_free(path):
    """Whether nobody holds *path*'s flock (the lock() implementation's kind); the file is never created."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return True
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fd, fcntl.LOCK_UN)
        return True
    except BlockingIOError:
        return False
    finally:
        os.close(fd)


def port_closed():
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=2):
            return False
    except OSError:
        return True


def clean_state(session_dirs):
    """Auditor R81-2: what a stopped session left: locks, server, control folder, socket folders, pid files."""
    return {'session_lock_free': lock_free(BUILD / '.stage6-session.lock'),
            'build_lock_free': lock_free(BUILD / '.lock'),
            'server_port_closed': port_closed(),
            'server_process_gone': not [line for line in tree_processes() if 'serve_docs' in line],
            'control_folder_left': (BUILD / '.stage6-control').exists(),
            'socket_folders_left': sorted(d for d in session_dirs if os.path.lexists(d)),
            'pid_files': sorted(glob.glob(str(BUILD / '*.pid')) + glob.glob(str(TREE / '*.pid')))}


def page_html():
    return (BUILD / LANG / f'{PAGE}.html').read_text(errors='replace')


def edit_catalogue(token):
    """Append *token* to the msgstr of the first single-reference message of PAGE."""
    data = original.decode('utf-8')
    blocks = data.split('\n\n')
    for index, block in enumerate(blocks):
        references = re.findall(r'^#: (.+)$', block, re.M)
        is_single_page = (len(references) == 1 and len(references[0].split()) == 1
                          and references[0].startswith(f'../../manual/{PAGE}.rst'))
        match = re.search(r'^msgstr "(.+)"$', block, re.M)
        if is_single_page and match and '#, fuzzy' not in block and '\nmsgid ""\n' not in block:
            blocks[index] = block[:match.end() - 1] + f' {token}' + block[match.end() - 1:]
            if os.environ.get('F1Q_REJECTED_EDIT') == '1':
                # N6: the same save also changes the header's PO-Revision-Date, which the warm compiler does
                # not patch (not an effective translation): it returns None and the native MO compiler runs as a
                # child (watcher Coordinator, smart_mo_argv). The header is restored with the catalogue.
                stamp = time.strftime('%Y-%m-%d %H:%M+0000', time.gmtime(time.time() + 60))   # a valid, new date
                blocks[0] = re.sub(r'PO-Revision-Date: [^\\]*', f'PO-Revision-Date: {stamp}', blocks[0], count=1)
            new = '\n\n'.join(blocks).encode('utf-8')
            staging = PO.with_name(f'.{PO.name}.f1q')
            staging.write_bytes(new)
            os.replace(staging, PO)
            return match.group(1)
    raise RuntimeError(f'no single-page message for {PAGE}')


def send(sig, *, group):
    if proc.poll() is not None:
        return False
    if group:
        os.killpg(proc.pid, sig)   # our own session: its group id is the pid we started
    else:
        os.kill(proc.pid, sig)
    return True


def trigger(label, offset, token):
    """Wait for this phase's moment; returns the evidence seen at that moment."""
    deadline = time.monotonic() + READY_TIMEOUT
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f'LiveHTML exited {proc.returncode} before the {PHASE} trigger')
        new = text(label)[offset:]
        children = [command for _, _, command in descendants(proc.pid)[1:]] if PHASE in ('git', 'compilation',
                                                                                          'rendering') else []
        hit = None
        if PHASE == 'startup' and 'STAGE6 startup' in new:
            hit = 'log: STAGE6 startup'
        elif PHASE == 'socket' and '--serving-owner' in new:
            hit = 'log: serve_docs spawned; READY loop (serving_call) running'
        elif PHASE == 'compilation':
            compiling = [c for c in children if 'smart_mo_compile' in c]
            if compiling:
                hit = f'child: {compiling[0][:160]}'
            elif 'STAGE6 batch started' in new and os.environ.get('F1Q_REJECTED_EDIT') != '1':
                hit = 'log: STAGE6 batch started (warm compiler, in-process)'
        elif PHASE == 'rendering':
            rendering = [c for c in children if 'sphinx' in c and 'prewarmed_sphinx' not in c]
            if rendering:
                hit = f'child: {rendering[0][:160]}'
            elif '+ Prewarmed Sphinx' in new:
                hit = 'log: + Prewarmed Sphinx (request sent)'
        elif PHASE == 'publication' and re.search(r'render acknowledged|durable document state acknowledged', new):
            hit = 'log: render acknowledged; Find/serving publication follows'
        elif PHASE == 'git':
            gits = [c for c in children if re.search(r'(^|/)git ', c)]
            if gits:
                hit = f'child: {gits[0][:160]}'
        elif PHASE == 'maintenance' and 'STAGE6 batch complete' in new:
            hit = 'log: STAGE6 batch complete; after-batch upkeep (environment Git compaction, priming)'
        if hit:
            return hit
        time.sleep(POLL)
    raise TimeoutError(f'{PHASE} trigger')


def stop_cooperatively(label):
    """The existing stop request (launcher.py stop), then wait; SIGKILL only if it never exits."""
    subprocess.run([PY, '-B', 'tools/launcher.py', 'stop', '--build-root', 'build/tests'],
                   cwd=TREE, env=env, capture_output=True, text=True, timeout=60)
    try:
        proc.wait(EXIT_TIMEOUT)
    except subprocess.TimeoutExpired:
        log(f'{label}: cooperative stop timed out; SIGKILL to the group')
        send(signal.SIGKILL, group=True)
        proc.wait(30)


def cleanup():
    if proc is not None and proc.poll() is None:
        log('cleanup: SIGKILL to the session this script started')
        send(signal.SIGKILL, group=True)
        proc.wait(30)
    for line in settle_leftovers(20):   # started from this copy by this cell's sessions
        log(f'cleanup: SIGKILL to a leftover of this cell: {line[:160]}')
        try:
            os.kill(int(line.split()[0]), signal.SIGKILL)
        except ProcessLookupError:
            pass
    if PO.read_bytes() != original:
        log('cleanup: catalogue restored')
        PO.write_bytes(original)


def main():
    token = f'F1Q{int(time.time())}Z'
    needs_edit = PHASE not in ('startup', 'socket', 'idle')
    if PHASE == 'startup':
        # A cold-ish start: the warm receipt no longer matches, so the startup prepares and renders.
        (BUILD / '.warm-start-v1.json').unlink(missing_ok=True)
    dirs_before = socket_dirs()
    start('1')
    if PHASE not in ('startup', 'socket'):
        wait(lambda: ready('1'), READY_TIMEOUT, 'ready')
        result['before'] = receipt()
    offset = len(text('1'))
    if needs_edit:
        result['edited_message'] = edit_catalogue(token)
        result['token'] = token
    if PHASE == 'idle':
        time.sleep(2)
        result['evidence'] = 'idle 2 s after ready'
    else:
        result['evidence'] = trigger('1', offset, token)
    if ACTION in ('stuck', 'stuck-worker', 'stuck-compiler'):
        # stuck: the native render child (its own session; bound B7). stuck-worker: the language's prewarmed
        # worker while its request is in flight (bound B9, RENDERER_TIMEOUT_SECONDS).
        wanted = {'stuck': lambda c: 'sphinx-build' in c,
                  'stuck-compiler': lambda c: 'smart_mo_compile' in c,
                  'stuck-worker': lambda c: 'prewarmed_sphinx.py' in c and f' {LANG} ' in f'{c} '}[ACTION]
        deadline = time.monotonic() + 15
        skipped = []
        while time.monotonic() < deadline and 'stuck_child' not in result:
            for pid, _, command in sorted(descendants(proc.pid)[1:], reverse=True):
                if wanted(command):
                    before = proc_stat(pid)   # v2: only a live, non-zombie child is a valid target
                    if before is None or before.startswith('Z'):
                        skipped.append((pid, before))
                        continue
                    try:
                        os.kill(pid, signal.SIGSTOP)   # a descendant of the session this script started
                    except ProcessLookupError:
                        skipped.append((pid, 'gone at kill'))
                        continue
                    # v2: the fault exists only once ps shows the child stopped (T); otherwise the cell fails.
                    sent, after = time.monotonic(), None
                    while time.monotonic() - sent < STOP_CONFIRM_SECONDS:
                        after = proc_stat(pid)
                        if after is None or after.startswith(('T', 'Z')):
                            break
                        time.sleep(POLL)
                    result.update(stuck_child=command[:200], stuck_child_pid=pid, stuck_child_stat_before=before,
                                  stuck_child_stat_after_stop=after,
                                  stuck_child_stopped_after_s=round(time.monotonic() - sent, 4))
                    if not (after or '').startswith('T'):
                        raise RuntimeError(f'R104-3: SIGSTOPped child {pid} never showed state T within '
                                           f'{STOP_CONFIRM_SECONDS} s (last stat {after!r})')
                    break
            time.sleep(POLL)
        result['stuck_child_skipped'] = skipped
        result.setdefault('stuck_child', None)
        if result['stuck_child'] is None:
            raise RuntimeError('R104-3: no live stuck-child target within 15 s; the fault was not exercised')
    result['descendants_at_signal'] = [command[:200] for _, _, command in descendants(proc.pid)]
    session_dirs = socket_dirs() - dirs_before   # created while this cell's session ran (the lock serializes cells)
    result['session_socket_folders'] = sorted(session_dirs)
    result['load_at_signal'] = [round(value, 2) for value in os.getloadavg()]
    stuck_pid = result.get('stuck_child_pid')
    timeline, timeline_stop = [], threading.Event()
    if stuck_pid is not None:   # v2: the stuck state still holds when the stop is requested, and what follows
        result['stuck_child_stat_at_signal'] = proc_stat(stuck_pid)
        if not (result['stuck_child_stat_at_signal'] or '').startswith('T'):
            raise RuntimeError(f"R104-3: stuck child {stuck_pid} not stopped at the signal "
                               f"({result['stuck_child_stat_at_signal']!r})")
        threading.Thread(target=watch_stat, args=(stuck_pid, timeline, timeline_stop), daemon=True).start()
    signalled = time.monotonic()
    if ACTION in ('sigint-group', 'stuck', 'stuck-worker', 'stuck-compiler'):
        send(signal.SIGINT, group=True)
    elif ACTION == 'sigterm-pid':
        send(signal.SIGTERM, group=False)
    elif ACTION == 'sigkill-group':
        send(signal.SIGKILL, group=True)
    elif ACTION == 'sigkill-pid':
        send(signal.SIGKILL, group=False)
    elif ACTION == 'sigint-repeat':
        for _ in range(3):
            send(signal.SIGINT, group=True)
            time.sleep(0.1)
    try:
        proc.wait(EXIT_TIMEOUT)
        result['forced'] = False
    except subprocess.TimeoutExpired:
        result['forced'] = True
        send(signal.SIGKILL, group=True)
        proc.wait(30)
    result['latency_seconds'] = round(time.monotonic() - signalled, 3)
    if stuck_pid is not None:
        time.sleep(0.1)
        timeline_stop.set()
        result['stuck_child_timeline'] = timeline   # [(s after the signal, stat)]; None = the child is gone
    result['exit_status'] = proc.returncode
    survivors = []
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        survivors = tree_processes()
        if not survivors:
            break
        time.sleep(0.2)
    result['survivors_after_10s'] = survivors
    for line in survivors:   # processes started from this copy by this cell's session
        pid = int(line.split()[0])
        try:
            os.kill(pid, signal.SIGCONT)
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    result['clean_after_stop'] = clean_state(session_dirs)
    first = text('1')
    result['log_1'] = {name: first.count(needle) for name, needle in SIGNATURES.items()}
    result['stop_tally'] = re.findall(r'stop requested by ([^;]+);', first)
    after = receipt()
    result['after_stop'] = after
    if needs_edit:
        html_has_token = token in page_html()
        claims_new_generation = (not after['pending']) and after['rendered'] > result['before']['rendered']
        result['acknowledged_with_page'] = html_has_token
        result['false_acknowledgement'] = claims_new_generation and not html_has_token
    if os.environ.get('F1Q_LATENCY_ONLY') == '1' and not needs_edit:
        return   # a latency sample (R81-1): the matrix's idle cells carry the restart check
    # Restart recovery: the next session must settle every pending invalidation and serve the edit.
    start('2')
    wait(lambda: ready('2'), READY_TIMEOUT, 'restart ready')
    result['restart_ready'] = True
    if needs_edit:
        _, body = get(f'/{LANG}/{PAGE}.html')
        result['restart_serves_edit'] = token in body.decode('utf-8', 'replace')
    result['after_restart'] = receipt()
    # A killed session's socket folder is swept by the next session (discard_abandoned_scratch); none may remain.
    result['session_socket_folders_after_restart'] = sorted(d for d in session_dirs if os.path.lexists(d))
    offset = len(text('2'))
    if PO.read_bytes() != original:
        PO.write_bytes(original)
        wait(lambda: 'STAGE6 batch started' in text('2')[offset:], 120, 'restore batch')
        wait(lambda: ready('2'), READY_TIMEOUT, 'restore ready')
        _, body = get(f'/{LANG}/{PAGE}.html')
        result['restore_served'] = token not in body.decode('utf-8', 'replace')
    stop_cooperatively('2')
    second = text('2')
    result['log_2'] = {name: second.count(needle) for name, needle in SIGNATURES.items()}
    result['restart_exit_status'] = proc.returncode
    result['clean_after_restart_stop'] = clean_state(socket_dirs() - dirs_before)
    result['catalogue_restored'] = PO.read_bytes() == original


try:
    main()
    result['completed'] = True
except BaseException as exc:
    result['completed'] = False
    result['error'] = f'{type(exc).__name__}: {exc}'
    raise
finally:
    cleanup()
    (OUT / 'result.json').write_text(json.dumps(result, indent=1))
    print(json.dumps({k: result.get(k) for k in ('phase', 'action', 'evidence', 'latency_seconds', 'exit_status',
                                                    'false_acknowledgement', 'restart_serves_edit', 'completed')}))
