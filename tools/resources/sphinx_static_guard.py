"""Stage 4C: isolated, native Sphinx static-copy suppression experiment.

No production paths are accepted. The baseline is built by native Sphinx using
exactly the same synthetic config as the guarded run. Only ordinary, explicitly
allowed assets are shared; all generated/unknown outputs stay language-local.
"""
from __future__ import annotations
from enum import StrEnum
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

from common.build_config import OUTPUT_INDEX_PAGE
from common.constants import DEFAULT_LANGUAGE, HTML_BUILDER_NAME, SHARED_ASSETS_DIRNAME, SphinxEvent
from resources.generated_assets import fixture_conf_text, fixture_sphinx_argv, language_codes, validate_language
from resources.images import BRANCH, current_branch, repository_of_tools
from resources.resource_names import (
    DOCUMENTATION_OPTIONS_JS, FIXTURE_LANGUAGES, FIXTURE_VERSION, JSON_INDENT, STATIC_DIR, extension_metadata,
)
from resources.sphinx_guard import digest, is_contained_relative

COMMON_FILES = frozenset({'doctools.js', 'file.png', 'minus.png', 'plus.png',
    'searchtools.js', 'sphinx_highlight.js', 'debug.css', 'skeleton.css',
    'check-solid.svg', 'clipboard.min.js', 'copy-button.svg', 'copybutton.css',
    'copybutton_funcs.js', 'probe.css'})
COMMON_DIRS = frozenset({'scripts', 'styles'})
STATIC_GUARD_MARKER = '.static-guard-fixture'
STATIC_EXPECTED_FILENAME = '.static-expected.json'
URL_ATTRIBUTES = ('src', 'href')
_STATIC_GUARD_SUCCESS = 'zero native static-copy calls'
_STATIC_URL_PREFIX = STATIC_DIR + '/'
_BUILDS_PER_LANGUAGE = 2                 # native baseline and guarded build


class StaticCopyCount(StrEnum):
    """Counters of :func:`prepare_static` (report keys)."""

    SHARED_COPIES = 'shared_copies'
    LINKS = 'links'
    LOCAL_COPIES = 'local_copies'


def inventory(root):
    return {p.relative_to(root).as_posix(): digest(p)
            for p in root.rglob('*') if p.is_file()}


def verify_static(out):
    out = Path(out)
    marker = out / STATIC_GUARD_MARKER
    if not marker.is_file() or marker.is_symlink():
        raise RuntimeError('Not an isolated static guard fixture')
    expected = json.loads((out / STATIC_EXPECTED_FILENAME).read_text())
    for name, checksum in expected.items():
        rel = Path(name)
        if not is_contained_relative(rel):
            raise RuntimeError(f'Invalid static mapping: {name}')
        target = out / STATIC_DIR / rel
        # No content reads of shared assets during guarded Sphinx copy phase.
        if not target.is_file():
            raise RuntimeError(f'Missing prepared static resource: {name}')
        if not is_common(name) and _is_linked_below(target, out):
            raise RuntimeError(f'Generated static resource must be local: {name}')
    return len(expected)


def _is_linked_below(target, out):
    """True when *target*, or a directory between it and *out*, is a symbolic link."""
    linked_parent = any(p.is_symlink() for p in target.parents if p != out and out in p.parents)
    return target.is_symlink() or linked_parent


def install_guard(app):
    builder = app.builder
    if builder.name != HTML_BUILDER_NAME:
        raise RuntimeError('Static guard only supports html')
    verify_static(builder.outdir)
    if not callable(getattr(builder, 'copy_static_files', None)):
        raise RuntimeError('Unsupported Sphinx static-copy API')
    def skip():
        count = verify_static(builder.outdir)
        print(f'STATIC GUARD: {count} prepared files; zero native static-copy calls', flush=True)
    builder.copy_static_files = skip


def setup(app):
    app.connect(SphinxEvent.BUILDER_INITED, install_guard)
    return extension_metadata()


def is_common(name):
    p = Path(name)
    return name in COMMON_FILES or (len(p.parts) > 1 and p.parts[0] in COMMON_DIRS)


