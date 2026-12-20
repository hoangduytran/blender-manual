"""An English paragraph edit published to a translated build, against native Sphinx (ENGLISH-RST §6g–6h).

A small project is built in Vietnamese from a compiled per-page catalogue
(``gettext_compact = False``: the page's own domain, as the Manual's shards
are). An English edit is published through ``mihr_english.publish_edit``
from a Sphinx application opened on the existing environment, and compared
with native Sphinx's incremental build of the same edit:

- a re-wrap of a translated paragraph keeps the translation;
- a new message with no translation, a fuzzy one (not compiled) or one
  identical to its translation renders as native Sphinx renders it;
- a new message with a translation is refused (native Sphinx renders it);
- a catalogue replaced while the edit is published is refused.
"""

from io import BytesIO
from pathlib import Path
import tempfile
import time

from babel.messages import Catalog
from babel.messages.mofile import write_mo

import pytest
from sphinx.application import Sphinx

from translations import catalogue_capture  # pyright: ignore

ROOT = Path(__file__).resolve().parents[2]
from translations import mihr_english  # pyright: ignore
from translations.mihr_rst_edit import Refused  # pyright: ignore

INDEX = '''\
Project
=======

.. toctree::

   page
'''

PAGE = '''\
****
Page
****

First paragraph with *emphasis* that runs over
two lines of source.

Last paragraph.

Middle paragraph.
'''

TRANSLATIONS = {
    'Page': 'Trang',
    'First paragraph with *emphasis* that runs over two lines of source.':
        'Đoạn đầu với *nhấn mạnh* trải qua hai dòng nguồn.',
    'A translated message.': 'Một thông điệp đã dịch.',
    'An identical message.': 'An identical message.',
    'Bake Surface Normals': 'Nướng Pháp Tuyến Bề Mặt [Bake Surface Normals]',
}
FUZZY = {'A fuzzy message.': 'Một thông điệp chưa chắc.'}


def catalogue(translations=TRANSLATIONS) -> bytes:
    messages = Catalog(locale='vi')
    for msgid, msgstr in translations.items():
        messages.add(msgid, msgstr)
    for msgid, msgstr in FUZZY.items():
        messages.add(msgid, msgstr, flags=('fuzzy',))
    stream = BytesIO()
    write_mo(stream, messages, use_fuzzy=False)
    return stream.getvalue()


CLOCK_TICK = catalogue_capture.CLOCK_TICK_FLOOR_NS / 1e9 + 0.005


def make(root: Path, page: str, extensions=('native_index_entries',)) -> Path:
    source = root / 'src'
    source.mkdir(parents=True)
    (source / 'conf.py').write_text(
        f"import sys\nsys.path.insert(0, {str(ROOT / 'build_files' / 'extensions')!r})\n"
        # The clean-build search index, as production's conf (via search_index_builder).
        f"extensions = {list(extensions)!r}\n"
        "project = 'p'\nhtml_last_updated_fmt = None\nlanguage = 'vi'\n"
        "locale_dirs = ['../locale']\ngettext_compact = False\n", encoding='utf-8')
    (source / 'index.rst').write_text(INDEX, encoding='utf-8')
    (source / 'page.rst').write_text(page, encoding='utf-8')
    messages = root / 'locale' / 'vi' / 'LC_MESSAGES'
    messages.mkdir(parents=True)
    (messages / 'page.mo').write_bytes(catalogue())
    # A build reads these sources more than a clock tick after they were
    # saved, as LiveHTML's startup does: the edit's previous source is then
    # an observed capture past the clock floor (``publish_edit``).
    time.sleep(CLOCK_TICK)
    return source


def app_for(root: Path, *, fresh=False) -> Sphinx:
    source = root / 'src'
    return Sphinx(source, source, root / 'html', root / 'doctrees', 'html', status=None, warning=None,
                  freshenv=fresh)


def native_build(page: str, edited: str, extensions=('native_index_entries',)) -> Path:
    """Native Sphinx's output after an incremental build of the edit, from a build of *page*.

    The incremental build is the reference: its search index keeps a term
    whose pages were all removed (``"last": []``), as a fresh build does not.
    """
    root = Path(tempfile.mkdtemp(prefix='native-vi-'))
    make(root, page, extensions)
    app_for(root, fresh=True).build(force_all=True)
    source = root / 'src' / 'page.rst'
    staged = source.with_suffix('.tmp')
    staged.write_text(edited, encoding='utf-8')
    staged.replace(source)
    app_for(root).build()
    return root / 'html'


