#!/usr/bin/env python3
"""M7 (RC-5 / LG-1) driver: counterbalanced pairs on disposable Reduced Manual clones (plan.md §4-§5, R95-1).

Usage: driver.py pilot | driver.py counted [LAST_CYCLE] | driver.py extend CLASS COMP FIRST LAST
Every timed soak runs as its own ``run-locked.sh measure`` call; the warm build before it as ``run-locked.sh build``.
State is the run folders themselves (DONE files) plus ``state.jsonl`` (one line per finished pair: validity, order).
cleanup (v7, see cleanup-fix.md): the SIGTERM/SIGINT/SIGHUP handler only records the stop and sends **SIGINT** to the
running child's process group, the signal soak.py and launcher.py turn into their own `finally` cleanup (they stop their
session-detached LiveHTML/Sphinx groups and restore catalogues); run-locked's INT trap releases the lock. A timer escalates
to SIGKILL after KILL_AFTER_S (longer than the soak's own bounded stop, 120 + 30 s). A signal while a child is starting
(between fork and the `child` assignment) is only recorded; call() then signals the new group itself. The main thread
reaps the child through Popen.wait() as usual, cancels the timer and raises SystemExit; main()'s `finally` restores the
pristine catalogues of the three m7 clones whatever the exit path. A stop signals the group at most once (v8).
Leftovers (v8, narrowed in v9): after the restore, any process whose command line names one of the three measured clones
(rm-base, rm-head, rm-warn, as whole path segments; never rm-src or another rm-* name) or whose working directory lies
in one, in two scans LEFTOVER_GAP_S apart, is written to D/LEFTOVER and logged, never signalled; the driver then exits
LEFTOVER_EXIT (99), and every later start refuses with REFUSED_EXIT (98) until a person has checked those processes and
moved LEFTOVER away. Detection covers command lines (pgrep -f) and working directories (lsof -b -w -d cwd); a process
with neither (relative arguments and a cwd elsewhere) is not seen, nor one present in only one scan. Each scan command
is bounded by SCAN_TIMEOUT_S; a timeout or error writes LEFTOVER "detection incomplete: <reason>" and exits 99 too.
After the first stop, further Ctrl-C/SIGTERM/SIGHUP are ignored; only SIGKILL forces an exit (and skips the restore:
run the catalogue check then). SIGHUP is handled only if not inherited as ignored (nohup is respected, v8).
Touches nothing outside S/cp8/m7.
"""
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

D = Path('/private/tmp/claude-501/s/796286061145/scratchpad/cp8/m7')
LOCKED = '/private/tmp/claude-501/s/796286061145/scratchpad/cp8/run-locked.sh'
E = '/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-REDUCED-MANUAL-EVIDENCE'
BENCH = '/Volumes/1TB_BK/hoangduytran/Downloads/BLENDER-CONDUCTOR-CP2-TRACE.kWqy1v/bench'
RUNS = D / 'runs'
LANGS = ('vi', 'fr')
COMMON = ['--build-root', 'build/tests', '--locale-dir', 'tests/locale', '--idle', '3', '--pause', '1']
BONE = ['--page', 'addons/rigify/bone_positioning', '--per-page', '1',
        '--workloads', f'{E}/workloads-bone_positioning-baseline.json']
CLASSES = {
    'C1': ['--rounds', '20', *BONE],
    'C2': ['--rounds', '10', '--page',
           'addons/rigify/bone_positioning,addons/rigify/rig_types/limbs,animation/armatures/bones/editing/bone_roll',
           '--per-page', '2', '--workloads', f'{E}/cp2-multidoc/workloads-3pages-baseline.json'],
    'C3': ['--rounds', '10', *BONE, '--native'],
}
CONTROL = {'A': 'base', 'B': 'warn'}
CYCLE = [('A', 'C1'), ('B', 'C1'), ('B', 'C2'), ('B', 'C3')]
MAX_LOAD = 2.5
MAX_REPLACEMENTS = 10
PROJECT_NS = {'__main__', 'common', 'incremental_build', 'launcher', 'livehtml', 'resources', 'search',
              'serve_docs', 'translations'}
RECORD = re.compile(r'^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d,\d{3} ([A-Z]+) ([\w-]+)\[\d+\] ([\w.]+): ')
LOAD = re.compile(r'load averages?: ([\d.]+),? ([\d.]+),? ([\d.]+)')

