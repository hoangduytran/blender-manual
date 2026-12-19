"""One-document MIHR generations on the multi lane, against independent native Sphinx builds (CP8 C3b).

The single-document lane (``mihr_fragment``, ``mihr_authoritative.reconcile_fragment``,
``ReconciliationProof``) retired in C3d. Its native tests are ported here to the
multi lane (``MultiDocumentProof`` and ``mihr_multi_render.reconcile_generation``)
for a ticket of one document:

- ``test_mihr_fragment_native``: the ``fragment_*`` tests;
- ``test_mihr_authoritative_native``: the ``direct_*`` tests and the REPEAT variants;
- ``test_mihr_grouped_native``: the ``group_*`` tests.

Every test runs with ``BF_LIVEHTML_MIHR`` as the only MIHR switch (CP8 C3e
folded the four lane switches into it) and with each element locator of the
lane (``BF_LIVEHTML_MIHR_MARKERS``: ``0`` the paragraph table, ``1`` the markers).
Where the two locators take a different path for the same edit (a direct
publication or a native render), the test names the path each one takes;
the published result is the native one either way.

The worker is ``test_mihr_multidoc_native._WORKER``: its modes ``apply``,
``exit-<file>`` (exit before that file is renamed into place), ``exit-after``
(exit after publication, before the acknowledgement) and ``repeat-changed``
replace the ``_DIRECT`` modes of the single lane.
"""

import json
import os
import pickle
import subprocess
import sys
from unittest.mock import patch

from docutils import nodes
import pytest
from sphinx.search import js_index

import test_gettext_identity_native as fixture
from common import build_commands
from common.constants import ENV_LIVEHTML_MIHR, ENV_MIHR_MARKERS
from resources.prepared_tree import MARKER
from test_mihr_multidoc_native import _WORKER, LOCATORS, markers  # noqa: F401  (fixture)
from translations.compiler_keys import ChangeKey
from translations.compiler_receipt import receipt_path
from translations.incremental_compiler import IncrementalCompiler
from translations.mihr_keys import BaseKey
from translations.mihr_reconciliation import ReconciliationError, incremental_changes
from translations.pending_invalidations import FIELD, FRAGMENT_BASE, ticket
from translations.render_acknowledgement import MIHR_DURABLE_RENDER, run_sphinx

pytestmark = LOCATORS

# Exit statuses of the worker: an interruption, and a declined generation (no work done).
INTERRUPTED, DECLINED, REFUSED = 83, 84, 1
PARAGRAPH_TABLE, MARKERS = '0', '1'