def prepare_static(baseline, out, shared, code):
    """English seeds common files. Foreign languages only link identical files."""
    expected = inventory(baseline)
    dest = out / STATIC_DIR
    dest.mkdir(parents=True)
    counts = {key: 0 for key in StaticCopyCount}
    is_producer = code == DEFAULT_LANGUAGE
    for name, checksum in sorted(expected.items()):
        src = baseline / name
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        common = shared / name
        if is_common(name) and is_producer:
            common.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, common)
            counts[StaticCopyCount.SHARED_COPIES] += 1
        is_identical_common = is_common(name) and common.is_file() and digest(common) == checksum
        if is_identical_common:
            target.symlink_to(os.path.relpath(common, target.parent))
            counts[StaticCopyCount.LINKS] += 1
        else:
            shutil.copy2(src, target)
            counts[StaticCopyCount.LOCAL_COPIES] += 1
    (out / STATIC_GUARD_MARKER).touch()
    (out / STATIC_EXPECTED_FILENAME).write_text(json.dumps(expected))
    return counts


class ResourceURLs(HTMLParser):
    def __init__(self):
        super().__init__(); self.urls = []
    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in URL_ATTRIBUTES and value:
                path = unquote(urlsplit(value).path)
                if path.startswith(_STATIC_URL_PREFIX):
                    self.urls.append(path)


def run_fixture(repo, languages=FIXTURE_LANGUAGES):
    with tempfile.TemporaryDirectory(prefix='shared-static-guard-') as tmp:
        root = Path(tmp).resolve(); shared = root / SHARED_ASSETS_DIRNAME; shared.mkdir()
        report = {}
        shared_before = None
        for code in language_codes(languages):
            src = root / ('src-' + code); src.mkdir()
            (src / 'index.rst').write_text('Fixture\n=======\n\nStatic resource probe.\n')
            (src / 'assets').mkdir(); (src / 'assets/probe.css').write_text('body { color: black; }\n')
            settings = dict(project='Static guard fixture', version=FIXTURE_VERSION, language=code,
                html_theme='furo', extensions=['sphinx_copybutton'], html_copy_source=False,
                html_static_path=['assets'], html_css_files=['probe.css'])
            conf = src / 'conf.py'
            def build(out, guarded):
                config = dict(settings)
                if guarded:
                    config['extensions'] = config['extensions'] + ['resources.sphinx_static_guard']
                conf.write_text(fixture_conf_text(config, repo / 'tools'))
                proc = subprocess.run(fixture_sphinx_argv(src, out, root / (out.name + '-doctrees')),
                                      capture_output=True, text=True)
                log = proc.stdout + proc.stderr
                is_guard_missing = guarded and _STATIC_GUARD_SUCCESS not in log
                if proc.returncode or is_guard_missing:
                    raise RuntimeError(log)
            baseline = root / ('native-' + code); build(baseline, False)
            out = root / ('guarded-' + code); out.mkdir()
            counts = prepare_static(baseline / STATIC_DIR, out, shared, code)
            def snapshot():
                return {p.relative_to(shared).as_posix():(digest(p),p.stat().st_mtime_ns,p.stat().st_ino) for p in shared.rglob('*') if p.is_file()}
            if shared_before is None:
                shared_before = snapshot()
            elif snapshot() != shared_before:
                raise RuntimeError('Foreign preparation modified common files')
            build(out, True)
            if snapshot() != shared_before:
                raise RuntimeError('Sphinx modified shared static files')
            if inventory(baseline / STATIC_DIR) != inventory(out / STATIC_DIR):
                raise RuntimeError(f'Native and guarded static output differ for {code}')
            validate_language(out / STATIC_DIR / DOCUMENTATION_OPTIONS_JS, code)
            parser = ResourceURLs(); parser.feed((out / OUTPUT_INDEX_PAGE).read_text())
            native = ResourceURLs(); native.feed((baseline / OUTPUT_INDEX_PAGE).read_text())
            has_same_urls = sorted(parser.urls) == sorted(native.urls)
            all_urls_resolve = all((out / p).is_file() for p in parser.urls)
            if not (has_same_urls and parser.urls and all_urls_resolve):
                raise RuntimeError(f'Static URL mismatch for {code}')
            report[code] = {**counts,'static_copy_calls':0,'static_inventory_equal':True,'urls_verified':len(parser.urls)}
        return {'producer':DEFAULT_LANGUAGE,'results':report,'shared_unchanged':True,'manual_rst_read':0,
                'manual_html_written':0,'synthetic_builds':_BUILDS_PER_LANGUAGE*len(report)}


def main():
    repo = repository_of_tools()
    branch = current_branch(repo)
    if branch != BRANCH:
        raise SystemExit(f'Expected {BRANCH}, found {branch}')
    print(json.dumps(run_fixture(repo), indent=JSON_INDENT))

if __name__ == '__main__':
    main()
