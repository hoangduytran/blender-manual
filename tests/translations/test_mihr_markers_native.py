"""CP-3 M2: the marker path for list items, field bodies and table cells, against native Sphinx."""

import os
import pickle
from unittest.mock import patch

import pytest

from common.constants import (
    ENV_LIVEHTML_MIHR, ENV_MIHR_AUTHORITATIVE, ENV_MIHR_FRAGMENT, ENV_MIHR_GROUPED, ENV_MIHR_MARKERS,
    ENV_MIHR_MULTIDOC,
)
from translations.pending_invalidations import ticket
from test_mihr_multidoc_native import DISTINCT, NativeWorkspace

LIST, FIELD, CELL = 'A list item message.', 'A field body message.', 'A table cell message.'
CAPTION, LABELLED = 'An unlabelled figure caption.', 'A labelled figure caption.'
TERM, GLOSSARY = 'A definition term', 'A glossary term'
INLINE = 'An *emphasised* word, ``code``, :kbd:`Ctrl-A`, :doc:`y` and `a link <https://example.org>`__.'
NAMED = 'A `named link <https://example.org>`_ here.'
INDEXED = 'An :index:`indexed` word.'
WITH_LEGEND, LEGEND = 'A caption with a legend.', 'The legend of that figure.'
EXTRA = (f'- {LIST}\n- Another item.\n\n:Field: {FIELD}\n\n'
         f'=====  =====================\nKey    {CELL}\n=====  =====================\n\n'
         f'.. figure:: image.png\n\n   {CAPTION}\n\n'
         f'.. _labelled-figure:\n\n.. figure:: image.png\n\n   {LABELLED}\n\n'
         f'{TERM}\n   Its definition.\n\n'
         f'.. glossary::\n\n   {GLOSSARY}\n      Its meaning.\n\n'
         f'{INLINE}\n\n{NAMED}\n\n{INDEXED}\n\n'
         f'.. figure:: image.png\n\n   {WITH_LEGEND}\n\n   {LEGEND}\n')


class StructureWorkspace(NativeWorkspace):
    __test__ = False
    def extra_files(self):
        # A one-pixel PNG: a missing image would make the page native-only.
        (self.src / 'image.png').write_bytes(bytes.fromhex(
            '89504e470d0a1a0a0000000d4948445200000001000000010806000000'
            '1f15c4890000000d49444154789c6360000002000001e221bc330000000049454e44ae426082'))

    EXTRA = {'z': (EXTRA, {LIST: 'Mục danh sách.', FIELD: 'Nội dung trường.', CELL: 'Ô bảng.',
                  CAPTION: 'Chú thích hình.', LABELLED: 'Chú thích có nhãn.',
                  TERM: 'Thuật ngữ', GLOSSARY: 'Thuật ngữ chú giải',
                  INLINE: 'Một từ *nhấn mạnh*, ``mã``, :kbd:`Ctrl-A`, :doc:`y` và `liên kết <https://example.org>`__.',
                  NAMED: 'Một `liên kết có tên <https://example.org>`_ ở đây.',
                  INDEXED: 'Một từ :index:`chỉ mục`.',
                  WITH_LEGEND: 'Chú thích có chú giải.', LEGEND: 'Chú giải của hình đó.'})}


@pytest.fixture
def workspace():
    state = StructureWorkspace()
    flags = (ENV_LIVEHTML_MIHR, ENV_MIHR_AUTHORITATIVE, ENV_MIHR_FRAGMENT, ENV_MIHR_GROUPED,
             ENV_MIHR_MULTIDOC, ENV_MIHR_MARKERS)
    with patch.dict(os.environ, {flag: '1' for flag in flags}):
        try:
            state.setUp()
            yield state
        finally:
            state.doCleanups()


def test_list_item_field_body_table_cell_caption_and_term_edits_match_native(workspace):
    updates = {LIST: 'Mục danh sách đã sửa.', FIELD: 'Nội dung trường đã sửa.',
               CELL: 'Ô bảng đã sửa.', CAPTION: 'Chú thích hình đã sửa.',
               TERM: 'Thuật ngữ đã sửa', DISTINCT[1]: 'Đoạn thứ hai đã sửa.'}
    compiled = workspace.change(updates)
    assert ticket(workspace.cfg).documents == ('z',)
    workspace.render('apply')
    after = workspace.artifacts()
    assert 'MIHR multi-document timings ' in workspace.log, workspace.log
    assert 'native recovery' not in workspace.log, workspace.log
    page = after[workspace.record.output_dir / 'z.html'].decode()
    assert all(value in page for value in updates.values())
    assert 'data-mihr-id' not in page
    assert ticket(workspace.cfg).documents == ()
    assert compiled.persist()
    # An independent native render of the same inputs gives the same bytes.
    for path in (workspace.record.output_dir / 'z.html', workspace.record.doctree_dir / 'z.doctree'):
        path.unlink()
    workspace.render(with_ticket=False)
    native = workspace.artifacts()
    assert native[workspace.record.output_dir / 'z.html'] == after[workspace.record.output_dir / 'z.html']
    left = pickle.loads(native[workspace.record.doctree_dir / 'z.doctree'])
    right = pickle.loads(after[workspace.record.doctree_dir / 'z.doctree'])
    assert left.pformat() == right.pformat()


@pytest.mark.parametrize('message', [LABELLED, GLOSSARY])
def test_a_referenceable_caption_or_term_stays_native(workspace, message):
    """A labelled caption or a glossary term can show on other pages, so the marker path refuses it."""
    workspace.change({message: 'Đã sửa.'})
    workspace.render('apply', status=1)
    assert 'At least one occurrence needs native processing in z' in workspace.log, workspace.log


