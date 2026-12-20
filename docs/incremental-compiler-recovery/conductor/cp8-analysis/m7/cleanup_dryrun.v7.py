#!/usr/bin/env python3
"""Dry run of driver.py's cleanup path only (no measure lock, no soak, no clone touched).

Usage: cleanup_dryrun.py            -> runs every scenario in a child process and reports
       cleanup_dryrun.py SCENARIO   -> one scenario (internal)
Each scenario imports driver.py, points its D at a temporary folder S/cp8/m7/dryrun-<pid> holding fake pristine and
fake clone catalogues, makes one fake clone catalogue differ, and stops the driver the way the BLOCKED watchdog does
(SIGTERM to its own pid from another thread). cleanup(): the parent moves the temporary folder to S/trash.
"""
import importlib.util, os, shutil, signal, subprocess, sys, threading, time
from pathlib import Path

M7 = Path('/private/tmp/claude-501/s/796286061145/scratchpad/cp8/m7')
TRASH = Path('/private/tmp/claude-501/s/796286061145/scratchpad/trash')
FIX = M7 / 'dryrun-fixtures'   # soak_like.py and row_like.zsh: copies of the reviewer's models (review-m7-cleanup/)
SOAK_MARKER = None              # set per scenario: the soak-like child writes its detached pid here, "<marker>.cleaned" in finally
RUNLOCKED_LIKE = 'trap "exit 143" TERM; trap "exit 130" INT; zsh %s %s/soak_like.py %s; echo "exit $?"'
CHILDREN = {
    # like run-locked.sh: zsh with TERM and INT traps and a foreground child
    'trap_exits': ['zsh', '-c', 'trap "exit 143" TERM; trap "exit 130" INT; /bin/sleep 300'],
    # a group that ignores SIGINT and SIGTERM: only the SIGKILL escalation can end it
    'ignores_term': ['/bin/sh', '-c', 'trap "" INT TERM; while :; do /bin/sleep 1; done'],
}


def soak_shaped(marker):
    """run-locked-like zsh -> row-like zsh -> execv wrapper -> soak-like Python with a session-detached child and a
    try/finally (review B1(d))."""
    return ['zsh', '-c', RUNLOCKED_LIKE % (FIX / 'row_like.zsh', FIX, marker)]


def load_driver(tmp):
    spec = importlib.util.spec_from_file_location('driver', os.environ.get('M7_DRIVER', str(M7 / 'driver.py')))
    d = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(d)
    d.D = tmp
    d.KILL_AFTER_S = 3 if os.environ.get('M7_FAST_KILL') else getattr(d, 'KILL_AFTER_S', None)
    # ignores_term needs the escalation within the dry run's timeout; the other scenarios keep the driver's own value
    return d


def make_tree(tmp):
    for lang in ('vi', 'fr'):
        (tmp / 'pristine' / lang).mkdir(parents=True)
        (tmp / 'pristine' / lang / 'blender_manual.po').write_text(f'pristine {lang}\n')
        for tree in ('base', 'head', 'warn'):
            f = tmp / f'rm-{tree}' / 'tests/locale' / lang / 'LC_MESSAGES/blender_manual.po'
            f.parent.mkdir(parents=True)
            f.write_text(f'pristine {lang}\n')
    (tmp / 'rm-warn/tests/locale/vi/LC_MESSAGES/blender_manual.po').write_text('EDITED by a soak\n')


def scenario(name, tmp):
    d = load_driver(tmp)
    signal.signal(signal.SIGTERM, d.cleanup)
    signal.signal(signal.SIGINT, d.cleanup)
    if name not in ('zombie_group', 'starting_window'):   # these deliver their stop themselves
        threading.Timer(2, lambda: os.kill(os.getpid(), signal.SIGTERM)).start()
    marker = str(tmp / 'soak-marker')
    if name == 'main_real':        # review S3: the real driver.main(), with a stub phase that runs the soak-shaped tree
        sys.argv = ['driver.py', 'stub']
        d.run_phase = lambda phase: (d.call(soak_shaped(marker)), print('NOT STOPPED'))
        d.main()
        return
    try:
        if name in CHILDREN:
            d.call(CHILDREN[name])
        elif name == 'between_steps':          # the stop lands while no child runs
            time.sleep(10)
        elif name == 'soak_shaped':          # review B1(d)
            d.call(soak_shaped(marker))
        elif name == 'starting_window':      # review S1: the stop lands inside Popen(), before `child` is assigned
            real = subprocess.Popen
            class LatePopen(real):
                def __init__(self, *a, **k):
                    super().__init__(*a, **k)
                    os.kill(os.getpid(), signal.SIGTERM)   # handled now, while d.starting is True
                    time.sleep(0.2)
            d.subprocess.Popen = LatePopen
            try:
                d.call(soak_shaped(marker))
            finally:
                d.subprocess.Popen = real
        elif name == 'double_signal':          # a second stop while the first is being handled changes nothing
            threading.Timer(2.2, lambda: os.kill(os.getpid(), signal.SIGTERM)).start()
            d.call(CHILDREN['trap_exits'])
        elif name == 'zombie_group':           # the stop lands when the child group is only an unreaped zombie
            d.child = subprocess.Popen(['/bin/sh', '-c', 'exit 0'], start_new_session=True)
            time.sleep(0.5)
            d.cleanup(signal.SIGTERM, None)    # must not raise PermissionError
            d.child.wait()
            d.check_stop()
        print('NOT STOPPED')
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)   # as driver.main(): nothing may interrupt the restore
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        d.restore_pristine()


