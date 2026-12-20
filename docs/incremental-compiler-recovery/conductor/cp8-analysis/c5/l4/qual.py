"""L4 qualification on a disposable Reduced Manual clone: the catalogue copy retired (R-A).

Rows (each in its own build root under the clone):
  Conventional rows run `launcher.py build --langs en,vi` (a managed vi build needs the English inventory;
  run 1 used `html --lang vi` and stopped there: evidence-run1-invalid).
  G0  base tools, Git-off conventional touching build (l4c): writes the legacy copy (the "earlier build").
  LB  base tools, Git-off LiveHTML (l4b), one save: the copy is rewritten per accepted generation.
  MB  microbenchmark of what L4 removes: the normalized copy write and its parse.
  -- sync the clone's implementation to the L4 worktree --
  G1  L4, l4c: cache deleted, one save, touching build: legacy copy retired, only the edited document touched.
  G2  L4, l4c: identity migration (cache version 3) and one document's translations all cleared: exactly the
      documents whose shards change are touched, the edited page loses its translation, the environment kept.
  G3  L4, l4c: unchanged rebuild: nothing touched.
  L   L4, Git-off LiveHTML on l4b (legacy copy from LB): retired at start; a save is served; no copy written.
  LG  L4, Git-on LiveHTML (l4g): a save is served; no copy written.
  R1  L4, l4b: the recovery baseline made unreadable, LiveHTML restarted: replay rejected, a save served.
  R2  L4, l4b: baseline unreadable again, conventional touching build with one save: the compiler rejects the
      replay, has no cache, and touches only the edited document.

argv: CHECKOUT (marked .reduced-manual-owned) OUT BASE_WORKTREE L4_WORKTREE
"""
import json
import os
import pickle
import re
import signal
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

CHECKOUT, OUT, BASE, L4 = (Path(arg).resolve() for arg in sys.argv[1:5])
OUT.mkdir(parents=True, exist_ok=True)
if not (CHECKOUT / '.reduced-manual-owned').is_file():
    raise SystemExit('not a marked disposable clone')
TRASH = Path('/private/tmp/claude-501/s/796286061145/scratchpad/trash') / f'l4-qual-{int(time.time())}'
PO = CHECKOUT / 'tests/locale/vi/LC_MESSAGES/blender_manual.po'
SRC = CHECKOUT / 'tests/manual'
PY = sys.executable
LIVE_FLAGS = ('BF_LIVEHTML_MIHR', 'BF_LIVEHTML_MIHR_SYNC_FIND', 'BF_LIVEHTML_INCREMENTAL_RECOVERY',
              'BF_LIVEHTML_MIHR_DOM')
GIT_FLAGS = ('BF_LIVEHTML_ENVIRONMENT_GIT', 'BF_LIVEHTML_ENVIRONMENT_GIT_AUTHORITATIVE')
BASE_ENV = {k: v for k, v in os.environ.items() if not k.startswith('BF_')}
BASE_ENV.update(BF_MANAGED_BUILD='1', PYTHONDONTWRITEBYTECODE='1', PYTHONUNBUFFERED='1',
                BF_PATH_FOR_PRIVATE_GIT_LIVEHTML=str(OUT / 'private'))
CONVENTIONAL = {**BASE_ENV, 'BF_NO_TOUCH_RST': '0'}
LIVE_OFF = {**BASE_ENV, 'BF_NO_TOUCH_RST': '1', **dict.fromkeys(LIVE_FLAGS, '1')}
LIVE_ON = {**LIVE_OFF, **dict.fromkeys(GIT_FLAGS, '1')}
report = {}


def cache_dir(root):
    return CHECKOUT / 'build' / root / '.translation_cache'


def legacy_copy(root):
    path = cache_dir(root) / 'vi.po.snapshot'
    return {'exists': path.is_file(), 'bytes': path.stat().st_size if path.is_file() else None,
            'mtime_ns': path.stat().st_mtime_ns if path.is_file() else None}


def sync(production):
    result = subprocess.run([PY, '-B', str(L4 / 'tools/reduced_manual/fixture.py'), 'sync', '--target', str(CHECKOUT),
                             '--production', str(production)], capture_output=True, text=True, check=True)
    return json.loads(result.stdout[result.stdout.index('{'):])


def rst_mtimes():
    return {p.relative_to(SRC).with_suffix('').as_posix(): p.stat().st_mtime_ns for p in SRC.rglob('*.rst')}


