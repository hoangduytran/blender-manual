#!/usr/bin/env python3
"""Stage 2B: prove native Sphinx generated-asset ownership in a tiny fixture.

Never run Sphinx on the real Manual. This deliberately builds one synthetic
RST page per language, using the active interpreter's Sphinx/Furo/Copybutton.
The fixture is not a substitute for the production conf.py or its extensions.
Only generated assets are published into the dedicated preview directory.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from time import perf_counter

BRANCH = 'feature/new_make_for_foreign_languages'
ROOT_NAME = 'build-resource-preview-generated'
MARKER = '.generated-preview-v1'
LANG = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]*\Z')
GENERATED = frozenset({'base-stemmer.js', 'english-stemmer.js', 'basic.css',
    'copybutton.js', 'documentation_options.js', 'language_data.js',
    'opensearch.xml', 'pygments.css', 'translations.js'})
REQUIRED = frozenset({'basic.css', 'copybutton.js', 'documentation_options.js',
    'language_data.js', 'opensearch.xml', 'pygments.css'})


def language_codes(languages):
    codes = list(dict.fromkeys(['en', *languages]))
    if any(not LANG.fullmatch(c) or c.casefold() == 'shared' for c in codes):
        raise ValueError('Invalid language code')
    if len({c.casefold() for c in codes}) != len(codes):
        raise ValueError('Case-colliding language codes')
    return codes


def cleanup(scratch):
    """Remove only this run's temporary fixture, doctrees, and generated HTML."""
    scratch.cleanup()


def run_sphinx(src, out, doctrees, code):
    command = [sys.executable, '-m', 'sphinx', '-b', 'html', '-j', '1',
               '-D', f'language={code}', '-d', str(doctrees), str(src), str(out)]
    proc = subprocess.run(command, cwd=src, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT)
    if proc.returncode:
        raise RuntimeError(f'Sphinx fixture failed for {code}:\n{proc.stdout}')
    if not (out / 'index.html').is_file():
        raise RuntimeError(f'Sphinx fixture produced no HTML for {code}')
    return proc.stdout


def validate_language(path, code):
    text = path.read_text(encoding='utf-8')
    found = re.search(r"\bLANGUAGE\s*:\s*(['\"])(.*?)\1", text)
    if not found or found.group(2) != code:
        raise ValueError(f'{path}: expected LANGUAGE {code!r}, found {found.group(2) if found else None!r}')


def guard(repo, root):
    if root != repo / ROOT_NAME or root.is_symlink():
        raise ValueError('Only the dedicated generated preview directory is allowed')
    if root.exists():
        if not root.is_dir() or not (root / MARKER).is_file() or (root / MARKER).is_symlink():
            raise ValueError(f'Refusing unmarked output: {root}')
        if any(p.is_symlink() for p in root.rglob('*')):
            raise ValueError(f'Refusing unexpected links in generated preview: {root}')


def generate_language(work, publish, code, version, runner=run_sphinx):
    """Render one language in an isolated fixture and validate its assets."""
    src = work / code / 'source'; src.mkdir(parents=True)
    out = src.parent / 'html'
    # Isolated fixture: never import the production conf.py or custom
    # extensions, and never use the old build/shared as source.
    settings = dict(project=f'Blender {version} Manual', version=version,
                    release=version, root_doc='index', html_theme='furo',
                    extensions=['sphinx_copybutton'], html_copy_source=False,
                    html_show_sourcelink=False, html_show_sphinx=False,
                    html_use_opensearch=f'https://docs.blender.org/manual/{code}/latest/',
                    html_baseurl=f'https://docs.blender.org/manual/{code}/latest/')
    (src / 'conf.py').write_text('\n'.join(f'{k} = {v!r}' for k,v in settings.items())+'\n', encoding='utf-8')
    (src / 'index.rst').write_text('Resource fixture\n================\n\nStatic generation probe.\n', encoding='utf-8')
    log = runner(src, out, src.parent / 'doctrees', code)
    (publish / f'{code}.log').write_text(log or '', encoding='utf-8')
    static = out / '_static'
    names = {p.name for p in static.iterdir() if p.is_file() and not p.is_symlink()}
    required = REQUIRED | ({'translations.js'} if code == 'vi' else set())
    if required - names:
        raise ValueError(f'{code}: missing native generated assets: {sorted(required - names)}')
    validate_language(static / 'documentation_options.js', code)
    dst = publish / code / '_static'; dst.mkdir(parents=True)
    hashes = {}
    for name in sorted(GENERATED & names):
        shutil.copy2(static / name, dst / name)
        hashes[name] = hashlib.sha256((dst / name).read_bytes()).hexdigest()
    return {'files': hashes, 'not_emitted': sorted(GENERATED - names)}


def prepare(repo, root, languages, version='5.4', runner=run_sphinx):
    started = perf_counter()
    repo = Path(repo).resolve()
    root = Path(root)
    if root.is_symlink():
        raise ValueError('Refusing linked output root')
    root = root.parent.resolve() / root.name
    guard(repo, root)
    codes = language_codes(languages)
    scratch = tempfile.TemporaryDirectory(prefix='.generated-static-stage-', dir=repo)
    try:
        work = Path(scratch.name).resolve()
        staged = work / 'publish'; staged.mkdir()
        (staged / MARKER).touch()
        report = {'languages': codes, 'fixture_version': version, 'manual_rst_read': 0,
                  'manual_html_written': 0, 'fixture_rst_documents': 0,
                  'fixture_html_documents': 0, 'assets': {}}
        for code in codes:
            report['assets'][code] = generate_language(work, staged, code, version, runner)
            report['fixture_rst_documents'] += 1
            report['fixture_html_documents'] += 1
        report['seconds'] = round(perf_counter() - started, 3)
        (staged / 'report.json').write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
        # Publish only after every language passed. The previous preview is
        # recoverable if the final rename fails. Never replace production build/.
        guard(repo, root)
        previous = work / 'previous'
        if root.exists():
            root.rename(previous)
        try:
            staged.rename(root)
        except BaseException:
            if previous.exists():
                try:
                    previous.rename(root)
                except OSError:
                    # Preserve rollback data outside the temporary directory.
                    rescue = repo / (ROOT_NAME + '-recovery-' + work.name)
                    previous.rename(rescue)
            raise
        return report
    finally:
        cleanup(scratch)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--languages', default='en,vi')
    parser.add_argument('--version', default='5.4', help='fixture version, not production configuration')
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[1]
    branch = subprocess.check_output(['git','-C',str(repo),'branch','--show-current'],text=True).strip()
    if branch != BRANCH:
        parser.error(f'Expected {BRANCH}, found {branch}')
    try:
        report = prepare(repo, repo / ROOT_NAME, args.languages.replace(',', ' ').split(), args.version)
        print(json.dumps(report, indent=2))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f'Generated preview failed: {exc}\n')


if __name__ == '__main__':
    main()
