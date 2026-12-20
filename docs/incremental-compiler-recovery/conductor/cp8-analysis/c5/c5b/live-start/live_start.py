#!/usr/bin/env python3
"""C5b R44-1: one real cold managed ``liveall`` start (en, vi, fr) on a disposable Reduced Manual copy.

Usage: live_start.py COPY OUT PORT
The copy carries the C5b patch (fixture sync from the main checkout). The probe (OUT/probe/sitecustomize.py,
on PYTHONPATH) records configuration resolutions, prepare_actual calls and the snapshot the native worker
reads. The session is started and stopped with the copy's own launcher.

cleanup(): stops only the session this script started (launcher stop, then SIGINT/SIGKILL of its own
process group); nothing else. The copy itself is moved aside by the caller (see SUMMARY.md).
"""
import http.client, json, os, signal, subprocess, sys, time
from pathlib import Path

PY = sys.executable
LANGS = ('en', 'vi', 'fr')
ROOT_REL = 'build/tests'
BASE_ENV = {'BF_MANAGED_BUILD': '1', 'BF_LIVEHTML_MIHR': '1', 'BF_NO_TOUCH_RST': '1', 'PYTHONDONTWRITEBYTECODE': '1'}


def request(port, path):
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=15)
    try:
        conn.request('GET', path)
        r = conn.getresponse(); body = r.read()
        return r.status, len(body)
    finally:
        conn.close()


class Session:
    def __init__(self, copy, out, port):
        self.copy, self.out, self.port, self.proc = copy, out, port, None

    def env(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith('BF_') and k not in ('IS_PILLING_REPEATABLE', 'PYTHONPATH')}
        env.update(BASE_ENV, PYTHONPATH=str(self.out / 'probe'), C5B_PROBE_LOG=str(self.out / 'probe.jsonl'),
                   C5B_PROBE_DIR=str(self.out))
        return env

    def argv(self, command):
        argv = [PY, '-B', str(self.copy / 'tools' / 'launcher.py'), command, '--build-root', ROOT_REL, '--langs', 'en,vi,fr']
        return argv + (['--jobs', 'auto', '--local', '--no-open', '--port', str(self.port)] if command == 'liveall' else [])

    def receipt_pending(self, lang):
        path = self.copy / ROOT_REL / '.translation_cache' / f'{lang}.compile-receipt.json'
        return not path.is_file() or bool(json.loads(path.read_bytes())['invalidation_state']['pending'])

    def ready(self):
        try:
            if any(request(self.port, f'/{l}/index.html')[0] != 200 for l in LANGS):
                return False
        except OSError:
            return False
        log = self.log.read_text(errors='replace')
        if log.rfind('STAGE6 batch started') > log.rfind('STAGE6 batch complete'):
            return False
        return not any(self.receipt_pending(l) for l in ('vi', 'fr'))

    def start(self):
        self.log = self.out / 'liveall-cold.log'
        argv = self.argv('liveall')
        (self.out / 'command.txt').write_text(' '.join(f'{k}={v}' for k, v in BASE_ENV.items()) + ' PYTHONPATH=<probe> '
                                              + ' '.join(argv) + '\n')
        t0 = time.time()
        self.proc = subprocess.Popen(argv, cwd=self.copy, env=self.env(), stdout=self.log.open('w'),
                                     stderr=subprocess.STDOUT, start_new_session=True)
        while time.time() - t0 < 3600:
            if self.proc.poll() is not None:
                raise RuntimeError(f'liveall exited {self.proc.returncode}')
            if self.ready():
                return round(time.time() - t0, 2)
            time.sleep(0.5)
        raise TimeoutError('ready')

    def stop(self):
        t0 = time.time()
        r = subprocess.run(self.argv('stop'), cwd=self.copy, env=self.env(), capture_output=True, text=True, timeout=300)
        (self.out / 'stop.log').write_text(f'$ {" ".join(self.argv("stop"))}\nrc={r.returncode}\n{r.stdout}{r.stderr}')
        try:
            code = self.proc.wait(120)
        except subprocess.TimeoutExpired:
            code = 'timeout'
        self.proc = None
        return dict(launcher_stop_rc=r.returncode, liveall_exit=code, seconds=round(time.time() - t0, 2))

    def cleanup(self):
        """Stop only the session this script started."""
        if self.proc is None or self.proc.poll() is not None:
            self.proc = None
            return
        try:
            self.stop()
        except Exception:
            pass
        if self.proc is not None and self.proc.poll() is None:
            os.killpg(self.proc.pid, signal.SIGINT)
            try:
                self.proc.wait(60)
            except subprocess.TimeoutExpired:
                os.killpg(self.proc.pid, signal.SIGKILL)
        self.proc = None


def main():
    copy, out, port = Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve(), int(sys.argv[3])
    if not (copy / '.reduced-manual-owned').is_file():
        raise SystemExit('Refusing to run outside a marked Reduced Manual copy')
    if (copy / 'build').exists():
        raise SystemExit('The copy is not cold: build/ exists')
    session = Session(copy, out, port)
    report = {}
    try:
        report['startup_seconds'] = session.start()
        time.sleep(2)
        report['pages'] = {p: request(port, p) for p in
                           [f'/{l}/{d}' for l in LANGS for d in ('index.html', 'getting_started/index.html')]}
        report['session_snapshots'] = sorted(p.name for p in (copy / ROOT_REL).glob('.build_config.*.json'))
        report['stop'] = session.stop()
        ps = subprocess.run(['/bin/ps', '-axo', 'pid,command'], capture_output=True, text=True).stdout
        report['stray_processes'] = [l for l in ps.splitlines() if str(copy) in l]
    finally:
        session.cleanup()
        (out / 'report.json').write_text(json.dumps(report, indent=1))
    print(json.dumps(report, indent=1))


if __name__ == '__main__':
    main()
