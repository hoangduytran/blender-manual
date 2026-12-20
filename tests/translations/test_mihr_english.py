"""English paragraph edits published from a warm Sphinx application, against native Sphinx.

Each test builds a small project, edits a paragraph, publishes the edit
through ``mihr_english.publish_edit`` from a Sphinx application opened on
the existing environment (as a prewarmed renderer is), and compares with
native Sphinx:

- the published page equals the page a fresh native build of the edited
  project writes;
- a following native incremental build reads nothing again and leaves the
  page as published;
- a failure before the environment is replaced leaves the edit to the next
  native build, which reads the page again.
"""

import os
from pathlib import Path
import tempfile

import time

import pytest
from sphinx.application import Sphinx

from common import durability  # pyright: ignore
from translations import catalogue_capture  # pyright: ignore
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

First paragraph with *emphasis*.

- A list item.

Term
   Definition text.

Last paragraph.

.. include:: part.inc
'''


CLOCK_TICK = catalogue_capture.CLOCK_TICK_FLOOR_NS / 1e9 + 0.005


def make(root: Path, page: str) -> Path:
    source = root / 'src'
    source.mkdir(parents=True)
    (source / 'conf.py').write_text("project = 'p'\nhtml_last_updated_fmt = None\n", encoding='utf-8')
    (source / 'index.rst').write_text(INDEX, encoding='utf-8')
    (source / 'page.rst').write_text(page, encoding='utf-8')
    (source / 'part.inc').write_text('Included text.\n', encoding='utf-8')
    # A build reads these sources more than a clock tick after they were
    # saved, as LiveHTML's startup does: the edit's previous source is then
    # an observed capture past the clock floor (``publish_edit``).
    time.sleep(CLOCK_TICK)
    return source


def app_for(root: Path, *, fresh=False) -> Sphinx:
    source = root / 'src'
    return Sphinx(source, source, root / 'html', root / 'doctrees', 'html', status=None, warning=None,
                  freshenv=fresh)


def native_build(page: str) -> Path:
    root = Path(tempfile.mkdtemp(prefix='native-'))
    make(root, page)
    app = app_for(root, fresh=True)
    app.build(force_all=True)
    return root / 'html'


def native_page(page: str) -> bytes:
    return (native_build(page) / 'page.html').read_bytes()


@pytest.fixture
def built(tmp_path):
    make(tmp_path, PAGE)
    app = app_for(tmp_path, fresh=True)
    app.build(force_all=True)
    source = tmp_path / 'src' / 'page.rst'
    old = catalogue_capture.read(source)
    return tmp_path, source, old


def edit(source: Path, old: str, new: str) -> catalogue_capture.Capture:
    text = source.read_text(encoding='utf-8').replace(old, new, 1)
    staged = source.with_suffix('.tmp')
    staged.write_text(text, encoding='utf-8')
    staged.replace(source)
    time.sleep(CLOCK_TICK)  # LiveHTML reads a save after its debounce, past the racy window
    return catalogue_capture.read(source)


def publish(root: Path, old, new, *, old_published=False):
    """Publish the edit from *old*, observed after a native build unless *old_published* (an earlier publication)."""
    warm = app_for(root)
    stage = Path(tempfile.mkdtemp(prefix='stage-', dir=root / 'doctrees'))
    return mihr_english.publish_edit(warm, 'page', old, new, stage, root / 'doctrees' / 'environment.pickle',
                                     old_published=old_published)


@pytest.mark.parametrize('old, new', [
    ('First paragraph with *emphasis*.', 'First paragraph, now with *more emphasis*.'),
    ('- A list item.', '- A list item, edited.'),
    ('   Definition text.', '   Definition text, edited with ``code``.'),
    ('Last paragraph.', 'Last paragraph, edited.'),
])
def test_the_published_page_equals_a_native_build_of_the_edited_source(built, old, new):
    root, source, before = built
    after = edit(source, old, new)
    published = publish(root, before, after)
    assert published.paragraphs == 1
    native = native_build(source.read_text(encoding='utf-8'))
    assert (root / 'html' / 'page.html').read_bytes() == (native / 'page.html').read_bytes()
    assert published.index_changed
    assert (root / 'html' / 'searchindex.js').read_bytes() == (native / 'searchindex.js').read_bytes()


def test_a_following_native_build_reads_nothing_again(built):
    root, source, before = built
    after = edit(source, 'Last paragraph.', 'Last paragraph, edited.')
    publish(root, before, after)
    page = (root / 'html' / 'page.html').read_bytes()
    native = app_for(root)
    read_time = native.env.all_docs['page']
    native.build()
    assert native.env.all_docs['page'] == read_time  # not read again
    assert (root / 'html' / 'page.html').read_bytes() == page


def test_a_failure_before_the_environment_leaves_the_edit_to_native_sphinx(built, monkeypatch):
    root, source, before = built
    after = edit(source, 'Last paragraph.', 'Last paragraph, edited.')
    environment = root / 'doctrees' / 'environment.pickle'
    original = mihr_english.publish_staged

    def crash(staged, target, version):
        if target == environment:
            raise OSError('simulated failure before the environment is replaced')
        return original(staged, target, version)

    monkeypatch.setattr(mihr_english, 'publish_staged', crash)
    with pytest.raises(OSError):
        publish(root, before, after)
    monkeypatch.undo()
    native = app_for(root)
    read_time = native.env.all_docs['page']
    native.build()
    assert native.env.all_docs['page'] != read_time  # read again
    assert (root / 'html' / 'page.html').read_bytes() == native_page(source.read_text(encoding='utf-8'))


def test_a_structural_edit_writes_nothing(built):
    root, source, before = built
    files = {path: path.read_bytes() for path in (root / 'html' / 'page.html', root / 'doctrees' / 'page.doctree',
                                                  root / 'doctrees' / 'environment.pickle')}
    after = edit(source, 'Page\n****', 'Paper\n*****')
    with pytest.raises(Refused):
        publish(root, before, after)
    assert {path: path.read_bytes() for path in files} == files


def test_a_doctree_older_than_the_captured_source_is_refused(built):
    root, source, _ = built
    stale = edit(source, 'Last paragraph.', 'Changed without a render.')
    after = edit(source, 'Changed without a render.', 'Changed again.')
    with pytest.raises(Refused, match='may not be'):
        publish(root, stale, after)


def test_the_read_time_is_the_capture_time_so_a_later_save_is_read_again(built):
    root, source, before = built
    after = edit(source, 'Last paragraph.', 'Last paragraph, edited.')
    publish(root, before, after)
    native = app_for(root)
    assert native.env.all_docs['page'] == -(after.signature[3] // -1_000)
    import os
    later = edit(source, 'Last paragraph, edited.', 'Saved again after the capture.')
    os.utime(source, ns=(later.signature[3] + 1_000, later.signature[3] + 1_000))
    native.build()
    assert b'Saved again after the capture.' in (root / 'html' / 'page.html').read_bytes()


def test_a_whole_second_modification_time_inside_the_tick_is_refused(built):
    import os
    import time

    root, source, before = built
    edit(source, 'Last paragraph.', 'Last paragraph, edited.')
    now = time.time_ns()
    os.utime(source, ns=(now - now % 1_000_000_000,) * 2)
    after = catalogue_capture.read(source)
    with pytest.raises(Refused, match='too recent'):
        publish(root, before, after)


def test_a_dependency_changed_since_the_last_read_is_refused(built):
    """Moving the read time forward would hide it: Sphinx compares dependencies with the same time."""
    import os

    root, source, before = built
    include = root / 'src' / 'part.inc'
    include.write_text('Included text, changed.\n', encoding='utf-8')
    later = include.stat().st_mtime_ns + 5_000
    os.utime(include, ns=(later, later))
    after = edit(source, 'Last paragraph.', 'Last paragraph, edited.')
    with pytest.raises(Refused, match='dependency'):
        publish(root, before, after)


def test_the_next_save_of_a_published_paragraph_is_published_too(built):
    """The published doctree records the native source position, so the next save is indexed."""
    root, source, before = built
    first = edit(source, 'Last paragraph.', 'Last paragraph, edited once.')
    publish(root, before, first)
    second = edit(source, 'Last paragraph, edited once.', 'Last paragraph.')
    assert publish(root, first, second, old_published=True).paragraphs == 1
    assert (root / 'html' / 'page.html').read_bytes() == native_page(source.read_text(encoding='utf-8'))


def test_an_old_capture_in_the_same_second_as_sphinx_read_is_refused(built):
    """On a whole-second volume a save in the tick of Sphinx's read is not later than the read time."""
    import dataclasses

    root, source, before = built
    read_us = app_for(root).env.all_docs['page']
    whole_second = read_us * 1_000 - read_us * 1_000 % 1_000_000_000
    signature = (*before.signature[:3], whole_second, *before.signature[4:])
    # Captured long after the read, so the capture alone does not look racy.
    old = dataclasses.replace(before, signature=signature, read_ns=whole_second + 10 * 1_000_000_000)
    assert not old.racy()
    after = edit(source, 'Last paragraph.', 'Last paragraph, edited.')
    with pytest.raises(Refused, match='may not be'):
        publish(root, old, after)


def test_a_page_other_pages_include_is_refused(tmp_path):
    """The including pages would keep the old paragraph (the manual has no exclude_patterns)."""
    source = make(tmp_path, PAGE)
    (source / 'index.rst').write_text(INDEX + '   other\n', encoding='utf-8')
    (source / 'other.rst').write_text('Other\n=====\n\n.. include:: page.rst\n', encoding='utf-8')
    app_for(tmp_path, fresh=True).build(force_all=True)
    page = source / 'page.rst'
    before = catalogue_capture.read(page)
    after = edit(page, 'Last paragraph.', 'Last paragraph, edited.')
    with pytest.raises(Refused, match='included by other pages'):
        publish(tmp_path, before, after)
    assert b'Last paragraph, edited.' not in (tmp_path / 'html' / 'page.html').read_bytes()


EXTENSIONS = Path(__file__).resolve().parents[2] / 'build_files' / 'extensions'
FIND_CONF = (f"import sys\nsys.path.insert(0, {str(EXTENSIONS)!r})\nproject = 'p'\n"
             "html_last_updated_fmt = None\nextensions = ['search_index_builder']\n")
SECOND = 'Second\n======\n\nSecond page paragraph.\n'


def build(root, page, second=SECOND):
    """A native build with the English Find index; the edited page's source."""
    source = make(root, page)
    (source / 'conf.py').write_text(FIND_CONF, encoding='utf-8')
    (source / 'index.rst').write_text(INDEX + '   second\n', encoding='utf-8')
    (source / 'second.rst').write_text(second, encoding='utf-8')
    app_for(root, fresh=True).build(force_all=True)
    return source / 'page.rst'


def records(root):
    import gzip
    import pickle

    with gzip.open(root / 'html' / 'searchindex.pkl.gz') as stream:
        return [vars(record) for record in pickle.load(stream)]


def test_the_english_find_index_equals_a_native_build_of_the_edited_source(tmp_path):
    """The resident Find reads ``searchindex.pkl.gz`` at the native commit: it must hold the new text.

    Compared with native incremental Sphinx from the same start, record for
    record and in order (a re-read page's records move to the end).
    """
    page = build(tmp_path / 'warm', PAGE)
    before = catalogue_capture.read(page)
    after = edit(page, 'Last paragraph.', 'Last paragraph, edited for Find.')
    publish(tmp_path / 'warm', before, after)
    edit(build(tmp_path / 'native', PAGE), 'Last paragraph.', 'Last paragraph, edited for Find.')
    app_for(tmp_path / 'native').build()
    assert any(r['msgid'] == 'Last paragraph, edited for Find.' for r in records(tmp_path / 'warm'))
    assert records(tmp_path / 'warm') == records(tmp_path / 'native')


@pytest.mark.fresh_interpreter
def test_a_warm_process_publishing_through_forks_keeps_each_page_published(tmp_path):
    """The renderer publishes in a fork, then records the same publication itself.

    Without that, the second page's publication would write the first page's
    old Find records (and environment) back.
    """
    import os

    root = tmp_path / 'warm'
    page = build(root, PAGE)
    second = root / 'src' / 'second.rst'
    warm = app_for(root)
    environment = root / 'doctrees' / 'environment.pickle'

    def in_fork(doc, old, new):
        stage = Path(tempfile.mkdtemp(prefix='stage-', dir=root / 'doctrees'))
        pid = os.fork()
        if pid == 0:
            status = 1
            try:
                mihr_english.publish_edit(warm, doc, old, new, stage, environment, old_published=False)
                status = 0
            finally:
                os._exit(status)
        assert os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == 0
        mihr_english.record_publication(warm, doc, new)

    in_fork('page', catalogue_capture.read(page), edit(page, 'Last paragraph.', 'Last paragraph, first page.'))
    in_fork('second', catalogue_capture.read(second),
            edit(second, 'Second page paragraph.', 'Second page paragraph, edited.'))
    build(tmp_path / 'native', page.read_text(encoding='utf-8'), second.read_text(encoding='utf-8'))
    assert records(root) == records(tmp_path / 'native')
    after = app_for(root)
    after.build()
    assert records(root) == records(tmp_path / 'native')  # the saved environment holds both edits too
    assert b'Last paragraph, first page.' in (root / 'html' / 'page.html').read_bytes()


@pytest.mark.fresh_interpreter
@pytest.mark.parametrize('killed_after', ['tree', 'page', 'index', 'find', 'environment'])
def test_a_kill_after_each_replaced_file_leaves_native_sphinx_a_correct_result(tmp_path, killed_after):
    """SIGKILL at a fixed point: just after each destination is replaced.

    The publication runs in a forked child, as in the renderer; the child
    kills itself right after ``os.replace`` of the named destination. Then a
    native incremental build must give the page and the English Find index
    of a native build of the edited source. Before the environment is
    replaced the page must be read again; after it, nothing is.
    """
    import os
    import signal

    root = tmp_path / 'warm'
    page = build(root, PAGE)
    out, doctrees = root / 'html', root / 'doctrees'
    names = {out / 'page.html': 'page', doctrees / 'page.doctree': 'tree', out / 'searchindex.js': 'index',
             out / 'searchindex.pkl.gz': 'find', doctrees / 'environment.pickle': 'environment'}
    before = catalogue_capture.read(page)
    after = edit(page, 'Last paragraph.', 'Last paragraph, edited before a kill.')
    stage = Path(tempfile.mkdtemp(prefix='stage-', dir=doctrees))
    # The reference: native incremental Sphinx from the same start (a fresh
    # build orders the Find records differently: a re-read page's records
    # move to the end of the environment's store).
    reference = tmp_path / 'native'
    edit(build(reference, PAGE), 'Last paragraph.', 'Last paragraph, edited before a kill.')
    reference_app = app_for(reference)
    read_time = reference_app.env.all_docs['page']
    reference_app.build()
    assert reference_app.env.all_docs['page'] != read_time  # incremental: read again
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
    reread = native.env.all_docs['page'] != read_time
    assert reread == (killed_after != 'environment')
    for name in ('page.html', 'searchindex.js'):
        assert (out / name).read_bytes() == (reference / 'html' / name).read_bytes(), name
    assert records(root) == records(reference)  # in native incremental order too


def test_an_observed_capture_saved_within_a_clock_tick_of_sphinx_read_is_refused(tmp_path):
    """Review of 2b59f799b: the clock floor stays for captures compared with another process's read time.

    CP8 C4d: the watcher observes the capture and the renderer checks it
    (``mihr_english._cached_doctree_is_capture``); before C4d each renderer
    made the same check of its own startup read. A capture this language
    published compares without the floor, as Sphinx's own check does.
    """
    import os

    pages = {}
    for name in ('close', 'far'):
        path = tmp_path / f'{name}.rst'
        path.write_text('Text.\n', encoding='utf-8')
        pages[name] = path
    time.sleep(CLOCK_TICK)
    stamp = time.time_ns() - 2 * 10**9
    for path in pages.values():
        os.utime(path, ns=(stamp + 7, stamp + 7))
    time.sleep(CLOCK_TICK)  # the change time set by utime
    read_us = {'close': -(-(stamp + 7 + 5_000_000) // 1_000),  # Sphinx read 5 ms after the save
               'far': -(-(stamp + 7 + 500_000_000) // 1_000)}  # and 500 ms after
    captures = {name: catalogue_capture.read(path) for name, path in pages.items()}
    current = {name for name in pages
               if mihr_english._cached_doctree_is_capture(captures[name], read_us[name], clock_floor=True)}
    assert current == {'far'}
    assert all(mihr_english._cached_doctree_is_capture(captures[name], read_us[name], clock_floor=False)
               for name in pages)


def test_publication_applies_the_clock_floor_to_an_observed_capture_only(built):
    """CP8 C4d (R3): the provenance decides the floor, in ``publish_edit`` itself.

    The old capture's modification time is set 5 ms before Sphinx's read:
    observed (another process's read), it is refused; published by this
    language, the same comparison passes, as Sphinx's own does.
    """
    import dataclasses

    root, source, before = built
    read_us = app_for(root).env.all_docs['page']
    close = read_us * 1_000 - 5_000_000
    signature = (*before.signature[:3], close, close)
    old = dataclasses.replace(before, signature=signature, read_ns=close + 10 * 1_000_000_000)
    after = edit(source, 'Last paragraph.', 'Last paragraph, edited.')
    with pytest.raises(Refused, match='may not be'):
        publish(root, old, after)
    assert publish(root, old, after, old_published=True).paragraphs == 1


@pytest.mark.parametrize('old_published', [False, True])
def test_a_previous_version_read_over_by_another_render_is_not_detected_here(built, old_published):
    """Review of 97957bdf2, B1 (the reviewer's reproduction): ``publish_edit`` trusts its *old*.

    A save X, a native build that reads it (another batch's render), then a
    save that undoes X and edits another paragraph: published from the stale
    v1, the page keeps X's text, unlike native Sphinx. The read time cannot
    tell, so the caller must never send such an *old*: v1's file identity no
    longer matches, which is what ``watcher.LanguageRenders`` drops entries
    on after every render (``test_a_page_saved_during_another_batchs_render…``).
    """
    root, source, v1 = built
    edit(source, 'First paragraph with *emphasis*.', 'First paragraph, saved meanwhile.')
    app_for(root).build()  # another batch's native render reads v2
    edit(source, 'First paragraph, saved meanwhile.', 'First paragraph with *emphasis*.')
    v3 = edit(source, 'Last paragraph.', 'Last paragraph, edited.')
    assert catalogue_capture.signature(source) != v1.signature  # the watcher's rule drops v1
    publish(root, v1, v3, old_published=old_published)
    published = (root / 'html' / 'page.html').read_bytes()
    assert b'First paragraph, saved meanwhile.' in published
    assert published != native_page(source.read_text(encoding='utf-8'))


def test_a_racy_observed_capture_is_refused(tmp_path):
    """An observed capture read within a tick of its own modification may not hold the bytes Sphinx read."""
    import dataclasses

    page = tmp_path / 'page.rst'
    page.write_text('Text.\n', encoding='utf-8')
    time.sleep(CLOCK_TICK)
    capture = catalogue_capture.read(page)
    modified = capture.signature[catalogue_capture.IdentityField.MODIFIED_NS]
    racy = dataclasses.replace(capture, read_ns=modified + 1)
    read_us = -(-(modified + 10**9) // 1_000)
    assert mihr_english._cached_doctree_is_capture(capture, read_us, clock_floor=True)
    assert not mihr_english._cached_doctree_is_capture(racy, read_us, clock_floor=True)


def test_the_capture_protocol_round_trips_a_capture_exactly():
    """CP8 C4d: the request carries both captures in its one JSON line (``prewarmed_sphinx``)."""
    import json

    from translations import prewarmed_sphinx  # pyright: ignore

    capture = catalogue_capture.Capture('Ünïcode\nlines\r\n'.encode('utf-8') + bytes(range(256)),
                                        (1, 2, 3, 4_000_000_007, 5_000_000_011), 6_000_000_013)
    line = json.dumps(prewarmed_sphinx._encode_capture(capture), ensure_ascii=True)
    assert '\n' not in line
    assert prewarmed_sphinx._decode_capture(json.loads(line)) == capture
    for damaged in ({'signature': [1, 2]}, {'read_ns': '1'}, {'data': '***'}):
        with pytest.raises((ValueError, TypeError)):
            prewarmed_sphinx._decode_capture({**json.loads(line), **damaged})


@pytest.mark.parametrize('provenance', [True, 'yes'])
def test_the_english_worker_reads_no_source(tmp_path, monkeypatch, provenance):
    """CP8 C4d, test 2: the worker publishes the captures it is sent; it reads no RST.

    A provenance that is not a bool is refused (review of 97957bdf2, S2).

    The worker loop (``prewarmed_sphinx._work_english``) runs in this
    process, its Sphinx application and fork replaced: one request, then
    the connection closes.
    """
    import json
    import socket
    from types import SimpleNamespace

    import resources.prepared_tree  # pyright: ignore
    from translations import prewarmed_sphinx  # pyright: ignore

    page = tmp_path / 'page.rst'
    page.write_text('New text.\n', encoding='utf-8')
    record = SimpleNamespace(is_translated=False)
    config = SimpleNamespace(project_root=tmp_path, build_root=None, source_dir=tmp_path,
                             environment_git_authoritative=False, for_language=lambda code: record)
    inputs = SimpleNamespace(current=lambda: True, environment=tmp_path / 'environment.pickle', stamp=None)
    app = SimpleNamespace(env=SimpleNamespace(found_docs={'page'}, doc2path=lambda doc: str(page)))
    published, recorded = [], []

    def fork(channel, app, root, doc, old, new, stage, environment, proof=None, cfg=None, seed=None, *,
             old_published):
        published.append((doc, old, new, old_published, proof))
        return 0

    monkeypatch.setenv(prewarmed_sphinx.ENV_BUILD_CONFIG, '{}')
    monkeypatch.setattr(prewarmed_sphinx.MultiLanguageBuildConfig, 'from_json', staticmethod(lambda text: config))
    monkeypatch.setattr(resources.prepared_tree, 'managed_root', lambda project, build: tmp_path)
    monkeypatch.setattr(prewarmed_sphinx._EnglishInputs, 'of', classmethod(lambda cls, *args: inputs))
    monkeypatch.setattr(prewarmed_sphinx, '_start_english', lambda *args: app)
    monkeypatch.setattr(prewarmed_sphinx, '_publish_english_in_fork', fork)
    monkeypatch.setattr(mihr_english, 'record_publication', lambda app, doc, new: recorded.append((doc, new)))
    old = catalogue_capture.Capture(b'Old text.\n', (1, 2, 10, 3_000, 3_000), 4_000)
    new = catalogue_capture.Capture(b'New text.\n', (1, 3, 10, 5_000, 5_000), 6_000)
    request = {'doc': 'page', 'stage': str(tmp_path), 'proof': None, 'old': prewarmed_sphinx._encode_capture(old),
               'new': prewarmed_sphinx._encode_capture(new), 'old_published': provenance}
    caller, worker = socket.socketpair()
    with caller, worker:
        caller.sendall(json.dumps(request).encode() + b'\n')
        caller.shutdown(socket.SHUT_WR)
        reads = catalogue_capture.counts()[catalogue_capture.CaptureCount.READS]
        prewarmed_sphinx._work_english(worker, 'en')
        assert catalogue_capture.counts()[catalogue_capture.CaptureCount.READS] == reads
        worker.shutdown(socket.SHUT_WR)
        replies = caller.makefile('rb').read().splitlines()
    if provenance is True:
        assert [json.loads(reply) for reply in replies] == [{'ready': True}, {'status': 0}]
        assert published == [('page', old, new, True, None)]
        assert recorded == [('page', new)]
    else:  # a provenance that is not a bool is refused before any publication (review S2, M6)
        refused = {'status': prewarmed_sphinx.ENGLISH_REFUSED}
        assert [json.loads(reply) for reply in replies] == [{'ready': True}, refused]
        assert published == [] and recorded == []


INDEXED = PAGE.replace('First paragraph', '.. index:: Widget; Alpha\n\nFirst paragraph', 1) + '''
.. glossary::

   Sprocket
      A toothed wheel.