class OneDocument(fixture.NativeIdentityTests):
    """Page ``y`` (two paragraphs, plus :attr:`extra_paragraphs`) under the root ``x``, seeded natively.

    The seed is a durable native render on the multi lane, so the receipt holds
    a multi-document base (``FRAGMENT_BASE``) for ``y``.
    """

    __test__ = False
    msgid = 'An independent paragraph uses simple words.'
    other_msgid = 'Another passage uses independent words.'
    extra_paragraphs = ()
    extensions = ('i18n_shards', 'native_index_entries')

    def setUp(self):
        super().setUp()
        self.config.write_snapshots()
        with (self.src / 'x.rst').open('a', encoding='utf-8') as stream:
            stream.write('\n.. toctree::\n\n   y\n')
        with (self.src / 'y.rst').open('a', encoding='utf-8') as stream:
            stream.write(f'\n{self.msgid}\n\n{self.other_msgid}\n')
            for message, _ in self.extra_paragraphs:
                stream.write(f'\n{message}\n')
        self.catalog.add(self.msgid, 'Nội dung văn bản trước.', locations=[('manual/y.rst', 6)])
        self.catalog.add(self.other_msgid, 'Một đoạn khác độc lập.', locations=[('manual/y.rst', 8)])
        for index, (message, translation) in enumerate(self.extra_paragraphs):
            self.catalog.add(message, translation, locations=[('manual/y.rst', 10 + index * 2)])
        self.prepare_sources()
        self.source_before = {path.name: fixture.fingerprint(path) for path in self.src.glob('*.rst')}
        self.write()
        (self.src / 'conf.py').write_text(
            f"import sys\nsys.path.insert(0, {str(fixture.REPO / 'build_files/extensions')!r})\n"
            f"extensions = {list(self.extensions)!r}\n"
            "html_theme = 'basic'\n"
            "master_doc = 'x'\n"
            "gettext_compact = False\n"
            "rst_epilog = '\\n.. |MANUAL_VERSION| replace:: See :doc:`x`.\\n'\n"
            f"locale_dirs = {[str(self.cfg.shard_root)]!r}\n" + self.extra_settings(), encoding='utf-8')
        self.record = self.config.for_language('vi')
        self.html = self.record.output_dir / 'y.html'
        self.parent = self.record.output_dir / 'x.html'
        self.index = self.record.output_dir / 'searchindex.js'
        self.doctree = self.record.doctree_dir / 'y.doctree'
        self.environment = self.record.doctree_dir / 'environment.pickle'
        self.receipt = receipt_path(self.cfg)
        self.compile()
        assert self.render(durable=False) == 0
        (self.config.build_root / MARKER).touch()
        self.compile()
        self.compiler = IncrementalCompiler(self.cfg)
        assert self.compiler.prime()
        seed = self.change('Nội dung ban đầu.')
        assert self.render() == 0
        assert seed.persist()

    def prepare_sources(self):
        """Hook for subclasses: change the sources and catalogue before the first build."""

    def extra_settings(self):
        """Hook for subclasses: lines appended to ``conf.py``."""
        return ''

    def change(self, value, *, msgid=None, fuzzy=False):
        """Set one message, compile incrementally (natively when the compiler declines) and return the job."""
        entry = self.catalog.get(msgid or self.msgid)
        entry.string = value
        if fuzzy:
            entry.flags.add('fuzzy')
        self.write()
        result = self.compiler.compile()
        if result is None:
            self.compile()
        return result

    def change_group(self, changes):
        """Set several messages in one save and compile them incrementally."""
        for identity, new_value in changes.items():
            self.catalog.get(identity).string = new_value
        self.write()
        result = self.compiler.compile()
        assert result is not None
        return result

    def render(self, mode=None, *, durable=True, with_ticket=True, status=0, before_ack=None):
        """Render natively (*mode* ``None``) or through the multi-lane worker in *mode*; check *status*."""
        env = build_commands.child_environment(self.config, 'vi')
        if durable:
            env[MIHR_DURABLE_RENDER] = '1'
        if mode is None:
            argv = build_commands.sphinx_build_argv(self.config, 'vi', jobs='1')
            argv[:1] = [sys.executable, '-m', 'sphinx']
        else:
            argv = [sys.executable, '-B', '-c', _WORKER, mode]

        def run(command, environment, *, check=False):
            process = subprocess.run(command, env=environment, capture_output=True, text=True)
            self.log = process.stdout + process.stderr
            assert process.returncode == status, self.log
            return process.returncode

        if with_ticket:
            return run_sphinx(self.config, 'vi', argv, env, run, require_complete=True, before_ack=before_ack)
        return run(argv, env)

    def artifacts(self):
        """The bytes of the page, its parent, the index, the doctree, the environment and the receipt."""
        return {path: path.read_bytes() for path in
                (self.html, self.parent, self.index, self.doctree, self.environment, self.receipt)}

    def base_table(self):
        """The occurrence table of ``y`` in the receipt's multi-document base."""
        base = json.loads(self.receipt.read_bytes())[FRAGMENT_BASE]
        return base[BaseKey.DOCUMENTS]['y'][BaseKey.PARAGRAPHS]

    def rendered_generation(self):
        """The generation the receipt records as rendered."""
        return json.loads(self.receipt.read_bytes())[FIELD]['rendered_generation']


def mihr_alone(locator):
    """Patch ``os.environ`` to ``BF_LIVEHTML_MIHR=1`` and *locator*, with every other MIHR switch removed."""
    switches = patch.dict(os.environ, {ENV_LIVEHTML_MIHR: '1', ENV_MIHR_MARKERS: locator})
    switches.start()
    for name in [name for name in os.environ if name.startswith(ENV_LIVEHTML_MIHR + '_') and name != ENV_MIHR_MARKERS]:
        del os.environ[name]
    return switches


def _start(state, locator):
    """Set *state* up under :func:`mihr_alone` with *locator* (the markers switch), yield it, then clean it up."""
    switches = mihr_alone(locator)
    try:
        state.setUp()
        yield state
    finally:
        state.doCleanups()
        switches.stop()


@pytest.fixture
def page(request, markers):
    """A seeded :class:`OneDocument` (or the class given with ``indirect``) for the locator *markers*."""
    yield from _start(getattr(request, 'param', OneDocument)(), markers)


def multi_timings(state):
    """The timings the multi lane logged for its last generation."""
    return next(json.loads(line.split('MIHR multi-document timings ', 1)[1])
                for line in state.log.splitlines() if line.startswith('MIHR multi-document timings '))


