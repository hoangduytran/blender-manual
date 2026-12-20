#!/usr/bin/env python3
"""C4p-4 item 4: real cold managed ``liveall`` start on a disposable Reduced Manual copy.

Phases (each a separate LiveHTML session started and stopped with the project's launcher):

1. cold:     no build/ at all, IS_PILLING_REPEATABLE unset (default off);
2. pills-on: restart with IS_PILLING_REPEATABLE=1, nothing else changed;
3. pills-off: restart with the setting unset again (toggle back).

After each start: manual_config.json per language (exists, mtime, equals get_config),
GET /api/get_config (status, headers, body, secret scan), reading_hints.json over HTTP/1.1
(200 + ETag, then If-None-Match -> 304 with no body; en -> 404), and a snapshot (bytes and
mtime) of every page, repeatable.po and reading_hints.json. Restarts must leave the snapshot
unchanged and their logs must show no render. Each session is stopped with ``launcher.py stop``.

Usage: cold_live.py COPY OUT PORT
cleanup(): stops the session this script started (launcher stop, then SIGINT/SIGKILL of its own
process group). The configuration is passed only through the environment, so there is nothing on
disk to restore.
"""

import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

PY = sys.executable
LANGS = ('en', 'vi', 'fr')
ROOT_REL = 'build/tests'
BASE_ENV = {'BF_MANAGED_BUILD': '1', 'BF_LIVEHTML_MIHR': '1', 'BF_NO_TOUCH_RST': '1',
            'PYTHONDONTWRITEBYTECODE': '1'}
# Lines that would mean rendering or translation work during a session's startup.
WORK_PATTERNS = {
    'sphinx_reading': r'reading sources',
    'sphinx_writing': r'writing output',
    'sphinx_build_cmd': r'sphinx(-build| build)',
    'stage6_batch': r'STAGE6 batch started',
    'mihr_render': r'MIHR (publish|partition|render)',
    'native_snapshot': r'native snapshot',
    'mo_compile': r'(?i)compil(ed|ing) .*\.mo|mo compile|smart_mo',
    'repeat_extract': r'(?i)repeatable\.po|REPEAT (records|extract)',
    'build_verified': r'Managed build verified',
}
SECRET_PATTERNS = r'(?i)password|secret|token|api[_-]?key|/Users/|/Volumes/|/private/|HOME'


class Session:
    def __init__(self, copy: Path, out: Path, port: int):
        self.copy, self.out, self.port = copy, out, port
        self.proc = None
        self.log = None

    def env(self, extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith('BF_') and k != 'IS_PILLING_REPEATABLE'}
        env.update(BASE_ENV)
        env.update(extra)
        return env

    def launcher(self, command, extra, **kw):
        argv = [PY, '-B', str(self.copy / 'tools' / 'launcher.py'), command, '--build-root', ROOT_REL,
                '--langs', 'en,vi,fr']
        if command == 'liveall':
            argv += ['--jobs', 'auto', '--local', '--no-open', '--port', str(self.port)]
        return argv, self.env(extra)

    def start(self, label, extra):
        argv, env = self.launcher('liveall', extra)
        self.log = self.out / f'liveall-{label}.log'
        self.extra = extra
        (self.out / f'command-{label}.txt').write_text(' '.join(f'{k}={v}' for k, v in {**BASE_ENV, **extra}.items())
                                                        + ' ' + ' '.join(argv) + '\n')
        t0 = time.time()
        self.proc = subprocess.Popen(argv, cwd=self.copy, env=env, stdout=self.log.open('w'),
                                     stderr=subprocess.STDOUT, start_new_session=True)
        deadline = time.monotonic() + 3600
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f'liveall exited {self.proc.returncode}')
            if self.ready():
                return t0, time.time() - t0
            time.sleep(0.2)
        raise TimeoutError('ready')

    def text(self):
        return self.log.read_text(errors='replace')

    def receipt_pending(self, lang):
        path = self.copy / ROOT_REL / '.translation_cache' / f'{lang}.compile-receipt.json'
        if not path.is_file():
            return True
        return bool(json.loads(path.read_bytes())['invalidation_state']['pending'])

    def ready(self):
        try:
            if any(request(self.port, f'/{lang}/index.html')[0] != 200 for lang in LANGS):
                return False
        except OSError:
            return False
        log = self.text()
        if log.rfind('STAGE6 batch started') > log.rfind('STAGE6 batch complete'):
            return False
        return not any(self.receipt_pending(lang) for lang in ('vi', 'fr'))

    def stop(self, label):
        if self.proc is None:
            return None
        argv, env = self.launcher('stop', self.extra)
        t0 = time.time()
        result = subprocess.run(argv, cwd=self.copy, env=env, capture_output=True, text=True, timeout=300)
        (self.out / f'stop-{label}.log').write_text(f'$ {" ".join(argv)}\nrc={result.returncode}\n'
                                                    + result.stdout + result.stderr)
        try:
            code = self.proc.wait(120)
        except subprocess.TimeoutExpired:
            code = 'timeout'
        self.proc = None
        return dict(launcher_rc=result.returncode, liveall_exit=code, seconds=round(time.time() - t0, 2))

    def cleanup(self):
        """Stop only the session this script started."""
        if self.proc is None or self.proc.poll() is not None:
            self.proc = None
            return
        try:
            self.stop('cleanup')
        except Exception:
            pass
        if self.proc is not None and self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGINT)
            try:
                self.proc.wait(60)
            except subprocess.TimeoutExpired:
                os.killpg(self.proc.pid, signal.SIGKILL)
        self.proc = None


