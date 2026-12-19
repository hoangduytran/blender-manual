"""Native ``searchindex.js`` after an incremental build equals a clean build's, byte for byte.

Owner decision 2026-12-19 01:01 UTC: correct Sphinx 9.1's incremental
index-entry loss (``native_index_entries``), keeping the native format; the
clean conventional build is the reference, and deleted entries are removed.
Each case compares the incremental ``searchindex.js`` with a clean build of
the same sources, unsorted (review of f257bbf32), in English and in
translations whose catalogues translate index entries and glossary terms.
"""

import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXTENSIONS = ROOT / 'build_files' / 'extensions'

# `shared` is an index term of a, b and c, so an edit of b must keep the
# clean build's reference order a, b, c; a has a main entry, a `see` and a
# glossary term; c a `pair`.
PAGES = {
    'index': 'Home\n====\n\n.. toctree::\n\n   a\n   b\n   c\n   d\n',
    'a': ('Alpha\n=====\n\n.. index:: Widget; Alpha widget\n.. index:: !Shared\n\n'
          '.. glossary::\n\n   Sprocket\n      A part.\n'),
    'b': 'Beta\n====\n\n.. index:: shared\n.. index:: see: Gizmo; Widget\n\nPlain text.\n',
    'c': 'Gamma\n=====\n\n.. index:: Shared\n.. index:: pair: Ray; Gamma\n\nMore text.\n',
    'd': 'Delta\n=====\n\n.. index:: Zeta\n\nLast text.\n',
}

# Translations of a's index entry and glossary term, and of b's paragraph.
CATALOGUE = {
    'a': {'Alpha widget': '{lang} alpha widget', 'Sprocket': '{lang} sprocket', 'A part.': '{lang} part.'},
    'b': {'Plain text.': '{lang} plain text.'},
}

_BUILD = '''
import sys
from sphinx.cmd.build import build_main
source, out, jobs, extension = sys.argv[1:5]
sys.path.insert(0, {extensions!r})
args = ['-q', '-b', 'html', '-j', jobs, '-D', 'html_theme=basic', source, out]
if extension == '1':
    args[0:0] = ['-D', 'extensions=native_index_entries']
sys.exit(build_main(args))
'''.format(extensions=str(EXTENSIONS))


def _write_catalogues(source: Path, language: str, catalogue: dict) -> None:
    """PO catalogues, which Sphinx compiles and tracks as each page's dependency."""
    from babel.messages.catalog import Catalog
    from babel.messages.pofile import write_po

    folder = source / 'locale' / language / 'LC_MESSAGES'
    folder.mkdir(parents=True, exist_ok=True)
    for domain, messages in catalogue.items():
        catalog = Catalog(locale=language)
        for msgid, msgstr in messages.items():
            catalog.add(msgid, msgstr.format(lang=language))
        path = folder / f'{domain}.po'
        before = path.stat().st_mtime_ns if path.exists() else None
        with path.open('wb') as stream:
            write_po(stream, catalog)
        if before is not None:  # newer than its compiled .mo, whatever the clock
            os.utime(path, ns=(before + 2_000_000_000, before + 2_000_000_000))


def _project(root: Path, pages: dict[str, str], language: str = 'en', catalogue=None) -> Path:
    source = root / 'source'
    source.mkdir(parents=True, exist_ok=True)
    conf = "project = 'T'\n"
    if language != 'en':
        conf += (f"language = {language!r}\nlocale_dirs = ['locale']\ngettext_compact = False\n"
                 "gettext_additional_targets = ['index']\n")
        _write_catalogues(source, language, catalogue if catalogue is not None else CATALOGUE)
    (source / 'conf.py').write_text(conf, encoding='utf-8')
    for name, text in pages.items():
        (source / f'{name}.rst').write_text(text, encoding='utf-8')
    return source