'''


@pytest.fixture
def indexed(tmp_path):
    make(tmp_path, INDEXED)
    app_for(tmp_path, fresh=True).build(force_all=True)
    source = tmp_path / 'src' / 'page.rst'
    return tmp_path, source, catalogue_capture.read(source)


@pytest.mark.parametrize('old, new', [
    ('.. index:: Widget; Alpha', '.. index:: Widget; Beta'),
    ('   Sprocket', '   Cog'),
])
def test_an_edit_of_an_index_entry_or_glossary_term_is_refused(indexed, old, new):
    """Index entries and glossary terms are structure, not paragraph text (review of 6fef4932): native Sphinx."""
    root, source, before = indexed
    files = {path: path.read_bytes() for path in (root / 'html' / 'page.html', root / 'html' / 'searchindex.js',
                                                  root / 'doctrees' / 'page.doctree',
                                                  root / 'doctrees' / 'environment.pickle')}
    after = edit(source, old, new)
    with pytest.raises(Refused):
        publish(root, before, after)
    assert {path: path.read_bytes() for path in files} == files


def test_a_paragraph_edit_of_a_page_with_index_entries_keeps_them_as_a_native_build(indexed):
    root, source, before = indexed
    after = edit(source, '      A toothed wheel.', '      A toothed wheel, edited.')
    assert publish(root, before, after).paragraphs == 1
    native = native_build(source.read_text(encoding='utf-8'))
    assert (root / 'html' / 'page.html').read_bytes() == (native / 'page.html').read_bytes()
    published = (root / 'html' / 'searchindex.js').read_bytes()
    assert published == (native / 'searchindex.js').read_bytes()
    assert b'"sprocket"' in published and b'"widget"' in published


@pytest.mark.parametrize('protected', [True, False], ids=['fix', 'negative-control'])
def test_the_staged_page_is_synced_before_its_rename(built, monkeypatch, tmp_path, protected):
    """C5h-0: Sphinx writes the staged page by path, unsynced; its data is synced before the rename publishes it.

    The trace records the file of every data sync (``durability.sync_fd``, whoever imported it) and
    every rename; the staged page's file must be synced before the rename onto
    the page. This shows the order "data synced, then renamed", not durability
    across a power loss. With ``BF_DURABILITY_TRACE`` set, the page sync is also
    in the project's own trace, from ``mihr_english``. The negative control
    removes the page sync.
    """
    import common.durability as durability  # pyright: ignore

    root, source, before = built
    after = edit(source, 'Last paragraph.', 'Last paragraph, edited.')
    if not protected:
        monkeypatch.setattr(mihr_english, 'fsync_path', lambda path, **kwargs: None)
    events = []
    real_sync, real_replace = durability._sync, os.replace

    def traced_sync(fd, selected):
        info = os.fstat(fd)
        events.append(('sync', (info.st_dev, info.st_ino)))
        real_sync(fd, selected)

    def traced_replace(staged, target):
        info = os.lstat(staged)
        events.append(('rename', (info.st_dev, info.st_ino), Path(target).name))
        real_replace(staged, target)

    trace = tmp_path / 'durability.trace'
    monkeypatch.setenv(durability.ENV_DURABILITY_TRACE, str(trace))
    monkeypatch.setattr(durability, '_sync', traced_sync)   # under every sync_fd binding
    monkeypatch.setattr(os, 'replace', traced_replace)
    publish(root, before, after)
    page = next(i for i, event in enumerate(events) if event[0] == 'rename' and event[2] == 'page.html')
    synced = {event[1] for event in events[:page] if event[0] == 'sync'}
    assert (events[page][1] in synced) is protected, 'the staged page was renamed before its data was synced'
    lines = Path(mihr_english.__file__).read_text(encoding='utf-8').splitlines()
    calls = [n for n, line in enumerate(lines, 1) if line.strip() == 'fsync_path(stage / EnglishStage.PAGE)']
    assert len(calls) == 1, f'expected one page-sync call in mihr_english.py, found lines {calls}'
    call = calls[0]
    sites = trace.read_text(encoding='utf-8') if trace.exists() else ''
    assert (f'mihr_english.py:{call}' in sites) is protected, 'the project trace does not show the page sync'


def _linked_root(tmp_path: Path) -> Path:
    """A build root reached through a symbolic link, as a build under ``/var`` (``/private/var``) is."""
    (tmp_path / 'real').mkdir()
    (tmp_path / 'link').symlink_to(tmp_path / 'real', target_is_directory=True)
    return tmp_path / 'link' / 'warm'


def _linked_publish(root: Path, old, new, environment: Path):
    warm = app_for(root)
    stage = Path(tempfile.mkdtemp(prefix='stage-', dir=root / 'doctrees'))   # reached through the link too
    return mihr_english.publish_edit(warm, 'page', old, new, stage, environment, old_published=False)


def test_an_english_edit_through_a_linked_build_root_publishes_every_target(tmp_path):
    """CP8 C5h D3: Sphinx resolves its output and doctree directories and the build configuration resolves the
    build root, so every target is canonical, and ``publish_staged`` (``file_version``) publishes through a link.

    The environment is given as production derives it (``record.doctree_dir``, resolved).
    """
    root = _linked_root(tmp_path)
    page = build(root, PAGE)
    before = catalogue_capture.read(page)
    after = edit(page, 'Last paragraph.', 'Last paragraph, edited through a link.')
    real = root.resolve()
    targets = [real / 'html' / 'page.html', real / 'html' / 'searchindex.js', real / 'html' / 'searchindex.pkl.gz',
               real / 'doctrees' / 'page.doctree', real / 'doctrees' / 'environment.pickle']
    versions = {path: durability.file_version(path) for path in targets}

    published = _linked_publish(root, before, after, real / 'doctrees' / 'environment.pickle')

    assert published.index_changed
    assert all(durability.file_version(path) != version for path, version in versions.items())
    assert b'Last paragraph, edited through a link.' in (real / 'html' / 'page.html').read_bytes()
    assert any(r['msgid'] == 'Last paragraph, edited through a link.' for r in records(real))


def test_an_environment_argument_spelled_through_a_link_is_refused_before_any_write(tmp_path):
    """CP8 C5h D3: no production caller passes one; a linked target is refused before anything is renamed,
    and the edit is left to native Sphinx (a non-``Refused`` error)."""
    root = _linked_root(tmp_path)
    page = build(root, PAGE)
    before = catalogue_capture.read(page)
    after = edit(page, 'Last paragraph.', 'Last paragraph, edited through a link.')
    real = root.resolve()
    files = {path: path.read_bytes() for path in (real / 'html' / 'page.html', real / 'html' / 'searchindex.js',
                                                  real / 'html' / 'searchindex.pkl.gz',
                                                  real / 'doctrees' / 'page.doctree',
                                                  real / 'doctrees' / 'environment.pickle')}

    with pytest.raises(RuntimeError, match='Linked render artifact'):
        _linked_publish(root, before, after, root / 'doctrees' / 'environment.pickle')

    assert {path: path.read_bytes() for path in files} == files


def test_every_replaced_files_directory_is_synced_after_its_rename(built, monkeypatch):
    """review-c5h N2 (a gap that predates C5h): ``publish_edit`` syncs the doctree, page and output directories
    after the batch of renames, and the environment's directory after the environment's rename."""
    root, source, before = built
    after = edit(source, 'Last paragraph.', 'Last paragraph, edited.')
    events = []
    rename, sync = mihr_english.publish_staged, mihr_english.sync_directory
    monkeypatch.setattr(mihr_english, 'publish_staged',
                        lambda stage, target, version: (events.append(('rename', target)), rename(stage, target, version))[1])
    monkeypatch.setattr(mihr_english, 'sync_directory', lambda path: (events.append(('sync', Path(path))), sync(path))[1])
    publish(root, before, after)

    html, doctrees = (root / 'html').resolve(), (root / 'doctrees').resolve()
    renamed = [target for kind, target in events if kind == 'rename']
    assert renamed[-1] == root / 'doctrees' / 'environment.pickle'
    batch = [path for kind, path in events[:events.index(('rename', renamed[-1]))] if kind == 'sync']
    assert {path.resolve() for path in batch} == {html, doctrees}
    assert events.index(('rename', renamed[-2])) < events.index(next(e for e in events if e[0] == 'sync'))
    assert events[-1][0] == 'sync' and events[-1][1].resolve() == doctrees