child = None
BLOCKED_LIMIT_S = 7200        # auditor: ~2 h in total of 1-min load > 1.8 while M7 waits -> stop, "blocked by machine load"
SAMPLE_S = 30                 # loadhist.zsh interval
# Per-class pre-soak 1-min load wait (plan execution note v4): 2.5 - (largest pilot rise of the class + 0.1).
PREWAIT = json.loads((D / 'prewait.json').read_text()) if (D / 'prewait.json').exists() else {}
WAIT_LOAD = min(PREWAIT.values()) if PREWAIT else 1.8   # strictest pending threshold for the blocked clock


def blocked_seconds(since):
    path = D / 'load-history.csv'
    if not path.exists():
        return 0
    n = 0
    for line in path.read_text().splitlines()[1:]:
        f = line.split(',')
        if f[0] >= since and f[-1] == '0' and float(f[1]) > WAIT_LOAD:
            n += 1
    return n * SAMPLE_S


def watchdog(since):
    while True:
        time.sleep(60)
        b = blocked_seconds(since)
        if b >= BLOCKED_LIMIT_S:
            log(f'BLOCKED by machine load: {b} s of 1-min load > {WAIT_LOAD} while waiting since {since}; stopping')
            (D / 'BLOCKED').write_text(f'{b} s since {since}\n')
            os.kill(os.getpid(), signal.SIGTERM)
            return


def restore_pristine():
    for tree in ('base', 'head', 'warn'):
        for lang in LANGS:
            src = D / 'pristine' / lang / 'blender_manual.po'
            dst = D / f'rm-{tree}' / 'tests/locale' / lang / 'LC_MESSAGES/blender_manual.po'
            if src.read_bytes() != dst.read_bytes():
                print(f'restore: {tree} {lang}', file=sys.stderr, flush=True)
                shutil.copy2(src, dst)


KILL_AFTER_S = 240          # > soak.py Soak.stop(): SIGINT, wait 120 s, SIGKILL, wait 30 s (review B1(b))
STOP_SIGNAL_TO_GROUP = signal.SIGINT   # what soak.py/launcher.py clean up on (review B1(a)); SIGTERM skips their finally
stop_signal = None
starting = False            # True while Popen() runs: the handler then only records the stop (review S1)
escalation = None           # the SIGKILL timer of the current stop (review N2)


def signal_group(proc, sig):
    """Send *sig* to *proc*'s process group. A group that is gone (ESRCH) or holds only unreaped zombies (EPERM on
    macOS: the leader, our own zsh, is dead but not yet reaped) needs nothing more; the caller's Popen.wait() reaps
    the leader. The tolerated errno is written to stderr (review N1)."""
    try:
        os.killpg(proc.pid, sig)
    except (ProcessLookupError, PermissionError) as exc:
        print(f'signal_group: {signal.Signals(sig).name} to group {proc.pid}: errno {exc.errno} '
              f'({type(exc).__name__}) tolerated', file=sys.stderr, flush=True)


def stop_group(proc):
    """Ask *proc*'s group to stop with SIGINT and arm the SIGKILL escalation. Idempotent (review V7-S1): the handler and
    call() may both reach here for the same stop; a second SIGINT could interrupt the soak's own cleanup."""
    global escalation
    if escalation is not None:
        return
    signal_group(proc, STOP_SIGNAL_TO_GROUP)
    escalation = threading.Timer(KILL_AFTER_S, signal_group, (proc, signal.SIGKILL))
    escalation.daemon = True
    escalation.start()


def cleanup(signum, _frame):
    """Signal handler: record the stop and ask the child group to stop. No waiting, reaping or file work here: the
    handler may run inside Popen.wait() in the same thread, whose non-reentrant lock a nested wait/poll cannot take.
    A repeated signal while a stop is in progress is ignored (a second Ctrl-C does nothing; review N3)."""
    global stop_signal
    if stop_signal is not None:
        return
    stop_signal = signum
    if starting:                    # Popen() is running: call() signals the new group once `child` is assigned
        return
    proc = child
    if proc is not None and proc.returncode is None:
        stop_group(proc)
    else:
        raise SystemExit(128 + signum)


def check_stop():
    if stop_signal is not None:
        raise SystemExit(128 + stop_signal)