def _build(source: Path, out: Path, *, jobs: str = '1', extension: bool = True) -> bytes:
    result = subprocess.run([sys.executable, '-B', '-c', _BUILD, str(source), str(out), jobs,
                             '1' if extension else '0'], capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return (out / 'searchindex.js').read_bytes()


def _clean(tmp_path: Path, pages, language='en', catalogue=None, jobs='1') -> bytes:
    root = tmp_path / f'clean-{language}'
    return _build(_project(root, pages, language, catalogue), root / 'out', jobs=jobs)


def _entries(index: bytes) -> dict:
    from sphinx.search import js_index
    import io
    return js_index.load(io.StringIO(index.decode('utf-8')))['indexentries']


LANGUAGES = ['en', 'vi', 'fr']


@pytest.mark.parametrize('jobs', ['1', '4'])
@pytest.mark.parametrize('language', LANGUAGES)
def test_an_edit_of_a_page_sharing_a_term_equals_the_clean_build(tmp_path, language, jobs):
    source = _project(tmp_path / 'p', PAGES, language)
    out = tmp_path / 'p' / 'out'
    first = _build(source, out, jobs=jobs)
    assert {'widget', 'shared', 'sprocket'} & set(_entries(first)) or language != 'en'
    changed = dict(PAGES, b=PAGES['b'] + '\nChanged.\n')
    (source / 'b.rst').write_text(changed['b'], encoding='utf-8')
    assert _build(source, out, jobs=jobs) == _clean(tmp_path, changed, language, jobs=jobs)


def test_native_sphinx_alone_loses_the_entries(tmp_path):
    """Negative control: Sphinx 9.1 without the extension."""
    source = _project(tmp_path / 'p', PAGES)
    out = tmp_path / 'p' / 'out'
    first = _build(source, out, extension=False)
    (source / 'b.rst').write_text(PAGES['b'] + '\nChanged.\n', encoding='utf-8')
    after = _build(source, out, extension=False)
    assert 'sprocket' in _entries(first) and 'sprocket' not in _entries(after)


@pytest.mark.parametrize('language', LANGUAGES)
def test_an_edit_of_the_entries_themselves_equals_the_clean_build(tmp_path, language):
    source = _project(tmp_path / 'p', PAGES, language)
    out = tmp_path / 'p' / 'out'
    _build(source, out)
    changed = dict(PAGES, a=PAGES['a'].replace('Alpha widget', 'Omega widget').replace('Sprocket', 'Cog'))
    (source / 'a.rst').write_text(changed['a'], encoding='utf-8')
    assert _build(source, out) == _clean(tmp_path, changed, language)


@pytest.mark.parametrize('language', ['vi', 'fr'])
def test_a_changed_translation_of_an_entry_and_a_glossary_term_equals_the_clean_build(tmp_path, language):
    source = _project(tmp_path / 'p', PAGES, language)
    out = tmp_path / 'p' / 'out'
    first = _build(source, out)
    assert f'{language} alpha widget' in _entries(first) and f'{language} sprocket' in _entries(first)
    changed = {'a': {'Alpha widget': '{lang} beta widget', 'Sprocket': '{lang} cog', 'A part.': '{lang} part.'},
               'b': CATALOGUE['b']}
    _write_catalogues(source, language, changed)
    after = _build(source, out)
    assert after == _clean(tmp_path, PAGES, language, changed)
    assert f'{language} cog' in _entries(after) and f'{language} sprocket' not in _entries(after)


@pytest.mark.parametrize('language', LANGUAGES)
def test_a_removed_page_equals_the_clean_build(tmp_path, language):
    """Its entries and its words are removed: no empty term lists remain."""
    source = _project(tmp_path / 'p', PAGES, language)
    out = tmp_path / 'p' / 'out'
    _build(source, out)
    remaining = dict(PAGES, index=PAGES['index'].replace('   c\n', ''))
    del remaining['c']
    (source / 'index.rst').write_text(remaining['index'], encoding='utf-8')
    (source / 'c.rst').unlink()
    after = _build(source, out)
    assert after == _clean(tmp_path, remaining, language)
    assert b'"gamma":[]' not in after


def test_an_added_page_equals_the_clean_build(tmp_path):
    source = _project(tmp_path / 'p', PAGES)
    out = tmp_path / 'p' / 'out'
    _build(source, out)
    added = dict(PAGES, index=PAGES['index'] + '   e\n', e='Epsilon\n=======\n\n.. index:: Shared\n\nNew.\n')
    for name in ('index', 'e'):
        (source / f'{name}.rst').write_text(added[name], encoding='utf-8')
    assert _build(source, out) == _clean(tmp_path, added)


def _extension():
    sys.path.insert(0, str(EXTENSIONS))
    try:
        import native_index_entries
    finally:
        sys.path.remove(str(EXTENSIONS))
    return native_index_entries


def test_a_warm_process_takes_kept_pages_from_the_loaded_index():
    """A warm renderer's memory may hold an older version of a kept page's entries (review of f257bbf32)."""
    from types import SimpleNamespace

    extension = _extension()
    indexer = SimpleNamespace(_index_entries={
        'a': [('stale', 'id-0', '')],       # rewritten by another process since
        'b': [('old', 'id-1', '')],         # no entries any more
        'c': [('written', 'id-2', '')],     # written again: left to feed
    })
    frozen = {'docnames': ('a', 'b', 'c'),
              'indexentries': {'fresh': [(0, 'id-3', True)], 'written': [(2, 'id-2', False)]}}
    assert extension.restore(indexer, frozen, {'a', 'b'}) == 1
    assert indexer._index_entries == {'a': [('fresh', 'id-3', 'main')], 'c': [('written', 'id-2', '')]}


def test_before_dump_orders_pages_and_drops_empty_terms():
    from types import SimpleNamespace

    extension = _extension()
    indexer = SimpleNamespace(_index_entries={'b': [], 'a': []}, _mapping={'kept': {'a'}, 'gone': set()},
                              _title_mapping={'gone': set()})
    extension.before_dump(indexer)
    assert list(indexer._index_entries) == ['a', 'b']
    assert indexer._mapping == {'kept': {'a'}} and indexer._title_mapping == {}


def test_a_missing_private_name_stops_the_build():
    from types import SimpleNamespace

    extension = _extension()
    with pytest.raises(RuntimeError, match='checked against Sphinx'):
        extension._require(SimpleNamespace(load_indexer=None), extension._BUILDER_NAMES)


@pytest.mark.parametrize('version', [(9, 0, 4), (9, 2, 0), (10, 0, 0)])
def test_a_sphinx_outside_the_verified_range_stops_the_build(version):
    extension = _extension()
    extension.check_version((9, 1, 0, 'final', 0))
    with pytest.raises(RuntimeError, match='verified for Sphinx 9.1.x'):
        extension.check_version(version)
