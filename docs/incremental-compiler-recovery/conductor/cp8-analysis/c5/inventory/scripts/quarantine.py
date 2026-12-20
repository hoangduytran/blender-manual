"""Task B (owner 02:03): one-time quarantine of verified obsolete real-root artefacts.

``quarantine.py inventory``  writes quarantine/inventory.tsv and quarantine/checks.json (reads only).
``quarantine.py move``       re-runs every check for each item immediately before moving it and moves only
                             items whose checks all pass, one explicit path at a time, with ``command mv -n``.
Nothing is deleted. Paths are listed explicitly (os.listdir + exact-name match), never passed as globs.
"""
import hashlib, json, os, re, stat, subprocess, sys, time
from pathlib import Path

REPO = Path('/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/blender-manual')
QROOT = Path('/Volumes/1TB_BK/hoangduytran/Dev/tran/blender-git/en-manual/quarantine-20261220')
OUT = Path('/private/tmp/claude-501/s/796286061145/scratchpad/cp8/c5-inventory/quarantine')
TMP = Path('/tmp')
MARKER = re.compile(r'^\.serve_docs_reload\.(\d+)$')
VIEW = re.compile(r'^manual-view-[A-Za-z0-9_]{8}$')
UID = os.getuid()


def run(*a):
    return subprocess.run(a, capture_output=True, text=True)