def render_natively_after_refusal(state, status):
    """The multi lane publishes nothing (worker *status*), then a native render completes the ticket.

    *status* is :data:`DECLINED` (the generation is outside MIHR before any
    work) or :data:`REFUSED` (an occurrence needs native processing: the
    worker raises, which the prewarmed renderer turns into native recovery).
    """
    prior = state.artifacts()
    pending = ticket(state.cfg)
    assert state.render('apply', status=status) == status
    if status == REFUSED:
        assert 'needs native processing in y' in state.log
    assert state.artifacts() == prior
    assert ticket(state.cfg) == pending
    assert state.render() == 0
    assert ticket(state.cfg).documents == ()


def assert_native_equal(state, prior, published):
    """Restore *prior* (outputs and pending receipt), render natively and compare with *published*.

    The page compares as bytes, the index as loaded data, the doctree by its
    ``pformat`` and its paragraphs' source positions; the environment fields
    a later incremental build reads compare as values.
    """
    for path, data in prior.items():
        path.write_bytes(data)
    assert state.render() == 0
    assert state.html.read_bytes() == published[state.html]
    assert js_index.loads(state.index.read_text()) == js_index.loads(published[state.index].decode())
    observed = pickle.loads(published[state.doctree])
    native = pickle.loads(state.doctree.read_bytes())
    assert observed.pformat() == native.pformat()
    for left, right in zip(observed.findall(nodes.paragraph), native.findall(nodes.paragraph), strict=True):
        assert (left.rawsource, left.source, left.line) == (right.rawsource, right.source, right.line)
        assert type(left.parent) is type(right.parent)
        assert left[0].parent is left
    observed_env = pickle.loads(published[state.environment])
    native_env = pickle.loads(state.environment.read_bytes())
    for field in ('dependencies', 'titles', 'toctree_includes', 'files_to_rebuild', 'domaindata'):
        value, expected = getattr(observed_env, field), getattr(native_env, field)
        if field == 'titles':
            value = {doc: title.pformat() for doc, title in value.items()}
            expected = {doc: title.pformat() for doc, title in expected.items()}
        elif field == 'domaindata':
            for data in (value, expected):
                for domain in ('c', 'cpp'):
                    data[domain]['root_symbol'] = data[domain]['root_symbol'].dump(0)
        assert value == expected, field


# ------------------------------------------------------------------ test_mihr_authoritative_native ports

class RepeatDocument(OneDocument):
    """The same page with the REPEAT extension (``repeatable_builder``) loaded."""

    __test__ = False
    extensions = ('i18n_shards', 'native_index_entries', 'repeatable_builder')


# The single lane ran its authoritative tests without and with REPEAT (AuthoritativeMIHRRepeatTests).
WITH_AND_WITHOUT_REPEAT = pytest.mark.parametrize('page', [OneDocument, RepeatDocument], indirect=True,
                                                  ids=['plain', 'repeat'])


@WITH_AND_WITHOUT_REPEAT
def test_direct_publication_equals_native_and_normal_incremental_reuses_state(page):
    """Port of ``test_direct_and_native_outputs_match_and_normal_incremental_reuses_state``."""
    replace = page.change('Nội dung mới với xylophon.')
    prior = page.artifacts()
    assert page.render('apply') == 0
    assert 'reading sources' not in page.log
    assert multi_timings(page)['document_count'] == 1
    assert ticket(page.cfg).documents == ()
    published = page.artifacts()
    assert published[page.parent] == prior[page.parent]
    assert replace.persist()
    assert page.render(with_ticket=False) == 0
    assert '0 added, 0 changed, 0 removed' in page.log
    assert page.html.read_bytes() == published[page.html]
    assert_native_equal(page, prior, published)
    assert page.source_before == {path.name: fixture.fingerprint(path) for path in page.src.glob('*.rst')}


def test_mihr_switch_alone_publishes_one_document_directly(page):
    """Review of C3c/C3d S1 (CP8 C3e): ``BF_LIVEHTML_MIHR=1`` with no other MIHR switch.

    The incremental compiler names the change's document, so the durable
    one-document render publishes directly. Before the fold it needed
    ``BF_LIVEHTML_MIHR_MULTIDOC``: without it the generation had no
    documents, declined (:data:`DECLINED`) and fell back to a cold native
    render on every save.
    """
    assert {name for name in os.environ if name.startswith(ENV_LIVEHTML_MIHR)} == {ENV_LIVEHTML_MIHR, ENV_MIHR_MARKERS}
    assert page.change('Nội dung chỉ với MIHR.') is not None
    rows = incremental_changes(json.loads(page.receipt.read_bytes()))
    assert [row[ChangeKey.DOCUMENTS] for row in rows] == [['y']]
    assert page.render('apply') == 0
    assert multi_timings(page)['document_count'] == 1
    assert ticket(page.cfg).documents == ()
    assert 'Nội dung chỉ với MIHR.' in page.html.read_text(encoding='utf-8')


