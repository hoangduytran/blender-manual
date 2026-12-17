#!/usr/bin/env python3
"""Locale image/static override lifecycle on a Reduced Manual (managed build).

Steps, each followed by a one-shot managed build of en, vi and fr:

0. unchanged warm build (nothing may be copied, linked or rewritten);
1. create a Vietnamese image override and a Vietnamese static override
   (same relative path as a shared file, different bytes);
2. modify both overrides;
3. remove both overrides;
4. unchanged warm build again.

After every build it snapshots ``shared/``, ``en/``, ``vi/`` and ``fr/``
``_images`` and ``_static`` (type, inode, size, mtime, link target) and
reports exactly which entries changed. Expected: only the overridden vi
entries change, en/fr/shared never change, and unchanged builds change
nothing.

With ``--livehtml`` it then repeats create / modify / remove while LiveHTML
(``liveall``) is running and records, for each change, how long until the
HTTP server serves the new bytes for vi, that en and fr keep serving the
shared bytes, and which entries changed on disk.

Usage: override_lifecycle.py PROJECT OUT_DIR [--livehtml]
``cleanup()`` removes only the two override files this script created and
restores nothing else (it never touches catalogues).
"""

import argparse
import json
from hashlib import sha256
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
from urllib.request import urlopen

LANGS = ('en', 'vi', 'fr')


def snapshot(root: Path) -> dict:
    state = {}
    for area in ('shared', *LANGS):
        for kind in ('_images', '_static'):
            base = root / area / kind
            if not base.exists():
                continue
            for folder, names, files in os.walk(base):
                for name in names + files:
                    path = Path(folder) / name
                    info = path.lstat()
                    key = path.relative_to(root).as_posix()
                    if path.is_symlink():
                        state[key] = ('link', info.st_ino, os.readlink(path))
                    elif path.is_file():
                        state[key] = ('file', info.st_ino, info.st_size, info.st_mtime_ns)
    return state


def diff(before: dict, after: dict) -> dict:
    keys = before.keys() | after.keys()
    changed = sorted(k for k in keys if before.get(k) != after.get(k))
    return dict(count=len(changed),
                by_area={area: sum(1 for k in changed if k.startswith(area + '/')) for area in ('shared', *LANGS)},
                entries=changed[:20])


