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

from common.build_commands import SphinxOption, option_value
from common.build_config import OUTPUT_INDEX_PAGE, SphinxSetting
from common.constants import DEFAULT_LANGUAGE, FILE_ENCODING, HTML_BUILDER_NAME, SHARED_ASSETS_DIRNAME
from resources.images import BRANCH, current_branch, repository_of_tools
from resources.resource_names import (
    DEFAULT_FIXTURE_LANGUAGES, DOCUMENTATION_OPTIONS_JS, FIXTURE_VERSION, JSON_INDENT, OPENSEARCH_XML,
    PYGMENTS_CSS, STATIC_DIR, TRANSLATIONS_JS, split_languages,
)

ROOT_NAME = 'build-resource-preview-generated'
MARKER = '.generated-preview-v1'
LANG = re.compile(r'[A-Za-z0-9][A-Za-z0-9_-]*\Z')
GENERATED = frozenset({'base-stemmer.js', 'english-stemmer.js', 'basic.css',
    'copybutton.js', DOCUMENTATION_OPTIONS_JS, 'language_data.js',
    OPENSEARCH_XML, PYGMENTS_CSS, TRANSLATIONS_JS})
REQUIRED = frozenset({'basic.css', 'copybutton.js', DOCUMENTATION_OPTIONS_JS,
    'language_data.js', OPENSEARCH_XML, PYGMENTS_CSS})
# The fixture language whose native Sphinx build also emits translations.js.
TRANSLATED_FIXTURE_LANGUAGE = 'vi'
FIXTURE_ROOT_DOC = 'index'
FIXTURE_JOBS = '1'
_SPHINX_MODULE = ('-m', 'sphinx')
_OPENSEARCH_URL = 'https://docs.blender.org/manual/{code}/latest/'
_SYS_PATH_PRELUDE = 'import sys\nsys.path.insert(0, {tools!r})\n'
_LANGUAGE_OPTION = re.compile(r"\bLANGUAGE\s*:\s*(['\"])(.*?)\1")
_LANGUAGE_VALUE_GROUP = 2


def fixture_sphinx_argv(src, out, doctrees, *, defines=()):
    """``python -m sphinx`` for one synthetic fixture: HTML, one job, *defines* as ``-D``."""
    define_args = [arg for define in defines for arg in (SphinxOption.DEFINE, define)]
    return [sys.executable, *_SPHINX_MODULE, SphinxOption.BUILDER, HTML_BUILDER_NAME,
            SphinxOption.JOBS, FIXTURE_JOBS, *define_args,
            SphinxOption.DOCTREES, str(doctrees), str(src), str(out)]


def fixture_conf_text(settings, tools=None):
    """A fixture ``conf.py`` assigning *settings*; *tools* is put on ``sys.path`` first."""
    assignments = '\n'.join(f'{k} = {v!r}' for k, v in settings.items())
    if tools is None:
        return assignments + '\n'
    return _SYS_PATH_PRELUDE.format(tools=str(tools)) + assignments


def required_generated(code):
    """Generated assets a fixture build of *code* must emit."""
    return REQUIRED | ({TRANSLATIONS_JS} if code == TRANSLATED_FIXTURE_LANGUAGE else set())


def language_codes(languages):
    codes = list(dict.fromkeys([DEFAULT_LANGUAGE, *languages]))
    if any(not LANG.fullmatch(c) or c.casefold() == SHARED_ASSETS_DIRNAME for c in codes):
        raise ValueError('Invalid language code')
    if len({c.casefold() for c in codes}) != len(codes):
        raise ValueError('Case-colliding language codes')
    return codes


def cleanup(scratch):
    """Remove only this run's temporary fixture, doctrees, and generated HTML."""
    scratch.cleanup()