@WITH_AND_WITHOUT_REPEAT
@pytest.mark.parametrize('point', ['exit-environment.pickle', 'exit-searchindex.js', 'exit-after'])
def test_direct_interruption_stays_pending_and_native_repairs_it(page, point):
    """Ports of the three interruption tests of the single lane.

    ``exit`` (environment), ``exit-index`` (search index) and ``exit-before-ack``
    (after every write): the ticket stays pending, every file not yet renamed
    keeps its version, and a native render completes the generation.
    """
    page.change('Nội dung sao lưu với xylophon.')
    pending = ticket(page.cfg)
    previous = page.artifacts()
    assert page.render(point, status=INTERRUPTED) == INTERRUPTED
    assert ticket(page.cfg) == pending
    assert 'Nội dung sao lưu với xylophon.' in page.html.read_text()
    unchanged = {'exit-environment.pickle': (page.environment,),
                 'exit-searchindex.js': (page.index, page.environment),
                 'exit-after': ()}[point]
    assert all(path.read_bytes() == previous[path] for path in unchanged)
    if point == 'exit-after':
        assert 'Nội dung sao lưu với xylophon.' in pickle.loads(page.doctree.read_bytes()).astext()
    assert page.render() == 0
    assert ticket(page.cfg).documents == ()
    assert 'Nội dung sao lưu với xylophon.' in pickle.loads(page.doctree.read_bytes()).astext()
    assert 'xylophon' in js_index.loads(page.index.read_text())['terms']


@WITH_AND_WITHOUT_REPEAT
def test_direct_edit_and_restore_matches_native_term_postings(page):
    """Port of ``test_subsequent_edit_and_restore_matches_native_term_postings``."""
    changed = page.change('Nội dung có từ xylophon.')
    assert page.render('apply') == 0
    assert changed.persist()
    restored = page.change('Nội dung ban đầu.')
    prior = page.artifacts()
    assert page.render('apply') == 0
    direct_html, direct_index = page.html.read_bytes(), page.index.read_bytes()
    # A word no page holds any more is removed, as in a clean build.
    assert 'xylophon' not in js_index.loads(direct_index.decode())['terms']
    old_env = pickle.loads(prior[page.environment])
    direct_env = pickle.loads(page.environment.read_bytes())
    assert old_env._search_index_mapping == direct_env._search_index_mapping
    assert restored.persist()
    for path, data in prior.items():
        path.write_bytes(data)
    assert page.render() == 0
    assert page.html.read_bytes() == direct_html
    assert page.index.read_bytes() == direct_index


@WITH_AND_WITHOUT_REPEAT
def test_a_document_without_a_multi_base_renders_natively_first(page):
    """Port of ``test_independent_paragraph_requires_its_own_native_baseline``.

    The multi lane keeps one occurrence table for the whole page, so an edit of
    another paragraph after a direct publication still publishes directly. A
    page without a multi-document base declines (``_declined``) and renders
    natively, which seeds the base for the next edit.
    """
    first = page.change('Nội dung đã được chỉnh sửa.')
    assert page.render('apply') == 0
    assert first.persist()
    second = page.change('Một đoạn nội dung khác.', msgid=page.other_msgid)
    assert page.render('apply') == 0
    assert second.persist()
    receipt = json.loads(page.receipt.read_bytes())
    del receipt[FRAGMENT_BASE]
    page.receipt.write_text(json.dumps(receipt), encoding='utf-8')
    third = page.change('Đoạn thứ hai đã thay đổi.', msgid=page.other_msgid)
    render_natively_after_refusal(page, DECLINED)
    assert third.persist()
    page.change('Đoạn thứ hai đổi lần nữa.', msgid=page.other_msgid)
    assert page.render('apply') == 0
    html = page.html.read_text()
    assert 'Nội dung đã được chỉnh sửa.' in html and 'Đoạn thứ hai đổi lần nữa.' in html