class Lifecycle:
    def __init__(self, project: Path, out: Path):
        self.project, self.out = project, out
        self.root = project / 'build' / 'tests'
        self.created = []
        shared_images = sorted((self.root / 'shared' / '_images').iterdir())
        self.image = shared_images[0].name
        self.image_override = project / 'tests' / 'locale' / 'vi' / '_images' / self.image
        self.static_name = 'css/theme_overrides.css'
        self.static_override = project / 'tests' / 'locale' / 'vi' / '_static' / self.static_name
        for path in (self.image_override, self.static_override):
            if path.exists():
                raise SystemExit(f'refusing: override already exists: {path}')

    def build(self, label):
        started = time.monotonic()
        result = subprocess.run([sys.executable, '-B', 'tools/launcher.py', 'build', '--build-root', 'build/tests',
                                 '--langs', 'en,vi,fr', '--jobs', 'auto', '--local'], cwd=self.project,
                                env={**os.environ, 'BF_MANAGED_BUILD': '1'}, capture_output=True, text=True)
        log = result.stdout + result.stderr
        (self.out / f'build-{label}.log').write_text(log)
        if result.returncode:
            raise RuntimeError(f'{label}: build failed ({result.returncode})')
        operations = [line for line in log.splitlines() if line.startswith(('STAGE5D', 'STAGE5', 'Managed build'))]
        return round(time.monotonic() - started, 2), operations

    def write(self, path: Path, data: bytes):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        if path not in self.created:
            self.created.append(path)

    def served(self, lang, relative):
        path = self.root / lang / relative
        return dict(link=path.is_symlink(), target=os.readlink(path) if path.is_symlink() else None,
                    sha=__import__('hashlib').sha256(path.read_bytes()).hexdigest()[:16] if path.exists() else None)

    def run(self):
        steps = []
        shared_image = (self.root / 'shared' / '_images' / self.image).read_bytes()
        shared_css = (self.root / 'shared' / '_static' / self.static_name).read_bytes()
        plan = [
            ('0-unchanged', None),
            ('1-create', lambda: (self.write(self.image_override, shared_image + b'\0override-1'),
                                  self.write(self.static_override, shared_css + b'\n/* vi override 1 */\n'))),
            ('2-modify', lambda: (self.write(self.image_override, shared_image + b'\0override-2'),
                                  self.write(self.static_override, shared_css + b'\n/* vi override 2 */\n'))),
            ('3-remove', lambda: [path.unlink() for path in (self.image_override, self.static_override)]),
            ('4-unchanged', None),
        ]
        for label, action in plan:
            before = snapshot(self.root)
            if action:
                action()
            seconds, operations = self.build(label)
            after = snapshot(self.root)
            steps.append(dict(step=label, seconds=seconds, changed=diff(before, after), operations=operations,
                              vi_image=self.served('vi', f'_images/{self.image}'),
                              fr_image=self.served('fr', f'_images/{self.image}'),
                              vi_static=self.served('vi', f'_static/{self.static_name}'),
                              en_static=self.served('en', f'_static/{self.static_name}')))
            print(json.dumps(steps[-1])[:600], flush=True)
        return dict(image=self.image, static=self.static_name, steps=steps)

    # ----- LiveHTML -----------------------------------------------------------

    def fetch(self, port, path):
        try:
            with urlopen(f'http://127.0.0.1:{port}{path}', timeout=10) as response:
                return sha256(response.read()).hexdigest()[:16]
        except OSError:
            return None

    def live(self):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            port = sock.getsockname()[1]
        log = (self.out / 'livehtml.log').open('w')
        process = subprocess.Popen([sys.executable, '-B', 'tools/launcher.py', 'liveall', '--build-root', 'build/tests',
                                    '--langs', 'en,vi,fr', '--jobs', 'auto', '--local', '--no-open', '--port',
                                    str(port)], cwd=self.project, env={**os.environ, 'BF_MANAGED_BUILD': '1'},
                                   stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
        self.process = process
        image, css = f'_images/{self.image}', f'_static/{self.static_name}'
        shared_image = sha256((self.root / 'shared' / image).read_bytes()).hexdigest()[:16]
        shared_css = sha256((self.root / 'shared' / css).read_bytes()).hexdigest()[:16]

        def served():
            # English pages link the shared copies directly (../shared/...).
            return {f'{lang}/{name}': self.fetch(port, f'/{"shared" if lang == "en" else lang}/{name}')
                    for lang in LANGS for name in (image, css)}

        def wait(expected, timeout=120):
            started = time.monotonic()
            while time.monotonic() - started < timeout:
                if process.poll() is not None:
                    raise RuntimeError(f'LiveHTML exited {process.returncode}')
                current = served()
                if all(current.get(key) == value for key, value in expected.items()):
                    return round((time.monotonic() - started) * 1000), current
                time.sleep(.05)
            raise TimeoutError(f'LiveHTML did not serve {expected}: {served()}')

        base = {f'{lang}/{name}': value for lang in LANGS for name, value in ((image, shared_image), (css, shared_css))}
        started_at = time.monotonic()
        wait(base, 1800)
        steps = [dict(step='live-start', seconds=round(time.monotonic() - started_at, 2))]
        source_image = (self.root / 'shared' / image).read_bytes()
        source_css = (self.root / 'shared' / css).read_bytes()
        for label, image_bytes, css_bytes in (('live-create', source_image + b'\0live-1', source_css + b'\n/* live 1 */\n'),
                                              ('live-modify', source_image + b'\0live-2', source_css + b'\n/* live 2 */\n'),
                                              ('live-remove', None, None)):
            time.sleep(2)
            before = snapshot(self.root)
            offset = (self.out / 'livehtml.log').stat().st_size
            if image_bytes is None:
                for path in (self.image_override, self.static_override):
                    path.unlink()
                expected = base
            else:
                self.write(self.image_override, image_bytes)
                self.write(self.static_override, css_bytes)
                expected = dict(base, **{f'vi/{image}': sha256(image_bytes).hexdigest()[:16],
                                         f'vi/{css}': sha256(css_bytes).hexdigest()[:16]})
            ms, current = wait(expected)
            time.sleep(2)
            text = (self.out / 'livehtml.log').read_text(errors='replace')[offset:]
            steps.append(dict(step=label, served_ms=ms, served=current, changed=diff(before, snapshot(self.root)),
                              batches=text.count('STAGE6 batch started'),
                              log=[line for line in text.splitlines() if line.strip()][:12]))
            print(json.dumps(steps[-1])[:600], flush=True)
        idle_offset = (self.out / 'livehtml.log').stat().st_size
        before = snapshot(self.root)
        time.sleep(10)
        steps.append(dict(step='live-idle-10s', changed=diff(before, snapshot(self.root)),
                          log_bytes=(self.out / 'livehtml.log').stat().st_size - idle_offset))
        self.stop_live()
        return steps

    def stop_live(self):
        process = getattr(self, 'process', None)
        if process is None or process.poll() is not None:
            return
        os.killpg(process.pid, signal.SIGINT)
        try:
            process.wait(120)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(30)

    def cleanup(self):
        try:
            self.stop_live()
        finally:
            self._remove_overrides()

    def _remove_overrides(self):
        for path in self.created:
            if path.exists():
                path.unlink()
        for folder in (self.image_override.parent, self.static_override.parent, self.static_override.parent.parent):
            try:
                folder.rmdir()
            except OSError:
                pass


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('project', type=Path)
    parser.add_argument('out', type=Path)
    parser.add_argument('--livehtml', action='store_true', help='also exercise the overrides under LiveHTML')
    opts = parser.parse_args()
    project = opts.project.resolve()
    if not (project / '.reduced-manual-owned').is_file():
        raise SystemExit('Refusing to run outside a Reduced Manual prepared by tools/reduced_manual/fixture.py')
    opts.out.mkdir(parents=True, exist_ok=False)
    run = Lifecycle(project, opts.out)
    try:
        result = run.run()
        if opts.livehtml:
            result['livehtml'] = run.live()
    finally:
        run.cleanup()
    (opts.out / 'summary.json').write_text(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