def run_sphinx(src, out, doctrees, code):
    command = fixture_sphinx_argv(src, out, doctrees, defines=[option_value(SphinxSetting.LANGUAGE, code)])
    proc = subprocess.run(command, cwd=src, text=True, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT)
    if proc.returncode:
        raise RuntimeError(f'Sphinx fixture failed for {code}:\n{proc.stdout}')
    if not (out / OUTPUT_INDEX_PAGE).is_file():
        raise RuntimeError(f'Sphinx fixture produced no HTML for {code}')
    return proc.stdout


def validate_language(path, code):
    text = path.read_text(encoding=FILE_ENCODING)
    found = _LANGUAGE_OPTION.search(text)
    declared = found.group(_LANGUAGE_VALUE_GROUP) if found else None
    if declared != code:
        raise ValueError(f'{path}: expected LANGUAGE {code!r}, found {declared!r}')


def guard(repo, root):
    if root != repo / ROOT_NAME or root.is_symlink():
        raise ValueError('Only the dedicated generated preview directory is allowed')
    if root.exists():
        if not is_marked_dir(root, MARKER):
            raise ValueError(f'Refusing unmarked output: {root}')
        if any(p.is_symlink() for p in root.rglob('*')):
            raise ValueError(f'Refusing unexpected links in generated preview: {root}')


def is_marked_dir(root, marker):
    """A real directory holding its regular (not linked) ownership marker."""
    marker_path = root / marker
    return root.is_dir() and marker_path.is_file() and not marker_path.is_symlink()


def generate_language(work, publish, code, version, runner=run_sphinx):
    """Render one language in an isolated fixture and validate its assets."""
    src = work / code / 'source'; src.mkdir(parents=True)
    out = src.parent / 'html'
    # Isolated fixture: never import the production conf.py or custom
    # extensions, and never use the old build/shared as source.
    settings = dict(project=f'Blender {version} Manual', version=version,
                    release=version, root_doc=FIXTURE_ROOT_DOC, html_theme='furo',
                    extensions=['sphinx_copybutton'], html_copy_source=False,
                    html_show_sourcelink=False, html_show_sphinx=False,
                    html_use_opensearch=_OPENSEARCH_URL.format(code=code),
                    html_baseurl=_OPENSEARCH_URL.format(code=code))
    (src / 'conf.py').write_text(fixture_conf_text(settings), encoding=FILE_ENCODING)
    (src / 'index.rst').write_text('Resource fixture\n================\n\nStatic generation probe.\n', encoding=FILE_ENCODING)
    log = runner(src, out, src.parent / 'doctrees', code)
    (publish / f'{code}.log').write_text(log or '', encoding=FILE_ENCODING)
    static = out / STATIC_DIR
    names = {p.name for p in static.iterdir() if p.is_file() and not p.is_symlink()}
    missing = required_generated(code) - names
    if missing:
        raise ValueError(f'{code}: missing native generated assets: {sorted(missing)}')
    validate_language(static / DOCUMENTATION_OPTIONS_JS, code)
    dst = publish / code / STATIC_DIR; dst.mkdir(parents=True)
    hashes = {}
    for name in sorted(GENERATED & names):
        shutil.copy2(static / name, dst / name)
        hashes[name] = hashlib.sha256((dst / name).read_bytes()).hexdigest()
    return {'files': hashes, 'not_emitted': sorted(GENERATED - names)}


def prepare(repo, root, languages, version=FIXTURE_VERSION, runner=run_sphinx):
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
        (staged / 'report.json').write_text(json.dumps(report, indent=JSON_INDENT)+'\n', encoding=FILE_ENCODING)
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
    parser.add_argument('--languages', default=DEFAULT_FIXTURE_LANGUAGES)
    parser.add_argument('--version', default=FIXTURE_VERSION, help='fixture version, not production configuration')
    args = parser.parse_args()
    repo = repository_of_tools()
    branch = current_branch(repo)
    if branch != BRANCH:
        parser.error(f'Expected {BRANCH}, found {branch}')
    try:
        report = prepare(repo, repo / ROOT_NAME, split_languages(args.languages), args.version)
        print(json.dumps(report, indent=JSON_INDENT))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(1, f'Generated preview failed: {exc}\n')


if __name__ == '__main__':
    main()