@WITH_AND_WITHOUT_REPEAT
@pytest.mark.parametrize('value, fuzzy, visible, refusal', [
    ('', False, 'An independent paragraph uses simple words.', {PARAGRAPH_TABLE: DECLINED, MARKERS: DECLINED}),
    ('*Nội dung mới* có định dạng.', False, '<em>Nội dung mới</em>', {PARAGRAPH_TABLE: REFUSED, MARKERS: None}),
    ('Nội dung đang chờ duyệt.', True, 'An independent paragraph uses simple words.',
     {PARAGRAPH_TABLE: DECLINED, MARKERS: DECLINED}),
], ids=['empty', 'structural', 'fuzzy'])
def test_empty_fuzzy_and_structural_translations(page, markers, value, fuzzy, visible, refusal):
    """Port of ``test_empty_fuzzy_and_structural_translations_use_native_rendering``.

    An empty or fuzzy translation always renders natively. Inline markup
    renders natively with the paragraph table and directly with the markers
    (CP-3 M2), with the native result either way.
    """
    result = page.change(value, fuzzy=fuzzy)
    if refusal[markers] is None:
        prior = page.artifacts()
        assert page.render('apply') == 0
        assert_native_equal(page, prior, page.artifacts())
    else:
        render_natively_after_refusal(page, refusal[markers])
    if result is not None:
        assert result.persist()
    assert visible in page.html.read_text()
    assert ticket(page.cfg).documents == ()


@WITH_AND_WITHOUT_REPEAT
def test_rst_edit_after_direct_publication_reuses_current_translation(page):
    """Port of the single-lane test of the same name."""
    changed = page.change('Nội dung hiện hành sau khi sửa.')
    assert page.render('apply') == 0
    assert changed.persist()
    with (page.src / 'y.rst').open('a', encoding='utf-8') as stream:
        stream.write('\nNew native RST content.\n')
    assert page.render(with_ticket=False) == 0
    assert 'reading sources' in page.log
    assert 'New native RST content.' in page.html.read_text()
    assert 'Nội dung hiện hành sau khi sửa.' in page.html.read_text()


@WITH_AND_WITHOUT_REPEAT
def test_newer_compilation_between_direct_publication_and_ack_stays_pending(page):
    """Port of the single-lane test of the same name."""
    page.change('Nội dung đã xuất bản trước.')
    previous = ticket(page.cfg)
    newer = []

    def compile_next():
        newer.append(page.change('Nội dung đã cập nhật lần nữa.'))

    with pytest.raises(ReconciliationError):
        page.render('apply', before_ack=compile_next)
    pending = ticket(page.cfg)
    assert pending.generation > previous.generation
    assert pending.documents == ('y',)
    assert 'Nội dung đã xuất bản trước.' in page.html.read_text()
    assert page.render() == 0
    assert newer[0].persist()
    assert ticket(page.cfg).documents == ()
    assert 'Nội dung đã cập nhật lần nữa.' in page.html.read_text()


@WITH_AND_WITHOUT_REPEAT
def test_modified_native_index_declines_before_any_page_is_published(page):
    """Port of ``test_modified_native_index_requires_fallback_before_html``."""
    page.change('Nội dung được xuất bản sau.')
    previous = page.html.read_bytes()
    page.index.write_text('unverified native index', encoding='utf-8')
    assert page.render('apply', status=DECLINED) == DECLINED
    assert page.html.read_bytes() == previous
    assert ticket(page.cfg).documents == ('y',)


@pytest.mark.parametrize('page', [RepeatDocument], indirect=True)
def test_a_publication_that_would_change_repeat_records_renders_natively(page):
    """Port of the REPEAT-only single-lane test: the refusal is an exception, then native recovery."""
    changed = page.change('Nội dung có REPEAT khác.')
    pending = ticket(page.cfg)
    previous = page.html.read_bytes()
    assert page.render('repeat-changed', status=REFUSED) == REFUSED
    assert 'Native REPEAT output has changed for' in page.log
    assert page.html.read_bytes() == previous
    assert ticket(page.cfg) == pending
    assert page.render() == 0
    assert changed.persist()
    assert 'Nội dung có REPEAT khác.' in page.html.read_text()


class LabelDocument(RepeatDocument):
    """The REPEAT page with a short label paragraph, translated without a reading hint at first."""

    __test__ = False
    extra_paragraphs = (('Bake Normals', 'Nướng Pháp Tuyến'),)


@pytest.mark.parametrize('page', [LabelDocument], indirect=True)
def test_a_translation_that_gains_a_reading_hint_publishes_as_native(page):
    """CP8 C4p-3: a new translation of a short label that gains a reading hint is published by MIHR.

    The retired MIHR gate (``gains_reading_hint``) refused it, because native
    Sphinx then marked such a label at doctree read and MIHR does not read.
    With the marking retired the published page, doctree, index and
    environment equal a native render (protection-off proofs: mutations.txt).
    """
    replace = page.change('Nướng Pháp Tuyến [Bake Normals]', msgid='Bake Normals')
    prior = page.artifacts()
    assert page.render('apply') == 0
    assert 'reading sources' not in page.log
    assert ticket(page.cfg).documents == ()
    published = page.artifacts()
    assert 'Nướng Pháp Tuyến [Bake Normals]' in published[page.html].decode('utf-8')
    assert replace.persist()
    assert_native_equal(page, prior, published)