def call(args, env=None):
    global child, starting
    check_stop()
    starting = True
    try:
        child = subprocess.Popen(args, start_new_session=True, env=env)
    finally:
        starting = False
    try:
        if stop_signal is not None:     # the stop landed while Popen() ran (review S1)
            stop_group(child)
        rc = child.wait()
    finally:
        child = None
        if escalation is not None:      # reaped: the SIGKILL timer must not outlive the group (review N2)
            escalation.cancel()
    check_stop()
    return rc


LEFTOVER_EXIT = 99           # leftovers seen after the restore (review V7-S2)
REFUSED_EXIT = 98            # start refused because D/LEFTOVER exists


MEASURED_CLONES = ('rm-base', 'rm-head', 'rm-warn')   # review V8-S1: never rm-src, never any other rm-* name
LEFTOVER_GAP_S = 3           # two scans this far apart; only pids in both count (V8-S1)
SCAN_TIMEOUT_S = 30          # bound on each pgrep / lsof call (V8-S2)
PGREP_CMD = ['pgrep', '-fl']
LSOF_CMD = ['lsof', '-b', '-w', '-n', '-d', 'cwd', '-Fpcn']


class DetectionIncomplete(Exception):
    """A scan command timed out or failed; the leftover state is unknown (V8-S2)."""


def _ere_escape(text):
    return re.sub(r'([.\[\](){}*+?|^$\\])', r'\\\1', text)