def conventional(label, root):
    before = rst_mtimes()
    started = time.monotonic()
    with (OUT / f'{label}.log').open('w') as log:
        code = subprocess.run([PY, '-B', str(CHECKOUT / 'tools/launcher.py'), 'build', '--langs', 'en,vi', '--build-root',
                               f'build/{root}', '--local'], cwd=CHECKOUT, env=CONVENTIONAL, stdout=log,
                              stderr=subprocess.STDOUT).returncode
    seconds = round(time.monotonic() - started, 1)
    after = rst_mtimes()
    text = (OUT / f'{label}.log').read_text(errors='replace')
    return dict(exit=code, seconds=seconds, touched=sorted(d for d in after if after[d] != before.get(d)),
                compiler=[l.strip() for l in text.splitlines() if 'smart_mo_compile' in l][:12],
                sphinx=[l.strip() for l in text.splitlines() if 'updating environment' in l or 'reading sources' in l
                        or l.startswith('build succeeded') or 'outdated' in l][:8])


def entries():
    """(start, end, doc list, msgstr) of single-line translated entries."""
    pattern = re.compile(r'((?:#: [^\n]+\n)+)(?:#,[^\n]*\n)?msgid "(?P<id>[^"\n]+)"\nmsgstr "(?P<str>[^"\n]+)"\n')
    for match in pattern.finditer(PO.read_text(encoding='utf-8')):
        docs = sorted({ref.split('manual/', 1)[1].rsplit('.rst', 1)[0]
                       for ref in re.findall(r'\S+\.rst', match.group(1)) if 'manual/' in ref})
        yield match, docs


def edit(marker, exclude=()):
    """Append *marker* to a single-reference translation of a small page; return its document."""
    text = PO.read_text(encoding='utf-8')
    for match, docs in entries():
        doc = docs[0] if len(docs) == 1 else None
        if doc and 'glossary' not in doc and doc not in exclude and (SRC / f'{doc}.rst').is_file():
            PO.write_text(text[:match.end('str')] + marker + text[match.end('str'):], encoding='utf-8')
            return doc, match['str']
    raise RuntimeError('no entry')


def clear_document(doc):
    """Empty every single-line translation that references *doc*; return the documents whose shards change."""
    text = PO.read_text(encoding='utf-8')
    affected, cuts, samples = set(), [], []
    for match, docs in entries():
        if doc in docs:
            cuts.append((match.start('str'), match.end('str')))
            affected.update(d for d in docs if (SRC / f'{d}.rst').is_file())
            samples.append(match['str'])
    for start, end in reversed(cuts):
        text = text[:start] + text[end:]
    PO.write_text(text, encoding='utf-8')
    return sorted(affected), len(cuts), samples


def html(root, doc):
    path = CHECKOUT / 'build' / root / 'vi' / f'{doc}.html'
    return path.read_text(encoding='utf-8', errors='replace') if path.is_file() else ''


def start(label, root, env):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    log = (OUT / f'{label}.log').open('w')
    proc = subprocess.Popen([PY, '-B', str(CHECKOUT / 'tools/launcher.py'), 'liveall', '--build-root', f'build/{root}',
                             '--langs', 'vi', '--local', '--no-open', '--port', str(port)],
                            cwd=CHECKOUT, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    proc.port, proc.log = port, OUT / f'{label}.log'
    deadline = time.monotonic() + 1500
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f'LiveHTML exited {proc.returncode}: see {proc.log}')
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{port}/vi/index.html', timeout=5) as reply:
                if reply.status == 200:
                    proc.ready_s = round(time.monotonic() - (deadline - 1500), 1)
                    return proc
        except OSError:
            pass
        time.sleep(1)
    raise RuntimeError('not ready')


def served(proc, doc, marker, timeout=300):
    started = time.monotonic()
    while time.monotonic() - started < timeout:
        try:
            with urllib.request.urlopen(f'http://127.0.0.1:{proc.port}/vi/{doc}.html', timeout=5) as reply:
                if marker in reply.read().decode('utf-8', 'replace'):
                    return round(time.monotonic() - started, 2)
        except OSError:
            pass
        time.sleep(0.25)
    return None


def stop(proc):
    os.killpg(proc.pid, signal.SIGINT)
    proc.wait(timeout=180)
    text = proc.log.read_text(errors='replace')
    return [l.strip() for l in text.splitlines() if 'recovery rejected' in l or 'snapshot' in l.lower()
            or 'Traceback' in l][:10]


def live_row(label, root, env, marker):
    proc = start(label, root, env)
    after_start = legacy_copy(root)
    time.sleep(5)
    doc, _ = edit(marker)
    seconds = served(proc, doc, marker)
    time.sleep(3)
    row = dict(ready_s=proc.ready_s, copy_after_start=after_start, doc=doc, served_s=seconds,
               copy_after_save=legacy_copy(root))
    row['log'] = stop(proc)
    row['copy_after_stop'] = legacy_copy(root)
    return row