# ------------------------------------------------------------------ test_mihr_fragment_native ports

def test_fragment_abort_after_page_publication_keeps_native_reconciliation_pending(page):
    """Port of ``test_process_exit_after_publication_keeps_native_reconciliation_pending``.

    The multi lane renames the page first: an exit before the doctree leaves
    the new page with the old doctree and environment, and the ticket pending;
    the native render then produces the same page.
    """
    old_doctree, old_environment = page.doctree.read_bytes(), page.environment.read_bytes()
    old_generation = page.rendered_generation()
    job = page.change('Nội dung cần phục hồi.')
    pending = ticket(page.cfg)
    assert page.render('exit-y.doctree', status=INTERRUPTED) == INTERRUPTED
    early_html = page.html.read_bytes()
    assert 'Nội dung cần phục hồi.'.encode() in early_html
    assert page.doctree.read_bytes() == old_doctree
    assert page.environment.read_bytes() == old_environment
    assert page.rendered_generation() == old_generation
    assert ticket(page.cfg) == pending
    assert page.render() == 0
    assert page.html.read_bytes() == early_html
    assert page.doctree.read_bytes() != old_doctree
    assert ticket(page.cfg).documents == ()
    assert page.rendered_generation() == job.generation


def test_fragment_inline_markup(page, markers):
    """Port of ``test_markup_uses_native_rendering``: native with the table, direct with the markers."""
    job = page.change('*Nội dung có định dạng.*')
    if markers == MARKERS:
        prior = page.artifacts()
        assert page.render('apply') == 0
        assert_native_equal(page, prior, page.artifacts())
    else:
        render_natively_after_refusal(page, REFUSED)
    assert '<em>Nội dung có định dạng.</em>' in page.html.read_text()
    assert page.rendered_generation() == job.generation
    assert ticket(page.cfg).documents == ()


class RepeatedParagraph(OneDocument):
    """Page ``y`` holds the edited message twice."""

    __test__ = False

    def prepare_sources(self):
        """Repeat the first paragraph at the end of ``y``."""
        with (self.src / 'y.rst').open('a', encoding='utf-8') as stream:
            stream.write(f'\n{self.msgid}\n')
        self.catalog.get(self.msgid).locations.append(('manual/y.rst', 10))


@pytest.mark.parametrize('page', [RepeatedParagraph], indirect=True)
def test_fragment_duplicate_paragraphs_publish_every_occurrence(page):
    """Port of ``test_duplicate_paragraphs_use_native_rendering``.

    The multi lane binds the complete occurrence set, so both paragraphs are
    published directly and equal the native page.
    """
    job = page.change('Nội dung lặp lại.')
    prior = page.artifacts()
    assert page.render('apply') == 0
    assert multi_timings(page)['fragment_count'] == 2
    published = page.artifacts()
    assert page.html.read_text().count('Nội dung lặp lại.') == 2
    assert page.rendered_generation() == job.generation
    assert_native_equal(page, prior, published)


class ResolvedClassAndRawHtml(OneDocument):
    """A ``doctree-resolved`` listener adds a class to the paragraph and raw HTML holding the seeded text."""

    __test__ = False

    def extra_settings(self):
        """Decorate the first paragraph of ``y`` after Sphinx resolves it."""
        return (
            'def setup(app):\n'
            '    def decorate_resolved_paragraph(app, doctree, docname):\n'
            '        if docname != "y":\n'
            '            return\n'
            '        from docutils import nodes\n'
            '        paragraph = next(node for node in doctree.findall(nodes.paragraph)\n'
            f'                         if node.rawsource == {self.msgid!r})\n'
            '        paragraph["classes"].append("resolved-translation")\n'
            '        aside = "<aside><p>Nội dung ban đầu.</p>\\n</aside>"\n'
            '        parent = paragraph.parent\n'
            '        parent.insert(parent.index(paragraph) + 1, nodes.raw("", aside, format="html"))\n'
            '    app.connect("doctree-resolved", decorate_resolved_paragraph)\n'
        )