def main():
    if len(sys.argv) > 1:
        scenario(sys.argv[1], Path(sys.argv[2]))
        return
    ok = True
    names = os.environ.get('M7_SCENARIOS', 'trap_exits ignores_term between_steps zombie_group double_signal '
                                           'soak_shaped starting_window main_real').split()
    for name in names:
        tmp = M7 / f'dryrun-{os.getpid()}-{name}'
        make_tree(tmp)
        t0 = time.monotonic()
        env = dict(os.environ, M7_FAST_KILL='1') if name == 'ignores_term' else os.environ
        # output to files, not pipes: an orphaned fixture process (a failing negative control) would hold a pipe open
        with open(tmp / 'out.txt', 'w') as so, open(tmp / 'err.txt', 'w') as se:
            proc = subprocess.run([sys.executable, '-I', __file__, name, str(tmp)], stdout=so, stderr=se, timeout=400,
                                  env=env)
        r = subprocess.CompletedProcess(proc.args, proc.returncode, (tmp / 'out.txt').read_text(),
                                        (tmp / 'err.txt').read_text())
        dt = time.monotonic() - t0
        restored = all((tmp / f'rm-{t}' / 'tests/locale' / l / 'LC_MESSAGES/blender_manual.po').read_text()
                       == f'pristine {l}\n' for t in ('base', 'head', 'warn') for l in ('vi', 'fr'))
        time.sleep(0.5)
        pattern = 'sleep 300|sleep 371|while :; do /bin/sleep 1|dryrun-fixtures/soak_like.py'
        left = subprocess.run(['pgrep', '-f', pattern], capture_output=True, text=True).stdout.split()
        soak, extra_ok = '', True
        m = tmp / 'soak-marker'
        if m.exists():                        # soak-shaped: the detached child must be gone and the finally must have run
            pid = int(m.read_text())
            detached_alive = subprocess.run(['/bin/kill', '-0', str(pid)], capture_output=True).returncode == 0
            finally_ran = (tmp / 'soak-marker.cleaned').exists()
            soak = f' soak_finally_ran={finally_ran} detached_child_alive={detached_alive}'
            extra_ok &= finally_ran and not detached_alive
        logged = ''
        if name == 'main_real':
            text = (tmp / 'driver.log').read_text() if (tmp / 'driver.log').exists() else ''
            logged = f" stop_logged={'stopped by signal SIGTERM' in text}"
            extra_ok &= 'stopped by signal SIGTERM' in text
        # cleanup: stop only the exact pids this dry run's fixture recorded (soak-like process and its detached
        # child), so a failing negative control leaves nothing behind; never a pattern-based kill.
        for f in (tmp / 'soak-marker', tmp / 'soak-marker.self'):
            if f.exists():
                subprocess.run(['/bin/kill', '-KILL', f.read_text().strip()], capture_output=True)
        driver_tb = ('m7/driver' in r.stderr and 'Traceback' in r.stderr) or 'cleanup_dryrun.py", line' in r.stderr
        good = r.returncode == 143 and restored and extra_ok and not left and 'NOT STOPPED' not in r.stdout and not driver_tb
        ok &= good
        print(f'{name:15} exit={r.returncode} seconds={dt:.1f} catalogue_restored={restored} leftover_pids={left}'
              f'{soak}{logged} driver_traceback={driver_tb} -> {"PASS" if good else "FAIL"}')
        if r.stderr.strip():
            print('   stderr:', r.stderr.strip().replace('\n', '\n   '))
        shutil.move(str(tmp), str(TRASH / f'{tmp.name}.{int(time.time())}'))
    print('ALL PASS' if ok else 'SOME FAILED')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