def _scan_command(args, ok_codes):
    try:
        res = subprocess.run(args, capture_output=True, text=True, timeout=SCAN_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        raise DetectionIncomplete(f'{args[0]} timed out after {SCAN_TIMEOUT_S} s') from None
    except OSError as exc:
        raise DetectionIncomplete(f'{args[0]} could not run: {exc}') from None
    if res.returncode not in ok_codes:
        raise DetectionIncomplete(f'{args[0]} exit {res.returncode}: {res.stderr.strip()[:200]}')
    return res.stdout


def scan_once():
    """One scan: {pid: description} of processes naming a measured clone as a whole path segment in their command
    line, or with their working directory in one. Excludes this driver. Raises DetectionIncomplete."""
    roots = [f'{D}/{name}' for name in MEASURED_CLONES]
    pattern = '(' + '|'.join(_ere_escape(r) for r in roots) + ')(/|[[:space:]]|$)'
    found = {}
    for line in _scan_command(PGREP_CMD + [pattern], (0, 1)).splitlines():   # pgrep: 1 = no match
        pid, _, cmd = line.partition(' ')
        found[pid] = f'pid {pid} cmdline: {cmd}'
    pid = cmd = None
    for line in _scan_command(LSOF_CMD, (0,)).splitlines():
        tag, value = line[:1], line[1:]
        if tag == 'p':
            pid, cmd = value, ''
        elif tag == 'c':
            cmd = value
        elif tag == 'n' and pid and any(value == r or value.startswith(r + '/') for r in roots):
            found.setdefault(pid, f'pid {pid} cwd: {value} ({cmd})')
    found.pop(str(os.getpid()), None)
    return found


def leftover_processes():
    """Processes in a measured clone in two scans LEFTOVER_GAP_S apart (review B1(e), V7-S2, V8-S1); a process seen
    only once (a transient shasum, tail, git) is not a leftover. Logged and recorded, never signalled.
    Raises DetectionIncomplete."""
    first = scan_once()
    if not first:
        return []
    time.sleep(LEFTOVER_GAP_S)
    second = scan_once()
    return sorted(second[pid] for pid in second.keys() & first.keys())


def log(msg):
    line = f'{time.strftime("%H:%M:%S", time.gmtime())} {msg}'
    print(line, flush=True)
    with open(D / 'driver.log', 'a') as fh:
        fh.write(line + '\n')


def loads(path):
    return [tuple(map(float, m.groups())) for m in LOAD.finditer(path.read_text(errors='replace'))] \
        if path.exists() else []


def exit_code(path, fallback):
    """The command's exit code as run-locked.sh recorded it ('exit N'); *fallback* if absent."""
    m = re.findall(r'^exit (\d+)$', path.read_text(), re.M) if path.exists() else []
    return int(m[-1]) if m else fallback


def soak_loads(run):
    """(1, 5, 15)-min loads row.zsh stamped immediately before and after the soak (load.txt), or None."""
    out = {}
    path = run / 'load.txt'
    for line in path.read_text().splitlines() if path.exists() else ():
        tag, _, rest = line.partition(' ')
        if tag in ('before', 'after'):
            m = re.search(r'\{ ([\d.]+) ([\d.]+) ([\d.]+) \}', rest)
            out[tag] = tuple(map(float, m.groups()))
    return out.get('before'), out.get('after')


def project_records(run):
    counts = {}
    for f in [*sorted(run.glob('watcher-*.log')), run / 'native-rollback.log', run / 'harness.out']:
        if not f.exists():
            continue
        for line in f.read_text(errors='replace').splitlines():
            m = RECORD.match(line)
            if m and m[3].removeprefix('sphinx.').split('.')[0] in PROJECT_NS:
                counts[m[1]] = counts.get(m[1], 0) + 1
    return counts


def run_one(run_id, tree, cls):
    run = RUNS / run_id
    if (run / 'DONE').exists():
        return json.loads((run / 'DONE').read_text())
    if run.exists():   # an interrupted earlier attempt: keep it, start a fresh folder
        run.rename(run.with_name(f'{run.name}.interrupted-{int(time.time())}'))
    run.mkdir(parents=True)
    clone = D / f'rm-{tree}'
    log(f'start {run_id} tree={tree} class={cls}')
    brc = call(['zsh', LOCKED, 'build', str(run / 'build-lock.txt'), 'zsh', str(D / 'row.zsh'), 'build', str(clone),
                str(run)])
    soak = str(D / f'wt-{tree}' / 'tests/conductor/soak.py')
    t0 = time.time()
    rc = call(['zsh', LOCKED, 'measure', str(run / 'measure.txt'), 'zsh', str(D / 'row.zsh'), 'soak', str(clone),
               str(run), soak, str(clone), BENCH, str(run), *COMMON, *CLASSES[cls]],
              env={**os.environ, 'M7_PREWAIT': str(PREWAIT.get(cls, 1.8))})
    po = subprocess.run(['shasum', '-a', '256', '-c', str(D / 'po-master-before.sha256')], cwd=clone,
                        capture_output=True, text=True)
    (run / 'po-final.log').write_text(po.stdout + po.stderr)
    restore_pristine()
    brc = exit_code(run / 'build-lock.txt', brc)
    rc = exit_code(run / 'measure.txt', rc)
    up = loads(run / 'measure.txt')
    before, after = soak_loads(run)
    reasons = []
    if brc:
        reasons.append(f'warm build rc={brc}')
    if rc:
        reasons.append(f'soak rc={rc}')
    if po.returncode:
        reasons.append('PO checksum differs after run')
    if len(up) < 2 or before is None or after is None:
        reasons.append('uptime/load before or after missing')
    else:   # the rule (plan §5) on both records: run-locked's uptime and row.zsh's stamps around the soak
        if max(up[0][0], up[0][1], before[0], before[1]) > MAX_LOAD:
            reasons.append(f'load before {up[0]} {before}')
        if max(up[-1][0], after[0]) > MAX_LOAD:
            reasons.append(f'load after {up[-1]} {after}')
    recs = project_records(run)
    if tree == 'warn' and recs.get('INFO', 0) + recs.get('DEBUG', 0):
        reasons.append(f'WARN arm printed project records {recs}')
    if not (run / 'summary.json').exists():
        reasons.append('no summary.json')
    done = dict(run=run_id, tree=tree, cls=cls, build_rc=brc, rc=rc, po_ok=po.returncode == 0,
                load_before=before, load_after=after,
                uptime_before=up[0] if up else None, uptime_after=up[-1] if len(up) > 1 else None,
                project_records=recs, valid=not reasons, reasons=reasons, measure_wall_s=round(time.time() - t0, 1))
    (run / 'DONE').write_text(json.dumps(done))
    log(f'end {run_id} rc={rc} valid={not reasons} {reasons}')
    return done


def run_pair(pair_id, comp, cls, head_first):
    order = ['head', CONTROL[comp]] if head_first else [CONTROL[comp], 'head']
    runs = [run_one(f'{pair_id}-{tree}', tree, cls) for tree in order]
    valid = all(r['valid'] for r in runs)
    rec = dict(pair=pair_id, comparison=comp, cls=cls, order=order, valid=valid, runs=[r['run'] for r in runs],
               reasons=[x for r in runs for x in r['reasons']])
    state = D / 'state.jsonl'
    done_pairs = {json.loads(l)['pair'] for l in state.read_text().splitlines()} if state.exists() else set()
    if pair_id not in done_pairs:
        with open(state, 'a') as fh:
            fh.write(json.dumps(rec) + '\n')
    return valid


def cycles(first, last, plan):
    replacements = []
    for k in range(first, last + 1):
        for comp, cls in plan:
            head_first = k % 2 == 0          # R95-1: odd cycles control first, even cycles HEAD first
            if not run_pair(f'c{k:02d}-{comp}-{cls}', comp, cls, head_first):
                replacements.append((comp, cls, head_first))
    used, i = {}, 0
    while i < len(replacements):
        comp, cls, head_first = replacements[i]
        used[(comp, cls)] = used.get((comp, cls), 0) + 1
        tag = f'r{first:02d}x{i + 1:02d}-{comp}-{cls}'
        if used[(comp, cls)] > MAX_REPLACEMENTS:
            log(f'replacement cap reached for {comp}-{cls}')
        elif not run_pair(tag, comp, cls, head_first):   # a replacement keeps the order of the pair it replaces
            replacements.append((comp, cls, head_first))
        i += 1


def main():
    if (D / 'LEFTOVER').exists():   # review V7-S2: never start over processes a previous stop could not end
        print(f'refused: {D / "LEFTOVER"} exists; check the processes it lists, then move it away',
              file=sys.stderr, flush=True)
        log(f'start refused: {D / "LEFTOVER"} exists')
        raise SystemExit(REFUSED_EXIT)
    # Installing handlers also gives every child SIGINT at its default disposition (a caught signal resets on exec),
    # even when the driver itself was started with SIGINT ignored (a background shell job). SIGHUP only if it was not
    # inherited as ignored, so an operator's nohup keeps its meaning (review V7-N1).
    handled = [signal.SIGTERM, signal.SIGINT]
    if signal.getsignal(signal.SIGHUP) is not signal.SIG_IGN:
        handled.append(signal.SIGHUP)
    for sig in handled:
        signal.signal(sig, cleanup)
    try:
        run_phase(sys.argv[1])
    except SystemExit:
        if stop_signal is not None:
            log(f'stopped by signal {signal.Signals(stop_signal).name}; any running child group was sent '
                f'{STOP_SIGNAL_TO_GROUP.name} and waited for; catalogues restored next')
        raise
    finally:
        try:
            for sig in handled:
                signal.signal(sig, signal.SIG_IGN)      # nothing may interrupt the restore
        finally:
            restore_pristine()                          # runs even if a signal lands before the SIG_IGN (review S2)
            try:
                left = leftover_processes()
            except DetectionIncomplete as exc:
                left = [f'detection incomplete: {exc}']
            if left:
                (D / 'LEFTOVER').write_text(time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()) + ' after '
                                            + (f'stop by {signal.Signals(stop_signal).name}' if stop_signal else
                                               'the run') + '\n' + '\n'.join(left) + '\n')
                log(f'LEFTOVER: processes still in a measured m7 clone after the restore (not signalled): {left}')
                # review V8-N1: SystemExit(99) replaces whatever was in flight; record that first
                pending = sys.exc_info()
                log('exception replaced by exit 99: ' + (''.join(traceback.format_exception(*pending)).rstrip()
                                                         if pending[0] is not None else 'none (normal end)'))
                raise SystemExit(LEFTOVER_EXIT)


