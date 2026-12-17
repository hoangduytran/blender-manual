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

Usage: override_lifecycle.py PROJECT OUT_DIR
``cleanup()`` removes only the two override files this script created and
restores nothing else (it never touches catalogues).
"""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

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

    def cleanup(self):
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
    opts = parser.parse_args()
    project = opts.project.resolve()
    if not (project / '.reduced-manual-owned').is_file():
        raise SystemExit('Refusing to run outside a Reduced Manual prepared by tools/reduced_manual/fixture.py')
    opts.out.mkdir(parents=True, exist_ok=False)
    run = Lifecycle(project, opts.out)
    try:
        result = run.run()
    finally:
        run.cleanup()
    (opts.out / 'summary.json').write_text(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