def request(port, path, headers=None):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=15)
    try:
        conn.request('GET', path, headers=headers or {})
        response = conn.getresponse()
        body = response.read()
        return response.status, dict(response.getheaders()), body, response.version
    finally:
        conn.close()


def snapshot(root: Path):
    found = {}
    for lang in LANGS:
        out = root / lang
        for path in sorted(out.rglob('*.html')) + [out / 'repeatable.po', out / 'reading_hints.json',
                                                     out / 'searchindex.js']:
            if path.is_file():
                st = path.stat()
                found[str(path.relative_to(root))] = (hashlib.sha256(path.read_bytes()).hexdigest(), st.st_mtime_ns)
    return found


def probe(session, t0):
    root = session.copy / ROOT_REL
    status, headers, body, version = request(session.port, '/api/get_config')
    config = json.loads(body) if status == 200 else None
    result = dict(get_config=dict(status=status, http_version=version, headers=headers,
                                  body=body.decode(errors='replace'),
                                  secret_hits=sorted(set(re.findall(SECRET_PATTERNS, body.decode(errors='replace'))))),
                  manual_config={}, reading_hints={})
    for lang in LANGS:
        path = root / lang / 'manual_config.json'
        entry = dict(exists=path.is_file())
        if path.is_file():
            data = path.read_bytes()
            entry.update(mtime_after_start=path.stat().st_mtime >= t0, bytes=len(data),
                         content=json.loads(data), equals_get_config=json.loads(data) == config)
            s2, h2, b2, _ = request(session.port, f'/{lang}/manual_config.json')
            entry['served_status'] = s2
            entry['served_equals_file'] = b2 == data
        result['manual_config'][lang] = entry
    for lang in LANGS:
        s1, h1, b1, v1 = request(session.port, f'/{lang}/reading_hints.json')
        row = dict(first=dict(status=s1, http_version=v1, etag=h1.get('ETag'), bytes=len(b1),
                              cache_control=h1.get('Cache-Control'), connection=h1.get('Connection')))
        if s1 == 200:
            file = root / lang / 'reading_hints.json'
            row['first']['equals_file'] = file.is_file() and file.read_bytes() == b1
            s2, h2, b2, v2 = request(session.port, f'/{lang}/reading_hints.json', {'If-None-Match': h1['ETag']})
            row['revalidate'] = dict(status=s2, http_version=v2, etag=h2.get('ETag'), body_bytes=len(b2))
        result['reading_hints'][lang] = row
    return result


def work_counts(text):
    return {name: len(re.findall(pattern, text)) for name, pattern in WORK_PATTERNS.items()}


def main():
    copy, out, port = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), int(sys.argv[3])
    if not (copy / '.reduced-manual-owned').is_file():
        raise SystemExit('Refusing to run outside a marked Reduced Manual copy')
    if (copy / 'build').exists():
        raise SystemExit('The copy is not cold: build/ exists')
    out.mkdir(parents=True, exist_ok=True)
    session = Session(copy, out, port)
    report = {}
    try:
        phases = (('cold', {}), ('pills-on', {'IS_PILLING_REPEATABLE': '1'}), ('pills-off', {}))
        previous = None
        for label, extra in phases:
            t0, seconds = session.start(label, extra)
            time.sleep(2)  # let any post-startup publication finish before probing
            row = dict(startup_seconds=round(seconds, 2), probe=probe(session, t0))
            snap = snapshot(copy / ROOT_REL)
            row['snapshot_files'] = len(snap)
            if previous is not None:
                changed = sorted(k for k in set(snap) | set(previous) if snap.get(k) != previous.get(k))
                row['snapshot_changed'] = changed
            previous = snap
            row['log_work_counts'] = work_counts(session.text())
            row['stop'] = session.stop(label)
            ps = subprocess.run(['/bin/ps', '-axo', 'pid,command'], capture_output=True, text=True).stdout
            row['stray_processes'] = [line for line in ps.splitlines() if str(copy) in line]
            report[label] = row
            (out / 'report.json').write_text(json.dumps(report, indent=1, ensure_ascii=False))
    finally:
        session.cleanup()
    print(json.dumps({k: dict(startup_seconds=v['startup_seconds'], changed=v.get('snapshot_changed'),
                              work=v['log_work_counts'], stop=v['stop'], stray=v['stray_processes'])
                      for k, v in report.items()}, indent=1))


if __name__ == '__main__':
    main()