def spoil_baselines(root):
    """Move each recovery baseline to the trash and leave an unreadable file at its name (disposable root)."""
    spoiled = []
    for path in sorted(cache_dir(root).glob('vi.recovery-baseline-*')):
        TRASH.mkdir(parents=True, exist_ok=True)
        os.replace(path, TRASH / path.name)
        path.write_bytes(b'not a pickle')
        spoiled.append(path.name)
    return spoiled


original_po = PO.read_bytes()
try:
    report['sync_base'] = sync(BASE)
    report['G0'] = conventional('g0-base-conventional', 'l4c')
    report['G0']['copy'] = legacy_copy('l4c')
    report['LB'] = live_row('lb-base-live-git-off', 'l4b', LIVE_OFF, ' L4-LB')

    sys.path.insert(0, str(BASE / 'tools'))
    from common.po_catalog import load_po, write_po_atomic
    from common.semantic_identity import snapshot_contexts
    timings = {'load_po': [], 'write_copy': [], 'parse_copy': []}
    for _ in range(3):
        t = time.perf_counter(); catalog = load_po(str(PO)); timings['load_po'].append(time.perf_counter() - t)
        target = OUT / 'mb-copy.po'
        t = time.perf_counter(); write_po_atomic(target, snapshot_contexts(catalog), durable=False)
        timings['write_copy'].append(time.perf_counter() - t)
        t = time.perf_counter(); load_po(str(target)); timings['parse_copy'].append(time.perf_counter() - t)
    report['MB'] = {name: [round(v * 1000) for v in values] for name, values in timings.items()}
    report['MB']['copy_bytes'] = target.stat().st_size
    os.replace(target, OUT / 'mb-copy.po.discard')   # keeps nothing large in the evidence once measured
    TRASH.mkdir(parents=True, exist_ok=True)
    os.replace(OUT / 'mb-copy.po.discard', TRASH / 'mb-copy.po')

    report['sync_l4'] = sync(L4)
    # G1: cache deleted (moved to the trash), one save.
    TRASH.mkdir(parents=True, exist_ok=True)
    os.replace(cache_dir('l4c') / 'vi.pkl', TRASH / 'l4c-vi.pkl')
    doc, before_text = edit(' L4-G1')
    report['G1'] = dict(doc=doc, **conventional('g1-cache-deleted', 'l4c'))
    report['G1'].update(copy=legacy_copy('l4c'), served_marker=' L4-G1' in html('l4c', doc))
    # G2: identity migration and one document's translations cleared.
    cache_path = cache_dir('l4c') / 'vi.pkl'
    cache = pickle.loads(cache_path.read_bytes())
    report['G2_cache_version_before'] = cache['version']
    cache['version'] = 3
    cache_path.write_bytes(pickle.dumps(cache, protocol=pickle.HIGHEST_PROTOCOL))
    target_doc, _ = edit('', exclude=(doc,))    # a different small page; the empty marker changes nothing
    expected, cleared, samples = clear_document(target_doc)
    report['G2'] = dict(doc=target_doc, cleared_entries=cleared, expected_touched=expected,
                        **conventional('g2-identity-migration', 'l4c'))
    page = html('l4c', target_doc)
    report['G2']['cleared_translations_absent'] = not any(s in page for s in samples)
    report['G2']['touched_equals_expected'] = report['G2']['touched'] == expected
    # G3: unchanged.
    report['G3'] = conventional('g3-unchanged', 'l4c')
    report['L'] = live_row('l-live-git-off', 'l4b', LIVE_OFF, ' L4-L')
    report['L']['baselines'] = sorted(p.name for p in cache_dir('l4b').glob('vi.recovery-baseline-*'))
    report['LG'] = live_row('lg-live-git-on', 'l4g', LIVE_ON, ' L4-LG')
    report['R1_spoiled'] = spoil_baselines('l4b')
    report['R1'] = live_row('r1-live-replay-rejected', 'l4b', LIVE_OFF, ' L4-R1')
    report['R2_spoiled'] = spoil_baselines('l4b')
    doc, _ = edit(' L4-R2')
    report['R2'] = dict(doc=doc, **conventional('r2-conventional-replay-rejected', 'l4b'))
    report['R2'].update(copy=legacy_copy('l4b'), served_marker=' L4-R2' in html('l4b', doc))
finally:
    PO.write_bytes(original_po)
    (OUT / 'qual.json').write_text(json.dumps(report, indent=2))
print(json.dumps(report, indent=2))
