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
EXTRA = (f'- {LIST}\n- Another item.\n\n:Field: {FIELD}\n\n'
         f'=====  =====================\nKey    {CELL}\n=====  =====================\n')


class StructureWorkspace(NativeWorkspace):
    __test__ = False
    EXTRA = {'z': (EXTRA, {LIST: 'Mục danh sách.', FIELD: 'Nội dung trường.', CELL: 'Ô bảng.'})}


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


def test_list_item_field_body_and_table_cell_edits_match_native(workspace):
    updates = {LIST: 'Mục danh sách đã sửa.', FIELD: 'Nội dung trường đã sửa.',
               CELL: 'Ô bảng đã sửa.', DISTINCT[1]: 'Đoạn thứ hai đã sửa.'}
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
