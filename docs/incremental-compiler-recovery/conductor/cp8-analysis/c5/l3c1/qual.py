"""L3c-1 Q1 on the disposable Reduced Manual clone: SIGKILL a live listener, then start others.

Only processes this script starts are signalled. The root is created by a managed build in the clone."""
import os, signal, socket, subprocess, sys, time, json
from pathlib import Path
Q = Path('/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5l/L3c/L3c1'); E = Q / 'evidence'
R = Path('/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5l/L3b/rm'); W = Path(sys.argv[1]); PY = sys.argv[2]
ROOT = R / 'build/l3c1q'; PREFIX = '.serve_docs_reload.'
env = {k: v for k, v in os.environ.items() if not k.startswith('BF_')}
env.update(BF_MANAGED_BUILD='1', PYTHONDONTWRITEBYTECODE='1', PYTHONUNBUFFERED='1',
           BF_PATH_FOR_PRIVATE_GIT_LIVEHTML=str(E / 'private'))
def log(*a):
    print(*a, flush=True)
def markers():
    return {p.name: p.read_text() for p in sorted(ROOT.glob(PREFIX + '*'))}
def free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0)); return s.getsockname()[1]
started = []
def serve(port, name):
    out = open(E / f'{name}.log', 'w')
    p = subprocess.Popen([PY, '-B', str(R / 'tools/serve_docs.py'), '--build-dir', str(ROOT), '--port', str(port),
                          '--no-search-html-rebuild', '--quiet'], cwd=R, env=env, stdout=out, stderr=subprocess.STDOUT)
    started.append(p)
    deadline = time.monotonic() + 60
    while not (ROOT / f'{PREFIX}{port}').exists():
        if p.poll() is not None or time.monotonic() > deadline:
            raise SystemExit(f'{name} did not publish its marker (rc={p.poll()}); see {name}.log')
        time.sleep(0.1)
    return p
# tools of the L3c-1 worktree
subprocess.run(['rsync', '-a', '--delete', '--exclude', '__pycache__', f'{W}/tools/', f'{R}/tools/'], check=True)
log('tools synced from', W)
if not (ROOT / '.resource-only-v1').exists():
    t = time.monotonic()
    rc = subprocess.run([PY, '-B', 'tools/launcher.py', 'build', '--langs', 'en,vi', '--build-root', 'build/l3c1q'],
                        cwd=R, env=env, stdout=open(E / 'build.log', 'w'), stderr=subprocess.STDOUT).returncode
    log('build rc', rc, f'{time.monotonic() - t:.0f}s'); assert rc == 0
log('markers before:', markers())
try:
    pa, pb, pc = free_port(), free_port(), free_port()
    a = serve(pa, 'A'); log('A', a.pid, 'port', pa, 'markers:', markers())
    a.send_signal(signal.SIGKILL); a.wait(); log('A killed with SIGKILL; markers:', markers())
    assert markers().get(f'{PREFIX}{pa}') == str(a.pid), 'SIGKILL left no stale marker to sweep'
    b = serve(pb, 'B'); log('B', b.pid, 'port', pb, 'markers:', markers())
    assert f'{PREFIX}{pa}' not in markers(), 'the dead listener marker survived B start'
    c = serve(pc, 'C'); log('C', c.pid, 'port', pc, 'markers:', markers())
    assert markers() == {f'{PREFIX}{pb}': str(b.pid), f'{PREFIX}{pc}': str(c.pid)}, 'a live marker was removed'
    r = subprocess.run([PY, '-B', str(R / 'tools/serve_docs.py'), '--build-dir', str(ROOT), '--port', str(pb), '--reload'],
                       cwd=R, env=env, capture_output=True, text=True)
    log('reload B rc', r.returncode, r.stdout.strip(), r.stderr.strip()[-200:])
    time.sleep(3); log('after reload, B alive:', b.poll() is None, 'markers:', markers())
    for p in (b, c):
        p.send_signal(signal.SIGTERM); p.wait(timeout=30)
    log('B and C stopped with SIGTERM; rc', b.returncode, c.returncode, 'markers:', markers())
    assert markers() == {}
    log('removal lines:', [l.strip() for n in 'ABC' for l in open(E / f'{n}.log') if 'stale reload marker' in l])
    log('Q1 PASS')
finally:
    for p in started:
        if p.poll() is None:
            p.kill(); p.wait()