def sha(path):
    h = hashlib.sha256()
    with open(path, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def processes():
    return run('/bin/ps', '-axww', '-o', 'pid=,command=').stdout.splitlines()


def lsof_holders(path):
    r = run('/usr/sbin/lsof', '-nP', '--', str(path))
    return [l for l in r.stdout.splitlines()[1:]]


def unix_socket_holders(path):
    r = run('/usr/sbin/lsof', '-nP', '-U', '-Fn')
    return [l for l in r.stdout.splitlines() if l.startswith('n') and str(path) in l]


def candidates():
    items = []
    bm = REPO / 'build-managed'
    for name in sorted(os.listdir(bm)):
        if MARKER.match(name):
            items.append((bm / name, 'marker', f'serve_docs reload marker left by a warm-benchmark serve_docs run killed without a SIGTERM handler (pre-9f51a7d83); FS-1'))
    if (bm / '.manual-warm-benchmark.lock').is_file():
        items.append((bm / '.manual-warm-benchmark.lock', 'benchmark-lock', 'lock of tests/manual_warm_benchmark.py whose --build-root defaulted to build-managed; FS-3'))
    for root in ('build', 'build-managed'):
        for name in ('repeatable.pkl.gz', 'repeatable.fingerprint'):
            p = REPO / root / 'vi' / name
            if p.is_file():
                items.append((p, 'pkz', 'retired REPEAT PKZ pair: no reader or writer since 32710d5d2'))
    for name in sorted(os.listdir(TMP)):
        if VIEW.match(name):
            items.append((TMP / name, 'view-dir', 'LiveHTML serving-socket directory (watcher run_live TemporaryDirectory prefix manual-view-, dir /tmp)'))
    return items


def receipts_text():
    texts = {}
    for root in ('build', 'build-managed'):
        for p in sorted((REPO / root / '.translation_cache').iterdir()):
            if p.suffix == '.json':
                texts[str(p)] = p.read_text()
        for name in ('.warm-start-v1.json', '.serve_docs_opts'):
            if (REPO / root / name).is_file():
                texts[str(REPO / root / name)] = (REPO / root / name).read_text()
    return texts


def check(path, kind, procs):
    st = path.lstat()
    c = dict(path=str(path), kind=kind, size=st.st_size, mtime=time.strftime('%Y-%m-%dT%H:%M:%S%z', time.localtime(st.st_mtime)),
             uid=st.st_uid, problems=[], notes=[])
    if st.st_uid != UID:
        c['problems'].append(f'owner uid {st.st_uid} != {UID}')
    holders = lsof_holders(path)
    if holders:
        c['problems'].append(f'lsof holders: {holders}')
    named = [p for p in procs if str(path) in p or path.name in p]
    if named:
        c['problems'].append(f'named by live process: {named}')
    for f, text in receipts_text().items():
        if path.name in text:
            c['problems'].append(f'named in {f}')
    if kind == 'marker':
        port = MARKER.match(path.name)[1]
        listen = run('/usr/sbin/lsof', '-nP', f'-iTCP:{port}').stdout.strip()
        if listen:
            c['problems'].append(f'port {port} in use: {listen}')
        pid = path.read_text().strip()
        c['marker_pid'] = pid
        alive = run('/bin/ps', '-p', pid, '-o', 'command=').stdout.strip()
        c['marker_pid_now'] = alive or 'not running'
        if 'serve_docs' in alive or 'blender-manual' in alive:
            c['problems'].append(f'marker pid {pid} alive as {alive}')
    if kind in ('marker', 'benchmark-lock', 'pkz'):
        bench = [p for p in procs if 'manual_warm_benchmark' in p or ('serve_docs' in p and str(REPO) + '/build' in p)]
        if bench:
            c['problems'].append(f'benchmark/serve_docs on the real roots running: {bench}')
        c['sha256'] = sha(path)
    if kind == 'pkz':
        c['notes'].append('warm-start receipt of build-managed covers vi/ but its inputs (tools/, newest mtime after the receipt) already differ: the receipt cannot match today; build/ has no warm-start receipt')
    if kind == 'view-dir':
        entries = os.listdir(path)
        c['entries'] = entries
        if entries != ['control']:
            c['problems'].append(f'contents {entries} are not exactly the control socket')
        else:
            sst = (path / 'control').lstat()
            if not stat.S_ISSOCK(sst.st_mode):
                c['problems'].append('control is not a socket')
            if sst.st_uid != UID:
                c['problems'].append(f'control uid {sst.st_uid}')
            if lsof_holders(path / 'control') or unix_socket_holders(path / 'control'):
                c['problems'].append('control socket held')
        c['sha256'] = {'control': 'unix socket node: no content to hash'}
        # A cross-device mv (/tmp is device 16777229, the quarantine volume 16777244) cannot copy a socket:
        # BSD mv prints "is a socket (not copied)" and still removes the source (shown in socktest/).
        c['problems'].append('SKIP: moving a socket across devices deletes the socket node (mv copies then removes; '
                             'sockets are not copied). The owner forbade deletion; quarantine outside /tmp is on another device.')
    return c


def main(mode):
    OUT.mkdir(exist_ok=True)
    procs = [p for p in processes() if 'quarantine.py' not in p]
    items = candidates()
    results, manifest = [], []
    for path, kind, reason in items:
        c = check(path, kind, procs)
        c['reason'] = reason
        if mode == 'move' and not c['problems']:
            dest = QROOT / path.relative_to(REPO if path.is_relative_to(REPO) else Path('/'))
            dest.parent.mkdir(parents=True, exist_ok=True)
            before = sha(path)
            r = subprocess.run(['/bin/sh', '-c', 'command mv -n -- "$1" "$2"', 'mv', str(path), str(dest)], capture_output=True, text=True)
            ok = r.returncode == 0 and dest.is_file() and not path.exists() and sha(dest) == before
            c['moved'] = ok
            c['quarantine_path'] = str(dest)
            c['mv_stderr'] = r.stderr
            if ok:
                manifest.append((str(path), str(dest), before, c['size'], c['mtime']))
        results.append(c)
    with (OUT / ('inventory.tsv' if mode == 'inventory' else 'move-results.tsv')).open('w') as f:
        f.write('path\tkind\tsize\tmtime\tuid\treason\tdecision\tproblems\n')
        for c in results:
            decision = ('MOVED' if c.get('moved') else 'MOVE-FAILED') if 'moved' in c else ('SKIP' if c['problems'] else 'ELIGIBLE')
            f.write('\t'.join([c['path'], c['kind'], str(c['size']), c['mtime'], str(c['uid']), c['reason'], decision,
                               ' | '.join(c['problems'])]) + '\n')
    (OUT / f'checks-{mode}.json').write_text(json.dumps(results, indent=1))
    if mode == 'move':
        with (OUT / 'manifest.tsv').open('w') as f:
            f.write('original_path\tquarantine_path\tsha256\tsize\tmtime\n')
            for row in manifest:
                f.write('\t'.join(map(str, row)) + '\n')
    counts = {}
    for c in results:
        counts.setdefault((c['kind'], 'ok' if not c['problems'] else 'skip'), 0)
        counts[(c['kind'], 'ok' if not c['problems'] else 'skip')] += 1
    print(counts, len(manifest))


main(sys.argv[1])
