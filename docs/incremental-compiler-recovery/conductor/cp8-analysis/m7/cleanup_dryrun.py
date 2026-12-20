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
CHILDREN = {
    # like run-locked.sh: zsh with a TERM trap and a foreground child
    'trap_exits': ['zsh', '-c', 'trap "exit 143" TERM; /bin/sleep 300'],
    # a group that ignores SIGTERM: only the SIGKILL escalation can end it
    'ignores_term': ['/bin/sh', '-c', 'trap "" TERM; while :; do /bin/sleep 1; done'],
}


def load_driver(tmp):
    spec = importlib.util.spec_from_file_location('driver', os.environ.get('M7_DRIVER', str(M7 / 'driver.py')))
    d = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(d)
    d.D = tmp
    d.KILL_AFTER_S = 3              # (v5 has no such setting: its cleanup waits a literal 120 s)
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
    if name != 'zombie_group':      # zombie_group delivers its stop itself
        threading.Timer(2, lambda: os.kill(os.getpid(), signal.SIGTERM)).start()
    try:
        if name in CHILDREN:
            d.call(CHILDREN[name])
        elif name == 'between_steps':          # the stop lands while no child runs
            time.sleep(10)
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
    names = os.environ.get('M7_SCENARIOS', 'trap_exits ignores_term between_steps zombie_group double_signal').split()
    for name in names:
        tmp = M7 / f'dryrun-{os.getpid()}-{name}'
        make_tree(tmp)
        t0 = time.monotonic()
        r = subprocess.run([sys.executable, '-I', __file__, name, str(tmp)], capture_output=True, text=True, timeout=300)
        dt = time.monotonic() - t0
        restored = all((tmp / f'rm-{t}' / 'tests/locale' / l / 'LC_MESSAGES/blender_manual.po').read_text()
                       == f'pristine {l}\n' for t in ('base', 'head', 'warn') for l in ('vi', 'fr'))
        left = subprocess.run(['pgrep', '-f', 'sleep 300|while :; do /bin/sleep 1'], capture_output=True, text=True).stdout.split()
        good = r.returncode == 143 and restored and not left and 'NOT STOPPED' not in r.stdout and 'Traceback' not in r.stderr
        ok &= good
        print(f'{name:14} exit={r.returncode} seconds={dt:.1f} catalogue_restored={restored} leftover_pids={left} '
              f'traceback={"Traceback" in r.stderr} -> {"PASS" if good else "FAIL"}')
        if r.stderr.strip():
            print('   stderr:', r.stderr.strip().replace('\n', '\n   '))
        shutil.move(str(tmp), str(TRASH / f'{tmp.name}.{int(time.time())}'))
    print('ALL PASS' if ok else 'SOME FAILED')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
