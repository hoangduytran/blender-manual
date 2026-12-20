"""CP-3 M2: the marker path for list items, field bodies and table cells, against native Sphinx."""

import os
import pickle
from unittest.mock import patch

import pytest

from common.constants import ENV_LIVEHTML_MIHR
from translations.pending_invalidations import ticket
from test_mihr_multidoc_native import DISTINCT, INCLUDED, SHARED, NativeWorkspace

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
    with patch.dict(os.environ, {ENV_LIVEHTML_MIHR: '1'}):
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
    from translations.compiler_keys import ReceiptField

    first = workspace.change({DISTINCT[2]: 'Đây là văn bản riêng cho trang ba.'})
    workspace.render()                       # native: the pool is that page alone
    assert first.persist()
    pool = set(json.loads(workspace.receipt.read_bytes())[ReceiptField.MIHR_FRAGMENT_BASE]['documents'])
    assert 'z' not in pool, pool
    updates = {LIST: 'Mục danh sách lần đầu sửa.', INLINE: 'Từ *mới*, ``mã``, :kbd:`Ctrl-A`, :doc:`y` '
               'và `liên kết <https://example.org>`__.'}
    compiled = workspace.change(updates)
    workspace.render('apply')
    after = workspace.artifacts()
    assert 'MIHR multi-document timings ' in workspace.log, workspace.log
    assert 'native recovery' not in workspace.log, workspace.log
    assert 'z' in json.loads(workspace.receipt.read_bytes())[ReceiptField.MIHR_FRAGMENT_BASE]['documents']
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


def _paragraph_table_receipt(workspace):
    """Rewrite the receipt's occurrence tables to what the retired paragraph table bound (C3f upgrade).

    Receipts written before CP8 C3f by the paragraph table hold, in the same
    row format, only the standalone plain ``<p>`` paragraphs, each range
    ending after the newline the writer puts after ``</p>``; list items,
    fields, cells, captions, terms and inline markup were never bound.
    Returns the identities kept for page ``z``.
    """
    import json
    from translations.mihr_keys import BaseKey
    from translations.compiler_keys import ReceiptField

    receipt = json.loads(workspace.receipt.read_bytes())
    kept = {}
    for doc, entry in receipt[ReceiptField.MIHR_FRAGMENT_BASE][BaseKey.DOCUMENTS].items():
        page = (workspace.record.output_dir / f'{doc}.html').read_bytes()
        table = entry[BaseKey.PARAGRAPHS]
        entry[BaseKey.PARAGRAPHS] = kept[doc] = {
            identity: [[*row[:4], row[4] + 1] for row in rows] for identity, rows in table.items()
            if identity in (*DISTINCT, SHARED, INCLUDED)
            and all(page[row[3]:row[4] + 1] == f'<p>{row[2]}</p>\n'.encode() for row in rows)}
    workspace.receipt.write_text(json.dumps(receipt), encoding='utf-8')
    return set(kept['z'])


def test_a_paragraph_table_receipt_upgrades_to_markers_and_matches_native(workspace):
    """CP8 C3f: a receipt bound by the retired paragraph table is used as is, and the rest bound on demand.

    The old table's rows (a plain ``<p>`` and its newline) are a marker row of
    the same element. A save of an old-table message publishes directly; a
    save of a message the old table never bound (a list item) binds the page
    on demand. Both equal an independent native render; no pin or receipt is
    deleted, and no native fallback is needed.
    """
    import json
    from translations.mihr_keys import BaseKey
    from translations.compiler_keys import ReceiptField

    assert _paragraph_table_receipt(workspace) == {DISTINCT[1], SHARED, INCLUDED}
    updates = {DISTINCT[1]: 'Đoạn thứ hai sau khi nâng cấp.', LIST: 'Mục danh sách sau khi nâng cấp.'}
    compiled = workspace.change(updates)
    workspace.render('apply')
    after = workspace.artifacts()
    assert 'MIHR multi-document timings ' in workspace.log, workspace.log
    assert 'native recovery' not in workspace.log, workspace.log
    table = json.loads(workspace.receipt.read_bytes())[ReceiptField.MIHR_FRAGMENT_BASE][BaseKey.DOCUMENTS]['z'][BaseKey.PARAGRAPHS]
    assert {DISTINCT[1], LIST} <= table.keys()      # rebound by markers, wider than the old table
    assert compiled.persist()
    for path in (workspace.record.output_dir / 'z.html', workspace.record.doctree_dir / 'z.doctree'):
        path.unlink()
    workspace.render(with_ticket=False)
    native = workspace.artifacts()
    assert native[workspace.record.output_dir / 'z.html'] == after[workspace.record.output_dir / 'z.html']
    left = pickle.loads(native[workspace.record.doctree_dir / 'z.doctree'])
    right = pickle.loads(after[workspace.record.doctree_dir / 'z.doctree'])
    assert left.pformat() == right.pformat()