def test_inline_markup_and_references_match_native(workspace):
    """CP-3 M3: Sphinx parses the msgstr, references are resolved by Sphinx at write."""
    after = 'Từ *đã sửa*, ``mã mới``, :kbd:`Ctrl-B`, :doc:`y` và `liên kết <https://example.org/x>`__.'
    compiled = workspace.change({INLINE: after})
    workspace.render('apply')
    applied = workspace.artifacts()
    assert 'MIHR multi-document timings ' in workspace.log, workspace.log
    page = applied[workspace.record.output_dir / 'z.html'].decode()
    assert 'đã sửa' in page and 'https://example.org/x' in page and 'href="y.html"' in page
    assert compiled.persist()
    for path in (workspace.record.output_dir / 'z.html', workspace.record.doctree_dir / 'z.doctree'):
        path.unlink()
    workspace.render(with_ticket=False)
    native = workspace.artifacts()
    assert native[workspace.record.output_dir / 'z.html'] == applied[workspace.record.output_dir / 'z.html']
    left = pickle.loads(native[workspace.record.doctree_dir / 'z.doctree'])
    right = pickle.loads(applied[workspace.record.doctree_dir / 'z.doctree'])
    assert left.pformat() == right.pformat()
    # CP-4: search terms come from the marker render's resolved tree.
    index = workspace.record.output_dir / 'searchindex.js'
    assert native[index] == applied[index]


@pytest.mark.parametrize('message, value', [
    (NAMED, 'Một `tên khác <https://example.org>`_ ở đây.'),
    (INDEXED, 'Một từ :index:`mục khác`.'),
    (INLINE, 'Thiếu tham chiếu *đã sửa*, ``mã``, :kbd:`Ctrl-A` và `liên kết <https://example.org>`__.'),
])
def test_names_index_entries_and_changed_references_stay_native(workspace, message, value):
    workspace.change({message: value})
    workspace.render('apply', status=1)
    assert 'needs native processing in z' in workspace.log, workspace.log


def test_a_page_outside_the_pool_is_bound_on_demand_and_matches_native(workspace):
    """CP-4: after a native render binds only one page, another page's first save goes live."""
    import json
    from translations.pending_invalidations import FRAGMENT_BASE

    first = workspace.change({DISTINCT[2]: 'Đây là văn bản riêng cho trang ba.'})
    workspace.render()                       # native: the pool is that page alone
    assert first.persist()
    pool = set(json.loads(workspace.receipt.read_bytes())[FRAGMENT_BASE]['documents'])
    assert 'z' not in pool, pool
    updates = {LIST: 'Mục danh sách lần đầu sửa.', INLINE: 'Từ *mới*, ``mã``, :kbd:`Ctrl-A`, :doc:`y` '
               'và `liên kết <https://example.org>`__.'}
    compiled = workspace.change(updates)
    workspace.render('apply')
    after = workspace.artifacts()
    assert 'MIHR multi-document timings ' in workspace.log, workspace.log
    assert 'native recovery' not in workspace.log, workspace.log
    assert 'z' in json.loads(workspace.receipt.read_bytes())[FRAGMENT_BASE]['documents']
    assert compiled.persist()
    for path in (workspace.record.output_dir / 'z.html', workspace.record.doctree_dir / 'z.doctree'):
        path.unlink()
    workspace.render(with_ticket=False)
    native = workspace.artifacts()
    assert native[workspace.record.output_dir / 'z.html'] == after[workspace.record.output_dir / 'z.html']
    left = pickle.loads(native[workspace.record.doctree_dir / 'z.doctree'])
    right = pickle.loads(after[workspace.record.doctree_dir / 'z.doctree'])
    assert left.pformat() == right.pformat()


def test_on_demand_binding_refuses_a_page_that_is_not_sphinxs_render(workspace):
    """A published page that differs from Sphinx's render of the current state is never bound."""
    first = workspace.change({DISTINCT[2]: 'Đây là văn bản riêng cho trang ba.'})
    workspace.render()
    assert first.persist()
    page = workspace.record.output_dir / 'z.html'
    page.write_bytes(page.read_bytes().replace('Mục danh sách.'.encode(), 'Mục danh sách bị đổi tay.'.encode()))
    workspace.change({LIST: 'Mục danh sách lần đầu sửa.'})
    workspace.render('apply', status=84)
    assert 'MIHR multi-document timings ' not in workspace.log


def test_a_legend_is_live_and_its_enclosing_caption_stays_native(workspace):
    """Sphinx writes a legend inside the caption's <figcaption>: the inner element is bound, the outer is not."""
    compiled = workspace.change({LEGEND: 'Chú giải đã sửa.'})
    workspace.render('apply')
    assert 'MIHR multi-document timings ' in workspace.log, workspace.log
    after = workspace.artifacts()
    assert compiled.persist()
    for path in (workspace.record.output_dir / 'z.html', workspace.record.doctree_dir / 'z.doctree'):
        path.unlink()
    workspace.render(with_ticket=False)
    assert workspace.artifacts()[workspace.record.output_dir / 'z.html'] == after[workspace.record.output_dir / 'z.html']
    workspace.change({WITH_LEGEND: 'Chú thích đã sửa.'})
    workspace.render('apply', status=84)          # never bound: native renders it
    assert 'MIHR multi-document timings ' not in workspace.log
