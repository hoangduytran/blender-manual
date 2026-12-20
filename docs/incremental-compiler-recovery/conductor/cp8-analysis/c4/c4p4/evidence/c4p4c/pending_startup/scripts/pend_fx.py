#!/usr/bin/env python3
"""Follow-up: start liveall with a pending vi generation over a v5 receipt pin; observe startup, then saves.

Usage: pend.py CHECKOUT OUT LABEL ACTION...   (actions as drive.py; 'wait' = wait up to 120 s more)
Unlike drive.start(), readiness does not require 'no pending' (the pending generation may fail):
it waits for /vi/index.html, then up to 180 s for idle, and records the state either way.
cleanup(): Driver.cleanup (stops the LiveHTML process group this run started).
"""
import json, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import drive

def start(d):
    import subprocess, threading
    stream = d.log.open('w', buffering=1)
    cmd = [sys.executable, '-B', str(d.checkout / 'tools' / 'launcher.py'), 'liveall', '--build-root',
           'build/tests', '--langs', 'en,vi,fr', '--jobs', 'auto', '--local', '--no-open', '--port', str(drive.PORT)]
    t0 = time.monotonic()
    d.proc = subprocess.Popen(cmd, cwd=d.checkout, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              start_new_session=True, text=True, errors='replace')
    def copy():
        for line in d.proc.stdout:
            stream.write(f'{time.monotonic() - t0:9.3f} {line}')
        stream.close()
    d.copier = threading.Thread(target=copy, daemon=True); d.copier.start()
    d.wait(lambda: d.get('/vi/index.html')[0] == 200, 600, 'serving')
    try:
        d.wait(d.idle, 180, 'idle after startup'); idle = True
    except TimeoutError:
        idle = False
    served = d.get('/vi/addons/rigify/rig_features.html')[1].decode('utf-8').count('soak OFFZ')
    d.rows.append(dict(action='start', startup_s=round(time.monotonic() - t0, 2), idle=idle, served_OFFZ=served, guard_vi=(d.root / '.doctrees' / 'vi' / '.mihr-environment-git').exists(),
                       states={l: d.state(l) for l in drive.LANGS}))

def main():
    checkout, out, label, *actions = sys.argv[1:]
    d = drive.Driver(Path(checkout).resolve(), Path(out).resolve(), label)
    try:
        start(d)
        for a in actions:
            if a == 'wait':
                time.sleep(120); d.rows.append(dict(action='wait', states={l: d.state(l) for l in drive.LANGS})); continue
            try:
                d.save(a)
            except (TimeoutError, RuntimeError) as exc:
                d.rows.append(dict(action=a, error=str(exc), states={l: d.state(l) for l in drive.LANGS}))
    finally:
        d.cleanup()

if __name__ == '__main__':
    main()