@pytest.fixture
def built(tmp_path):
    make(tmp_path, PAGE)
    app_for(tmp_path, fresh=True).build(force_all=True)
    source = tmp_path / 'src' / 'page.rst'
    return tmp_path, source, catalogue_capture.read(source)


def edit(source: Path, old: str, new: str) -> catalogue_capture.Capture:
    text = source.read_text(encoding='utf-8')
    assert old in text
    staged = source.with_suffix('.tmp')
    staged.write_text(text.replace(old, new, 1), encoding='utf-8')
    staged.replace(source)
    time.sleep(CLOCK_TICK)  # LiveHTML reads a save after its debounce, past the racy window
    return catalogue_capture.read(source)


def publish(root: Path, old, new):
    warm = app_for(root)
    stage = Path(tempfile.mkdtemp(prefix='stage-', dir=root / 'doctrees'))
    return mihr_english.publish_edit(warm, 'page', old, new, stage, root / 'doctrees' / 'environment.pickle',
                                     old_published=False)


@pytest.mark.parametrize('old, new, shown', [
    # A re-wrap: the message is unchanged, so the translation stays.
    ('that runs over\ntwo lines', 'that runs\nover two lines', 'Đoạn đầu với'),
    # No translation: the new English text.
    ('Last paragraph.', 'Last paragraph, edited.', 'Last paragraph, edited.'),
    # Fuzzy entries are not compiled: the new English text.
    ('Last paragraph.', 'A fuzzy message.', 'A fuzzy message.'),
    # A translation identical to its message.
    ('Last paragraph.', 'An identical message.', 'An identical message.'),
])
def test_the_published_translated_page_equals_a_native_build(built, old, new, shown):
    root, source, before = built
    after = edit(source, old, new)
    published = publish(root, before, after)
    assert published.paragraphs == 1
    native = native_build(PAGE, source.read_text(encoding='utf-8'))
    page = (root / 'html' / 'page.html').read_bytes()
    assert shown in page.decode('utf-8')
    assert page == (native / 'page.html').read_bytes()
    assert (root / 'html' / 'searchindex.js').read_bytes() == (native / 'searchindex.js').read_bytes()
    # A following native build reads nothing again and keeps the page.
    following = app_for(root)
    read_time = following.env.all_docs['page']
    following.build()
    assert following.env.all_docs['page'] == read_time
    assert (root / 'html' / 'page.html').read_bytes() == page


def test_an_edit_into_a_translated_message_is_refused(built):
    root, source, before = built
    page = (root / 'html' / 'page.html').read_bytes()
    after = edit(source, 'Last paragraph.', 'A translated message.')
    with pytest.raises(Refused, match='has a translation'):
        publish(root, before, after)
    assert (root / 'html' / 'page.html').read_bytes() == page
    native = app_for(root)
    native.build()
    assert 'Một thông điệp đã dịch.' in (root / 'html' / 'page.html').read_text(encoding='utf-8')


def test_a_catalogue_replaced_during_the_publication_is_refused(built, monkeypatch):
    root, source, before = built
    page = (root / 'html' / 'page.html').read_bytes()
    after = edit(source, 'Last paragraph.', 'Last paragraph, edited.')
    translate = mihr_english.translate_patches
    target = root / 'locale' / 'vi' / 'LC_MESSAGES' / 'page.mo'

    def compiled_meanwhile(app, doc, tree, patches):
        patches = translate(app, doc, tree, patches)
        staged = target.with_suffix('.new')
        staged.write_bytes(catalogue({**TRANSLATIONS, 'Last paragraph, edited.': 'Đoạn cuối, đã sửa.'}))
        staged.replace(target)
        return patches

    monkeypatch.setattr(mihr_english, 'translate_patches', compiled_meanwhile)
    with pytest.raises(Refused, match='catalogue of page changed'):
        publish(root, before, after)
    assert (root / 'html' / 'page.html').read_bytes() == page


