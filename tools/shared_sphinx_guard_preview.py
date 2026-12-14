"""Stage 4B: test safe Sphinx image interception and static isolation.

Only synthetic fixtures are built. Never install this guard into production yet.
"""
from __future__ import annotations
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from shared_generated_preview import validate_language, language_codes
from shared_resources_preview import BRANCH


def verify_images(builder):
    """Replace copy_image_files only after validating every output mapping."""
    root = Path(builder.outdir) / '_images'
    for source, destination in builder.images.items():
        rel = Path(destination)
        if rel.is_absolute() or '..' in rel.parts or not (root / rel).is_file():
            raise RuntimeError(f'Unprepared image: {source} -> {destination}')
    return len(builder.images)


def install_guard(app):
    builder = app.builder
    if builder.name != 'html':
        raise RuntimeError('Preview guard supports html only')
    out = Path(builder.outdir)
    if not (out / '.guard-fixture').is_file():
        raise RuntimeError('Not an isolated guard fixture')
    if (out / '_static').is_symlink() or any(p.is_symlink() for p in (out / '_static').rglob('*')):
        raise RuntimeError('Static output must remain real during native generation')
    if not (out / '_images').is_dir():
        raise RuntimeError('English resource preparation missing')
    def copy_images():
        count = verify_images(builder)
        print(f'GUARD: {count} image mappings verified; zero image copies', flush=True)
    builder.copy_image_files = copy_images


def setup(app):
    app.connect('builder-inited', install_guard)
    return {'version': '0.1', 'parallel_read_safe': True, 'parallel_write_safe': True}


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def run_fixture(repo, languages=('en','vi')):
    # Native Sphinx writes only into real temporary static directories. Never
    # point it at the unified preview's _static links or at production output.
    codes = language_codes(languages)
    with tempfile.TemporaryDirectory(prefix='shared-guard-') as tmp:
        root = Path(tmp).resolve()
        shared = root / 'shared'; shared.mkdir()
        image = shared / 'probe.svg'
        image.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"/>')
        before = digest(image), image.stat().st_mtime_ns
        report = {}
        for code in codes:
            src = root / ('source-' + code); src.mkdir()
            out = root / code; out.mkdir()
            (out / '.guard-fixture').touch()
            (out / '_images').symlink_to(shared, target_is_directory=True)
            (src / 'probe.svg').write_bytes(image.read_bytes())
            (src / 'index.rst').write_text('Fixture\n=======\n\n.. image:: probe.svg\n')
            settings = dict(project='Guard fixture', version='5.4', language=code,
                            html_theme='furo', extensions=['shared_sphinx_guard_preview'],
                            html_copy_source=False)
            (src / 'conf.py').write_text('import sys\nsys.path.insert(0, '+repr(str(repo/'tools'))+')\n' + '\n'.join(f'{k} = {v!r}' for k,v in settings.items()))
            proc = subprocess.run([sys.executable,'-m','sphinx','-b','html','-j','1','-d',str(root/('doctrees-'+code)),str(src),str(out)],capture_output=True,text=True)
            log = proc.stdout + proc.stderr
            if proc.returncode or 'GUARD: 1 image mappings verified; zero image copies' not in log:
                raise RuntimeError(log)
            validate_language(out/'_static/documentation_options.js',code)
            if (digest(image),image.stat().st_mtime_ns) != before:
                raise RuntimeError('Shared image modified')
            if not (out/'index.html').is_file() or '_images/probe.svg' not in (out/'index.html').read_text():
                raise RuntimeError('Missing HTML image reference')
            report[code] = {'image_copies':0,'language_options':'correct','fixture_html':1}
        return {'languages':codes,'shared_image_unchanged':True,'manual_rst_read':0,'manual_html_written':0,'results':report}


def main():
    repo = Path(__file__).resolve().parents[1]
    branch = subprocess.check_output(['git','-C',str(repo),'branch','--show-current'],text=True).strip()
    if branch != BRANCH:
        raise SystemExit(f'Expected {BRANCH}, found {branch}')
    print(json.dumps(run_fixture(repo),indent=2))

if __name__ == '__main__':
    main()