def test_a_paragraph_table_receipt_serves_an_old_table_message_directly(workspace):
    """CP8 C3f: a save that changes only messages the old table bound uses its rows without rebinding."""
    import json
    from translations.mihr_keys import BaseKey
    from translations.compiler_keys import ReceiptField

    _paragraph_table_receipt(workspace)
    value = 'Chỉ đoạn thứ hai được sửa.'
    compiled = workspace.change({DISTINCT[1]: value})
    workspace.render('apply')
    after = workspace.artifacts()
    assert 'MIHR multi-document timings ' in workspace.log, workspace.log
    # The old row was spliced in place (its range still ends after the newline), not rebound.
    row, = json.loads(workspace.receipt.read_bytes())[ReceiptField.MIHR_FRAGMENT_BASE][BaseKey.DOCUMENTS]['z'][BaseKey.PARAGRAPHS][
        DISTINCT[1]]
    page = after[workspace.record.output_dir / 'z.html']
    assert page[row[3]:row[4]] == f'<p>{value}</p>\n'.encode()
    assert compiled.persist()
    for path in (workspace.record.output_dir / 'z.html', workspace.record.doctree_dir / 'z.doctree'):
        path.unlink()
    workspace.render(with_ticket=False)
    native = workspace.artifacts()
    assert native[workspace.record.output_dir / 'z.html'] == after[workspace.record.output_dir / 'z.html']


def _authority_case(body):
    """``_marker_fragments`` on a two-paragraph page whose first paragraph's message changes.

    ``marked_elements`` is replaced by a render that returns the new element and *body*: the
    rendered body of the whole new doctree, as Sphinx would write it.
    """
    from types import SimpleNamespace

    from docutils import nodes
    from translations import mihr_multi_occurrences as occurrences

    old, other = '<p>Old text.</p>\n', '<p>Other text.</p>\n'
    page = f'<html><body>{old}{other}</body></html>'.encode()
    start = page.index(old.encode())
    table = {'Old text.': [['page.rst', 1, 'Old text.', start, start + len(old)]]}
    changes = {'Old text.': ('Old text.', 'New text.')}
    patches = {'Old text.': nodes.paragraph(text='New text.')}
    app = SimpleNamespace(config=SimpleNamespace(language='vi'))
    rendered = (body, {'Old text.': ['<p>New text.</p>']})
    with patch.object(occurrences, 'marked_elements', return_value=rendered):
        return occurrences._marker_fragments(app, 'page', '/src', {}, table, changes, patches, page)


def test_the_spliced_page_must_contain_the_body_sphinx_writes(capsys):
    """The last gate of the marker path (C3f review SF3): every other check passes here.

    The new element is located and differs from the old one, the bound row is
    the page's element and the splice is in bounds, but the new doctree's body
    also changed outside the marked element (as a numbering or toctree change
    would). Splicing the element alone would publish a page that is not the
    page Sphinx writes, so the save must be refused and rendered natively.
    """
    assert _authority_case('<p>New text.</p>\n<p>Other text.</p>\n') is not None   # the control
    capsys.readouterr()
    assert _authority_case('<p>New text.</p>\n<p>Other text, renumbered.</p>\n') is None
    assert 'the spliced page is not the body Sphinx writes' in capsys.readouterr().out