def test_the_page_catalogue_is_the_pages_own_domain(built):
    root, _, _ = built
    app = app_for(root)
    messages, files = mihr_english.page_catalogue(app, 'page')
    assert [path.resolve() for path in files] == [root.resolve() / 'locale' / 'vi' / 'LC_MESSAGES' / 'page.mo']
    assert messages['A translated message.'] == 'Một thông điệp đã dịch.'
    assert 'A fuzzy message.' not in messages
    assert mihr_english.page_catalogue(app, 'index') == ({}, ())


@pytest.mark.fresh_interpreter
@pytest.mark.parametrize('killed_after', ['tree', 'page', 'index', 'environment'])
@pytest.mark.parametrize('old, new', [
    ('that runs over\ntwo lines', 'that runs\nover two lines'),
    ('Last paragraph.', 'Last paragraph, edited before a kill.'),
])
def test_a_kill_after_each_replaced_file_leaves_native_sphinx_a_correct_translation(built, killed_after, old, new):
    """SIGKILL just after each destination is replaced, in a forked child as in the renderer.

    A native incremental build then gives native Sphinx's page and index of
    the edit; before the environment is replaced the page is read again,
    after it nothing is.
    """
    import os
    import signal

    if killed_after == 'index' and '\n' in new:
        pytest.skip('A re-wrap keeps the words: the index is not replaced')
    root, source, before = built
    out, doctrees = root / 'html', root / 'doctrees'
    names = {out / 'page.html': 'page', doctrees / 'page.doctree': 'tree', out / 'searchindex.js': 'index',
             doctrees / 'environment.pickle': 'environment'}
    after = edit(source, old, new)
    reference = native_build(PAGE, source.read_text(encoding='utf-8'))
    stage = Path(tempfile.mkdtemp(prefix='stage-', dir=doctrees))
    warm = app_for(root)
    pid = os.fork()
    if pid == 0:
        try:
            replace = os.replace

            def killing(staged, target):
                replace(staged, target)
                if names.get(Path(target)) == killed_after:
                    os.kill(os.getpid(), signal.SIGKILL)

            os.replace = killing
            mihr_english.publish_edit(warm, 'page', before, after, stage, doctrees / 'environment.pickle',
                                      old_published=False)
        finally:
            os._exit(3)  # not reached when the kill landed
    assert os.waitpid(pid, 0)[1] == signal.SIGKILL

    native = app_for(root)
    read_time = native.env.all_docs['page']
    native.build()
    assert (native.env.all_docs['page'] != read_time) == (killed_after != 'environment')
    for name in ('page.html', 'searchindex.js'):
        assert (out / name).read_bytes() == (reference / name).read_bytes(), name


def test_a_catalogue_that_appears_during_the_publication_is_refused(built, monkeypatch):
    root, source, before = built
    target = root / 'locale' / 'vi' / 'LC_MESSAGES' / 'page.mo'
    target.unlink()  # the page has no catalogue when the edit is decided
    app_for(root).build()  # and native Sphinx has read it so
    page = (root / 'html' / 'page.html').read_bytes()
    before = catalogue_capture.read(source)
    after = edit(source, 'Last paragraph.', 'Last paragraph, edited.')
    translate = mihr_english.translate_patches

    def compiled_meanwhile(app, doc, tree, patches):
        patches = translate(app, doc, tree, patches)
        staged = target.with_suffix('.new')
        staged.write_bytes(catalogue({**TRANSLATIONS, 'Last paragraph, edited.': 'Đoạn cuối, đã sửa.'}))
        staged.replace(target)
        return patches

    monkeypatch.setattr(mihr_english, 'translate_patches', compiled_meanwhile)
    with pytest.raises(Refused, match='catalogue of page changed'):
        publish(root, before, after)
    assert (root / 'html' / 'page.html').read_bytes() == page


REPEAT_PAGE = PAGE + '''
.. rubric:: Page
'''


