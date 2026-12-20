#!/usr/bin/env python3
"""C4p-4 item 2: drive a managed LiveHTML session on the disposable Reduced Manual copy.

Usage: drive.py CHECKOUT OUTDIR LABEL ACTION...

Actions (run in order after LiveHTML is ready):
  po:LANG:edit      append ' soak TOKEN' to two workload messages of LANG (workloads.json)
  po:LANG:restore   put LANG's original catalogue back
  rst:edit          append ' soak TOKEN' to one English paragraph (glossary/index.rst)
  rst:restore       put the original RST back
  stop              stop LiveHTML (SIGINT to its process group) -- implicit at the end

Each save waits until every translated language is idle with a newer rendered
generation (or, for RST, until the en page shows the token) and records the
log slice, receipt pins and whether native Sphinx rendered it.

cleanup(): stops the LiveHTML process group it started; it never restores
files on its own (the caller's sequence decides the final state), but it
records which files were left edited.
"""

import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import threading
import time
from urllib.request import urlopen

PORT = 18432
LANGS = ('vi', 'fr')
RST_DOC = 'glossary/index'
RST_LINE = 'This page lists definitions for terms used in Blender and this manual.'


class Driver:
    def __init__(self, checkout, out, label):
        self.checkout, self.out, self.label = checkout, out, label
        self.root = checkout / 'build' / 'tests'
        self.proc = None
        self.po = {lang: checkout / 'tests' / 'locale' / lang / 'LC_MESSAGES' / 'blender_manual.po' for lang in LANGS}
        self.rst = checkout / 'tests' / 'manual' / (RST_DOC + '.rst')
        orig = out / 'originals'
        orig.mkdir(parents=True, exist_ok=True)
        # Originals are captured once per checkout (the first run) so later runs restore the true originals.
        self.originals = {}
        for key, path in [*self.po.items(), ('rst', self.rst)]:
            saved = orig / f'{key}.orig'
            if not saved.exists():
                saved.write_bytes(path.read_bytes())
            self.originals[key] = saved.read_bytes()
        self.workloads = {g[0]['language']: g for g in json.loads((out / 'workloads.json').read_text())}
        self.rows = []
        self.log = out / f'watcher-{label}.log'

    def receipt(self, lang):
        return json.loads((self.root / '.translation_cache' / f'{lang}.compile-receipt.json').read_bytes())

    def state(self, lang):
        r = self.receipt(lang)
        s = r['invalidation_state']
        return dict(pending=bool(s['pending']), rendered=s['rendered_generation'],
                    pin=(r.get('environment_git') or {}).get('revision'),
                    pin_kind=(r.get('environment_git') or {}).get('kind'),
                    completed=(r.get('environment_git_completed') or {}).get('revision'))

    def text(self):
        return self.log.read_text(errors='replace')

    def get(self, path):
        with urlopen(f'http://127.0.0.1:{PORT}{path}', timeout=10) as response:
            return response.status, response.read()

    def idle(self):
        log = self.text()
        if log.rfind('STAGE6 batch started') > log.rfind('STAGE6 batch complete'):
            return False
        return all(not self.state(lang)['pending'] for lang in LANGS)

    def wait(self, check, timeout, what):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self.proc is not None and self.proc.poll() is not None:
                raise RuntimeError(f'LiveHTML exited {self.proc.returncode} while waiting for {what}')
            try:
                if check():
                    return
            except OSError:
                pass
            time.sleep(.05)
        raise TimeoutError(what)

    def start(self):
        stream = self.log.open('w', buffering=1)
        cmd = [sys.executable, '-B', str(self.checkout / 'tools' / 'launcher.py'), 'liveall', '--build-root',
               'build/tests', '--langs', 'en,vi,fr', '--jobs', 'auto', '--local', '--no-open', '--port', str(PORT)]
        t0 = time.monotonic()
        self.proc = subprocess.Popen(cmd, cwd=self.checkout, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     start_new_session=True, text=True, errors='replace')

        def copy():  # timestamp each line (seconds since start) for the per-language startup cost
            for line in self.proc.stdout:
                stream.write(f'{time.monotonic() - t0:9.3f} {line}')
            stream.close()
        self.copier = threading.Thread(target=copy, daemon=True)
        self.copier.start()
        self.wait(lambda: self.get('/vi/index.html')[0] == 200 and self.idle(), 3600, 'ready')
        startup = time.monotonic() - t0
        self.rows.append(dict(action='start', startup_s=round(startup, 2),
                              states={lang: self.state(lang) for lang in LANGS}))
        return startup

    def stop(self):
        if self.proc is None:
            return
        if self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGINT)
            try:
                self.proc.wait(180)
            except subprocess.TimeoutExpired:
                os.killpg(self.proc.pid, signal.SIGKILL)
                self.proc.wait(30)
        self.copier.join(30)
        self.rows.append(dict(action='stop', returncode=self.proc.returncode,
                              states={lang: self.state(lang) for lang in LANGS}))
        self.proc = None

    def write(self, path, data):
        tmp = path.with_name('.' + path.name + '.drive')
        tmp.write_bytes(data)
        os.replace(tmp, path)

    def po_edit(self, lang, token):
        data = self.originals[lang].decode('utf-8')
        group = self.workloads[lang][0]
        expected = []
        for entry in group['entries'][:2]:
            before = entry['before']
            new = f'{before.removesuffix(".")} soak {token}.'
            old_line = 'msgstr "' + before + '"'
            assert data.count(old_line) == 1, (lang, before[:40])
            data = data.replace(old_line, 'msgstr "' + new + '"')
            expected.append(new)
        self.write(self.po[lang], data.encode('utf-8'))
        return group['doc']

    def save(self, action):
        time.sleep(1.2)  # distinct mtimes
        self.wait(self.idle, 300, f'{action} idle')
        offset = len(self.text())
        before = {lang: self.state(lang) for lang in LANGS}
        kind, *rest = action.split(':')
        token = f'T{len(self.rows)}Z'
        t0 = time.monotonic()
        if kind == 'po':
            lang, op = rest
            doc = self.po_edit(lang, token) if op == 'edit' else self.workloads[lang][0]['doc']
            if op == 'restore':
                self.write(self.po[lang], self.originals[lang])
            langs, page = (lang,), f'/{lang}/{doc}.html'
            want = None if op == 'restore' else token
        else:
            op = rest[0]
            if op == 'edit':
                text = self.originals['rst'].decode('utf-8')
                assert text.count(RST_LINE) == 1
                self.write(self.rst, text.replace(RST_LINE, RST_LINE[:-1] + f' soak {token}.').encode('utf-8'))
            else:
                self.write(self.rst, self.originals['rst'])
            langs, page = LANGS, f'/en/{RST_DOC}.html'
            want = None if op == 'restore' else token

        def done():
            if kind == 'po' and not all(self.state(l)['rendered'] > before[l]['rendered']
                                        and not self.state(l)['pending'] for l in langs):
                return False
            status, body = self.get(page)
            text = body.decode('utf-8')
            return status == 200 and ((want in text) if want else ('soak T' not in text))
        self.wait(done, 600, action)
        elapsed = time.monotonic() - t0
        self.wait(self.idle, 300, f'{action} settle')
        log = self.text()[offset:]
        (self.out / f'slice-{self.label}-{len(self.rows):02d}-{action.replace(":", "_")}.log').write_text(log)
        row = dict(action=action, token=token, ack_s=round(elapsed, 2),
                   native={l: f'native snapshot {l}:' in log for l in LANGS},
                   mihr_lines=[ln for ln in log.splitlines() if re.search(r'MIHR (published|partition|multi|english)', ln)][:6],
                   refusals=[ln for ln in log.splitlines()
                             if re.search(r'(?i)refus|fall(s)? back|version not current|BuildEnvironmentError|Traceback|renderer failed', ln)][:20],
                   states={l: self.state(l) for l in LANGS})
        self.rows.append(row)

    def cleanup(self):
        """Stop only the LiveHTML process group this driver started; record edited files."""
        try:
            self.stop()
        finally:
            left = [key for key, path in [*self.po.items(), ('rst', self.rst)]
                    if path.read_bytes() != self.originals[key]]
            self.rows.append(dict(action='cleanup', files_left_edited=left))
            (self.out / f'drive-{self.label}.json').write_text(json.dumps(self.rows, indent=1, ensure_ascii=False))


def main():
    checkout, out, label, *actions = sys.argv[1:]
    d = Driver(Path(checkout).resolve(), Path(out).resolve(), label)
    try:
        d.start()
        for action in actions:
            if action == 'stop':
                break
            d.save(action)
    finally:
        d.cleanup()
    print(json.dumps(d.rows, indent=1, ensure_ascii=False)[:6000])


if __name__ == '__main__':
    main()
