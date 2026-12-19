"""Native ``searchindex.js`` keeps every page's index entries on incremental builds.

Owner decision 2026-12-19 01:01 UTC: correct Sphinx 9.1's incremental
index-entry loss (``native_index_entries``), keeping the native format.
Each case compares the incremental build with a fresh build of the same
sources.
"""

from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXTENSIONS = ROOT / 'build_files' / 'extensions'

PAGES = {
    'index': 'Home\n====\n\n.. toctree::\n\n   a\n   b\n   c\n',
    'a': 'Alpha\n=====\n\n.. index:: Widget; Alpha widget\n\n.. glossary::\n\n   Sprocket\n      A part.\n',
    'b': 'Beta\n====\n\nPlain text.\n',
    'c': 'Gamma\n=====\n\n.. index:: single: Gamma ray\n\nMore text.\n',
}

_BUILD = '''
import json, sys
from pathlib import Path
from sphinx.cmd.build import build_main
from sphinx.search import js_index
source, out, extension = sys.argv[1:4]
sys.path.insert(0, {extensions!r})
args = ['-q', '-b', 'html', '-D', 'html_theme=basic', source, out]
if extension == '1':
    args[0:0] = ['-D', 'extensions=native_index_entries']
status = build_main(args)
frozen = js_index.load(open(Path(out) / 'searchindex.js', encoding='utf-8'))
entries = {{key: sorted((frozen['docnames'][doc], target, main) for doc, target, main in refs)
           for key, refs in frozen['indexentries'].items()}}
print(json.dumps({{'status': status, 'entries': entries}}, sort_keys=True))
'''.format(extensions=str(EXTENSIONS))


def _project(root: Path, pages: dict[str, str]) -> Path:
    source = root / 'source'
    source.mkdir(parents=True, exist_ok=True)
    (source / 'conf.py').write_text("project = 'T'\n", encoding='utf-8')
    for name, text in pages.items():
        (source / f'{name}.rst').write_text(text, encoding='utf-8')
    return source


def _build(source: Path, out: Path, *, extension: bool = True) -> dict:
    import json
    result = subprocess.run([sys.executable, '-B', '-c', _BUILD, str(source), str(out), '1' if extension else '0'],
                            capture_output=True, text=True, check=True)
    built = json.loads(result.stdout.strip().splitlines()[-1])
    assert built['status'] == 0, result.stderr
    return built['entries']


def _fresh(tmp_path: Path, pages: dict[str, str], name: str) -> dict:
    return _build(_project(tmp_path / name, pages), tmp_path / name / 'out')


@pytest.mark.parametrize('extension', [True, False], ids=['corrected', 'native-defect'])
def test_an_edit_of_another_page_keeps_the_index_entries(tmp_path, extension):
    source = _project(tmp_path / 'p', PAGES)
    out = tmp_path / 'p' / 'out'
    fresh = _build(source, out, extension=extension)
    assert {'widget', 'sprocket', 'gamma ray'} <= fresh.keys()
    (source / 'b.rst').write_text(PAGES['b'] + '\nChanged.\n', encoding='utf-8')
    incremental = _build(source, out, extension=extension)
    if extension:
        assert incremental == fresh
    else:
        # Negative control: native Sphinx 9.1 loses the unchanged pages' entries.
        assert incremental != fresh and 'widget' not in incremental


def test_an_edit_of_the_page_itself_replaces_its_entries(tmp_path):
    source = _project(tmp_path / 'p', PAGES)
    out = tmp_path / 'p' / 'out'
    _build(source, out)
    changed = dict(PAGES, a=PAGES['a'].replace('Alpha widget', 'Omega widget'))
    (source / 'a.rst').write_text(changed['a'], encoding='utf-8')
    assert _build(source, out) == _fresh(tmp_path, changed, 'fresh')


def test_a_removed_page_loses_its_entries_without_failing(tmp_path):
    source = _project(tmp_path / 'p', PAGES)
    out = tmp_path / 'p' / 'out'
    _build(source, out)
    remaining = dict(PAGES, index=PAGES['index'].replace('   c\n', ''))
    del remaining['c']
    (source / 'index.rst').write_text(remaining['index'], encoding='utf-8')
    (source / 'c.rst').unlink()
    incremental = _build(source, out)
    assert 'gamma ray' not in incremental
    assert incremental == _fresh(tmp_path, remaining, 'fresh')


def test_a_second_builder_inited_does_not_wrap_twice():
    """Prewarmed renderers emit builder-inited for each render."""
    from types import SimpleNamespace

    sys.path.insert(0, str(EXTENSIONS))
    try:
        import native_index_entries
    finally:
        sys.path.remove(str(EXTENSIONS))
    builder = SimpleNamespace(load_indexer=lambda docnames: None)
    app = SimpleNamespace(builder=builder)
    native_index_entries._install(app)
    wrapped = builder.load_indexer
    native_index_entries._install(app)
    assert builder.load_indexer is wrapped and wrapped.keeps_index_entries