@pytest.mark.parametrize('page', [ResolvedClassAndRawHtml], indirect=True)
def test_fragment_resolved_class_and_matching_raw_html_render_natively(page):
    """Port of ``test_resolved_class_and_matching_raw_html_cannot_seed_a_fragment``.

    An unknown ``doctree-resolved`` listener makes MIHR unsupported for the
    project, so the edit declines and the native page keeps the class and the
    raw HTML exactly as Sphinx writes them.
    """
    html = page.html.read_text(encoding='utf-8')
    assert '<p class="resolved-translation">Nội dung ban đầu.</p>' in html
    assert html.count('<p>Nội dung ban đầu.</p>\n') == 1
    job = page.change('Nội dung mới.')
    render_natively_after_refusal(page, DECLINED)
    assert page.rendered_generation() == job.generation
    html = page.html.read_text(encoding='utf-8')
    assert '<p class="resolved-translation">Nội dung mới.</p>' in html
    assert '<aside><p>Nội dung ban đầu.</p>\n</aside>' in html


class TitleAndParagraph(OneDocument):
    """The title of ``y`` and its first paragraph are one message."""

    __test__ = False

    def prepare_sources(self):
        """Make the title of ``y`` the first paragraph's message."""
        source = self.src / 'y.rst'
        body = source.read_text(encoding='utf-8').split('\n', 3)[3]
        source.write_text(f'{self.msgid}\n{"=" * len(self.msgid)}\n{body}', encoding='utf-8')
        self.catalog.get(self.msgid).locations.insert(0, ('manual/y.rst', 1))


@pytest.mark.parametrize('page', [TitleAndParagraph], indirect=True)
def test_fragment_same_msgid_in_title_and_paragraph_renders_natively(page, markers):
    """Port of ``test_same_msgid_in_title_and_paragraph_uses_native_rendering``.

    The shared-message case: one occurrence is a title, so the native render
    leaves the message out of the occurrence table. The paragraph table then
    declines; the markers bind the page on demand and refuse the title. The
    edit renders natively with either locator.
    """
    assert page.msgid not in page.base_table()
    job = page.change('Nội dung mới.')
    render_natively_after_refusal(page, {PARAGRAPH_TABLE: DECLINED, MARKERS: REFUSED}[markers])
    assert page.rendered_generation() == job.generation
    html = page.html.read_text(encoding='utf-8')
    assert '<h1>Nội dung mới.' in html
    assert '<p>Nội dung mới.</p>' in html


def test_fragment_changed_rst_renders_natively(page):
    """Port of ``test_changed_rst_uses_native_rendering``."""
    job = page.change('Nội dung mới.')
    with (page.src / 'y.rst').open('a', encoding='utf-8') as source:
        source.write('\nNew source paragraph.\n')
    render_natively_after_refusal(page, DECLINED)
    assert page.rendered_generation() == job.generation
    html = page.html.read_text(encoding='utf-8')
    assert 'Nội dung mới.' in html and 'New source paragraph.' in html


def test_fragment_unverified_html_renders_natively(page):
    """Port of ``test_unverified_html_uses_native_rendering``."""
    job = page.change('Nội dung mới.')
    html = page.html.read_bytes()
    page.html.write_bytes(html.replace(b'</body>', b'<!-- external edit -->\n</body>'))
    assert page.html.read_bytes() != html
    render_natively_after_refusal(page, DECLINED)
    assert page.rendered_generation() == job.generation
    html = page.html.read_text(encoding='utf-8')
    assert 'Nội dung mới.' in html and 'external edit' not in html


# ------------------------------------------------------------------ test_mihr_grouped_native ports

class GroupDocument(OneDocument):
    """Page ``y`` with fifty more independent paragraphs."""

    __test__ = False
    extra_paragraphs = tuple((f'This independent paragraph has sequence number {i}.',
                              f'Đây là nội dung riêng mang số thứ tự {i}.') for i in range(50))


@pytest.mark.parametrize('page', [GroupDocument], indirect=True)
@pytest.mark.parametrize('count', [2, 5, 50])
def test_group_edits_match_independent_native_state(page, count):
    """Port of ``test_grouped_edits_match_independent_native_state`` (one document, *count* messages)."""
    identities = [identity for identity, _ in page.extra_paragraphs]
    selection = (identities[::2] + identities[1::2])[:count]
    original_values = {identity: page.catalog.get(identity).string for identity in selection}
    changes = {identity: f'Nội dung mới có dấu và thêm từ xylophon số {index}.'
               for index, identity in enumerate(selection)}
    previous_page = page.html.read_bytes()
    previous_table = page.base_table()
    assert set(identities) <= previous_table.keys()
    update = page.change_group(changes)
    prior = page.artifacts()

    assert page.render('apply') == 0
    published = page.artifacts()
    updated = page.base_table()
    # Outside the changed rows the page keeps every byte: replace each changed
    # row by one marker in the old and the new page and compare.
    outside = []
    for body, table in ((previous_page, previous_table), (published[page.html], updated)):
        for start, end in sorted((tuple(table[identity][0][3:]) for identity in selection), reverse=True):
            body = body[:start] + b'<p>CHANGED</p>' + body[end:]
        outside.append(body)
    assert outside[0] == outside[1]
    assert published[page.parent] == prior[page.parent]
    timings = multi_timings(page)
    assert timings['fragment_count'] == timings['node_update_count'] == count
    assert timings['environment_serialization_count'] == timings['html_publication_count'] == 1
    assert timings['doctree_write_count'] == timings['native_index_update_count'] == 1
    assert ticket(page.cfg).documents == ()
    assert update.persist()
    assert_native_equal(page, prior, published)
    page.change_group(original_values)
    assert page.render('apply') == 0
    assert page.html.read_bytes() == previous_page