def run_phase(phase):
    subprocess.Popen(['zsh', str(D / 'loadhist.zsh'), str(os.getpid())], start_new_session=True)
    if phase != 'pilot':
        assert set(PREWAIT) == set(CLASSES), 'prewait.json must give every class its threshold'
        log(f'pre-wait thresholds {PREWAIT}; blocked clock counts 1-min load > {WAIT_LOAD}')
        since = (sys.argv[3] if len(sys.argv) > 3 else time.strftime('%Y-%m-%dT%H:%M:%S', time.gmtime()))
        log(f'{phase} start; blocked-load clock from {since}')
        threading.Thread(target=watchdog, args=(since,), daemon=True).start()
    if phase == 'pilot':
        for comp, cls in CYCLE:
            run_pair(f'p00-{comp}-{cls}', comp, cls, False)
        log('pilot finished')
    elif phase == 'counted':
        cycles(1, int(sys.argv[2]) if len(sys.argv) > 2 else 10, CYCLE)
        log('counted cycles finished')
    elif phase == 'extend':   # §5 INCONCLUSIVE: extra cycles for one class and comparison
        cls, comp, first, last = sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5])
        cycles(first, last, [(comp, cls)])
        log(f'extension {comp}-{cls} {first}-{last} finished')


if __name__ == '__main__':
    main()