def test_an_edit_that_would_change_repeat_records_is_refused(tmp_path, monkeypatch):
    """A re-wrap onto three lines moves the rubric below it: its REPEAT record's line changes.

    MIHR refuses, so the environment (and the REPEAT JSON a commit encodes
    from it) never holds records a native build would not. Negative control:
    without the check, the published environment keeps the rubric's old line.
    """
    make(tmp_path, REPEAT_PAGE, ('native_index_entries', 'repeatable_builder'))
    app_for(tmp_path, fresh=True).build(force_all=True)
    source = tmp_path / 'src' / 'page.rst'
    before = catalogue_capture.read(source)
    after = edit(source, 'that runs over\ntwo lines', 'that\nruns over\ntwo lines')
    with pytest.raises(Refused, match='REPEAT output would change'):
        publish(tmp_path, before, after)

    monkeypatch.setattr(mihr_english, '_check_repeat', lambda *args: None)
    publish(tmp_path, before, after)
    published = app_for(tmp_path).env.repeatable_records['page']
    native = Sphinx(tmp_path / 'src', tmp_path / 'src', tmp_path / 'native', tmp_path / 'native-doctrees', 'html',
                    status=None, warning=None, freshenv=True)
    native.build(force_all=True)
    rubric = [record.source_line for record in published if record.node_tagname == 'rubric']
    assert rubric != [record.source_line for record in native.env.repeatable_records['page']
                      if record.node_tagname == 'rubric']


LABEL_PAGE = PAGE + '''
Bake Surface
Normals
'''


def test_a_translated_label_with_a_reading_hint_publishes_as_native_sphinx(tmp_path):
    """CP8 C4p-3: a re-wrapped short label whose translation carries a reading hint equals a native build.

    The retired MIHR reading-hint gate refused it (the label carried the
    doctree-read marker; HEAD fee3681b8 raises "gains a reading hint").
    Reading hints are now drawn by the browser only, so the published page,
    the index and the derived reading_hints.json equal native Sphinx's with
    the REPEAT extension loaded.
    """
    extensions = ('native_index_entries', 'repeatable_builder')
    make(tmp_path, LABEL_PAGE, extensions)
    app_for(tmp_path, fresh=True).build(force_all=True)
    source = tmp_path / 'src' / 'page.rst'
    before = catalogue_capture.read(source)
    after = edit(source, 'Bake Surface\nNormals', 'Bake\nSurface Normals')
    published = publish(tmp_path, before, after)
    assert published.paragraphs == 1
    native = native_build(LABEL_PAGE, source.read_text(encoding='utf-8'), extensions)
    page = (tmp_path / 'html' / 'page.html').read_bytes()
    assert 'Nướng Pháp Tuyến Bề Mặt [Bake Surface Normals]' in page.decode('utf-8')
    assert page == (native / 'page.html').read_bytes()
    for name in ('searchindex.js', 'reading_hints.json'):
        assert (tmp_path / 'html' / name).read_bytes() == (native / name).read_bytes(), name


def test_an_edit_that_adds_a_line_numbers_the_following_nodes_as_native_sphinx(built):
    from docutils import nodes
    import pickle

    root, source, before = built
    after = edit(source, 'that runs over\ntwo lines', 'that\nruns over\ntwo lines')
    publish(root, before, after)
    native = native_build(PAGE, source.read_text(encoding='utf-8'))

    def lines(tree):
        return [(node.tagname, node.line) for node in tree.findall(nodes.Element) if node.line is not None]
    published = pickle.loads((root / 'doctrees' / 'page.doctree').read_bytes())
    clean = pickle.loads((native.parent / 'doctrees' / 'page.doctree').read_bytes())
    assert lines(published) == lines(clean)
    assert (root / 'html' / 'page.html').read_bytes() == (native / 'page.html').read_bytes()


def test_a_published_translated_edit_leaves_the_catalogue_unchanged(built):
    """CP8 C4d, test 10 (R9): the English path never writes a PO file, nor the compiled catalogue."""
    import os

    root, source, before = built
    messages = root / 'locale' / 'vi' / 'LC_MESSAGES'
    po = messages / 'page.po'
    po.write_text('msgid ""\nmsgstr ""\n', encoding='utf-8')
    older = (messages / 'page.mo').stat().st_mtime_ns - 10**9  # Sphinx compiles no PO older than its MO
    os.utime(po, ns=(older, older))
    files = {path: (path.read_bytes(), catalogue_capture.signature(path)) for path in (po, messages / 'page.mo')}
    after = edit(source, 'Last paragraph.', 'Last paragraph, edited.')
    assert publish(root, before, after).paragraphs == 1
    assert {path: (path.read_bytes(), catalogue_capture.signature(path)) for path in files} == files