@pytest.mark.parametrize('page', [GroupDocument], indirect=True)
def test_group_duplicate_new_text_and_shifted_untouched_span_survive(page):
    """Port of ``test_duplicate_new_text_and_shifted_untouched_span_survive``."""
    early, later, untouched = [message for message, _ in page.extra_paragraphs[:3]]
    old_untouched_offset = page.base_table()[untouched][0][3]
    duplicate = 'Câu văn đã chỉnh với nhiều dấu tiếng Việt.'
    first = page.change_group({early: duplicate, later: duplicate})
    assert page.render('apply') == 0
    assert first.persist()
    assert page.base_table()[untouched][0][3] != old_untouched_offset
    assert page.html.read_text().count(duplicate) == 2

    second = page.change_group({early: 'This is considerably shorter.', untouched: 'Đoạn tiếp theo đã đổi.'})
    assert page.render('apply') == 0
    assert second.persist()
    assert page.html.read_text().count(duplicate) == 1
    assert 'Đoạn tiếp theo đã đổi.' in page.html.read_text()
    prior = page.artifacts()
    assert page.render(with_ticket=False) == 0
    assert '0 added, 0 changed, 0 removed' in page.log
    assert page.html.read_bytes() == prior[page.html]


def test_group_with_one_structural_member(page, markers):
    """Port of ``test_one_structural_member_requires_native_for_whole_group``.

    With the paragraph table the whole group renders natively and nothing is
    published first; the markers publish both members directly (CP-3 M2).
    """
    group = {page.msgid: 'Đây là nội dung đã sửa.', page.other_msgid: '*Định dạng* này cần được bảo toàn.'}
    page.change_group(group)
    if markers == MARKERS:
        prior = page.artifacts()
        assert page.render('apply') == 0
        assert_native_equal(page, prior, page.artifacts())
    else:
        render_natively_after_refusal(page, REFUSED)
    assert 'Đây là nội dung đã sửa.' in page.html.read_text()
    assert '<em>Định dạng</em>' in page.html.read_text()
    assert ticket(page.cfg).documents == ()


@pytest.mark.parametrize('point', ['exit-y.html', 'exit-searchindex.js', 'exit-y.doctree',
                                   'exit-environment.pickle', 'exit-after'])
def test_group_interruption_keeps_whole_generation_pending(page, point):
    """Port of ``test_grouped_interruption_keeps_whole_generation_pending`` (the five exit points)."""
    changes = {page.msgid: 'Một nội dung cập nhật với xylophon.', page.other_msgid: 'Hai đoạn đã cập nhật cùng nhau.'}
    page.change_group(changes)
    old_html = page.html.read_bytes()
    pending = ticket(page.cfg)
    assert page.render(point, status=INTERRUPTED) == INTERRUPTED
    assert ticket(page.cfg) == pending
    if point == 'exit-y.html':
        assert page.html.read_bytes() == old_html
    else:
        assert all(value in page.html.read_text() for value in changes.values())
    assert page.render() == 0
    assert all(value in page.html.read_text() for value in changes.values())
    assert ticket(page.cfg).documents == ()


def test_newer_group_supersedes_published_group_before_acknowledgement(page):
    """Port of the single-lane test of the same name."""
    page.change_group({page.msgid: 'Bản chỉnh sửa trước.', page.other_msgid: 'Đoạn khác đã đổi.'})
    previous = ticket(page.cfg)
    latest = {page.msgid: 'Bản cập nhật hiện hành.', page.other_msgid: 'Đoạn thứ hai hiện hành.'}

    def next_save():
        page.change_group(latest)

    with pytest.raises(ReconciliationError):
        page.render('apply', before_ack=next_save)
    pending = ticket(page.cfg)
    assert pending.generation > previous.generation
    assert pending.documents == ('y',)
    assert page.render() == 0
    assert all(value in page.html.read_text() for value in latest.values())
    assert ticket(page.cfg).documents == ()
