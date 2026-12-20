"""Per-document native fallback (decision 3): one refused page does not make the others native.

MIHR publishes the eligible pages behind the served view and acknowledges
them; native Sphinx renders only the refused pages; the serving process
shows the whole generation at once. The result must equal a native render
of the same catalogue.
"""

from pathlib import Path
import pickle
from tempfile import TemporaryDirectory

import pytest

from common.constants import ENV_SERVING_SOCKET
from livehtml.serving import ServingState, serving_control
from search.index_builder import _strip_tones, write_index
from search.searchable_record import SearchableRecord
from translations import mihr_multi_render
from translations.pending_invalidations import ticket
from translations.render_acknowledgement import PARTIAL_RENDER_STATUS

from test_mihr_multidoc_native import DISTINCT, workspace  # noqa: F401  (fixtures)

# z's new translation gains a document-wide named target: refused on every MIHR path.
UPDATES = {DISTINCT[0]: 'Một cập nhật an toàn.',
           DISTINCT[1]: '`Liên kết có tên <https://example.org>`_ cần được giữ.'}


BEFORE = {key: f'Đoạn văn nền ban đầu số {i}.' for i, key in enumerate(DISTINCT)}
PAGES = dict(zip(('y', 'z'), DISTINCT[:2], strict=True))


def store_records(workspace, values):
    """The resident Find index the serving process loads (one record per changed message)."""
    records = [SearchableRecord(key, values[key], _strip_tones(key), _strip_tones(values[key]),
                                [(f'manual/{doc}.rst', 4)], [f'/vi/{doc}.html'], [doc],
                                msgctxt=None, semantic_key=key)
               for doc, key in PAGES.items()]
    write_index(records, workspace.record.output_dir / 'searchindex.pkl.gz')


@pytest.fixture
def served(workspace, monkeypatch):  # noqa: F811  (fixture)
    """The workspace behind a serving process (per-document fallback is always on)."""
    store_records(workspace, BEFORE)
    state = ServingState(workspace.config.build_root, {'vi': workspace.record.output_dir})
    with TemporaryDirectory(prefix='test-serving-', dir='/tmp') as owner:
        endpoint = str(Path(owner) / 'control')
        with serving_control(endpoint, state):
            monkeypatch.setenv(ENV_SERVING_SOCKET, endpoint)
            yield workspace, state


def _page(state, workspace, doc):
    return state.page('vi', workspace.record.output_dir / f'{doc}.html')[2]


def test_eligible_pages_wait_behind_the_view_until_native_renders_the_refused_one(served):
    workspace, state = served
    compiled = workspace.change(UPDATES)
    assert ticket(workspace.cfg).documents == ('y', 'z')
    original = workspace.artifacts()
    state.prepare('vi', compiled.token[:3], compiled.changes)

    workspace.render('apply', status=PARTIAL_RENDER_STATUS)
    assert 'eligible=["y"]' in workspace.log and 'needs native processing in z' in workspace.log
    assert ticket(workspace.cfg).documents == ('z',)
    out = workspace.record.output_dir
    assert UPDATES[DISTINCT[0]].encode() in (out / 'y.html').read_bytes()
    assert (out / 'z.html').read_bytes() == original[out / 'z.html']
    # Nothing of the generation is visible yet.
    assert _page(state, workspace, 'y') == original[out / 'y.html']

    workspace.render()
    assert '0 added, 1 changed, 0 removed' in workspace.log  # native Sphinx read only z
    assert not ticket(workspace.cfg).documents
    assert compiled.persist()
    store_records(workspace, {**BEFORE, **UPDATES})
    state.native_commit('vi')
    assert UPDATES[DISTINCT[0]].encode() in _page(state, workspace, 'y')
    assert _page(state, workspace, 'z') == (out / 'z.html').read_bytes() != original[out / 'z.html']

    partitioned = workspace.artifacts()
    for path, data in original.items():
        path.write_bytes(data)
    workspace.render()
    for path, data in partitioned.items():
        if path.suffix == '.html':
            assert path.read_bytes() == data, path.name
        elif path.suffix == '.doctree':
            assert pickle.loads(path.read_bytes()).pformat() == pickle.loads(data).pformat(), path.name


def test_a_served_mihr_generation_builds_and_offers_live_dom_patches(served, monkeypatch):
    """CP8 C5c: live DOM updates are part of MIHR, with no switch of their own. Every page MIHR publishes to a
    serving process gets its browser patch built (the render's phase profile names the step), and the commit
    carries the patches field (empty here: the fixture's basic theme has no Furo article, so no paragraph patch
    is proven; ``tests/search/test_serving_generation.py`` checks patches against real pages)."""
    from common.constants import ENV_MIHR_PROFILE
    workspace, state = served
    offered = []
    commit = state.commit

    def spy(language, key, files, digests=None, patches=None):
        offered.append(patches)
        return commit(language, key, files, digests=digests, patches=patches)

    monkeypatch.setattr(state, 'commit', spy)
    monkeypatch.setenv(ENV_MIHR_PROFILE, '1')
    compiled = workspace.change({DISTINCT[0]: UPDATES[DISTINCT[0]]})
    state.prepare('vi', compiled.token[:3], compiled.changes)
    workspace.render('apply')
    assert '"phase": "build_dom_patches"' in workspace.log
    assert offered == [{}]


def test_without_a_serving_process_the_whole_generation_stays_native(served, monkeypatch):
    """CP8 C5c: the partition switch is retired, so its structural precondition is the negative control.

    Without a serving process to hold the eligible pages back, the first refusal declines the whole
    generation: nothing is published and both pages stay pending for native Sphinx.
    """
    workspace, _ = served
    workspace.change(UPDATES)
    original = workspace.artifacts()
    monkeypatch.delenv(ENV_SERVING_SOCKET)
    workspace.render('apply', status=1)
    # The first refusal declined the generation: no partition was decided, no page was published.
    assert 'needs native processing in z' in workspace.log and 'MIHR partition' not in workspace.log
    assert workspace.artifacts() == original
    assert ticket(workspace.cfg).documents == ('y', 'z')


def test_a_failed_native_part_leaves_the_refused_page_pending_and_the_view_unchanged(served):
    workspace, state = served
    compiled = workspace.change(UPDATES)
    original = workspace.artifacts()
    view = state.search_view('vi')
    state.prepare('vi', compiled.token[:3], compiled.changes)
    workspace.render('apply', status=PARTIAL_RENDER_STATUS)
    assert ticket(workspace.cfg).documents == ('z',)
    # The native part has not run (a crash, a stop): the eligible page waits
    # behind the served view, and z stays pending for the next native render.
    assert state.search_view('vi').revision == view.revision
    out = workspace.record.output_dir
    assert _page(state, workspace, 'y') == original[out / 'y.html']
    workspace.render()
    assert not ticket(workspace.cfg).documents
    store_records(workspace, {**BEFORE, **UPDATES})
    state.native_commit('vi')
    assert state.search_view('vi').revision != view.revision


def test_a_declined_refusal_raises_the_original_exception():
    """Without per-document fallback the page's own error is raised, with its traceback."""
    def failing():
        raise RuntimeError('At least one occurrence needs native processing in a/page')

    try:
        failing()
    except RuntimeError as error:
        original = error
    prepared = mihr_multi_render._Prepared(retained={}, refused={
        'b/page': mihr_multi_render.REFUSED_UNBOUND, 'a/page': str(original)}, failures={'a/page': original})
    with pytest.raises(RuntimeError) as raised:
        mihr_multi_render._decline_refused(prepared)
    assert raised.value is original
    assert any(frame.name == 'failing' for frame in raised.traceback)
    # Only unbound or stale pages: the generation is declined, nothing raised.
    prepared = mihr_multi_render._Prepared(retained={}, refused={'b/page': mihr_multi_render.REFUSED_STALE_BASELINE})
    assert mihr_multi_render._decline_refused(prepared) is mihr_multi_render.Reconciliation.DECLINED


def test_an_included_occurrence_is_found_wherever_the_process_runs(tmp_path, monkeypatch):
    """Docutils records included content relative to the working directory; MIHR must not depend on it."""
    from docutils import nodes
    from translations.mihr_paragraph_group import node_source

    fragment = tmp_path / 'manual' / 'shared.rst.frag'
    fragment.parent.mkdir()
    fragment.write_text('Included.\n', encoding='utf-8')
    def paragraph(source):
        node = nodes.paragraph()
        node.source = source
        return node

    for cwd in (tmp_path, tmp_path / 'manual'):
        monkeypatch.chdir(cwd)
        assert node_source(paragraph(str(fragment.relative_to(cwd)))) == fragment
    assert node_source(paragraph(str(fragment))) == fragment
    assert node_source(paragraph(None)) is None


def test_an_included_occurrence_parsed_from_another_directory_is_refused(tmp_path, monkeypatch):
    """Parse and comparison in different directories: refused (native), never matched to a wrong source."""
    from docutils import nodes
    from translations.mihr_paragraph_group import is_marked_paragraph

    manual = tmp_path / 'manual'
    elsewhere = tmp_path / 'elsewhere' / 'deeper'
    elsewhere.mkdir(parents=True)
    fragment = manual / 'shared.rst.frag'
    fragment.parent.mkdir()
    fragment.write_text('Included.\n', encoding='utf-8')
    section = nodes.section()
    paragraph = nodes.paragraph('', '', nodes.Text('Included.'))
    paragraph.line = 1
    section += paragraph
    monkeypatch.chdir(tmp_path)  # the parse records the path relative to this directory
    paragraph.source = str(fragment.relative_to(tmp_path))
    assert is_marked_paragraph(paragraph, fragment)
    monkeypatch.chdir(elsewhere)  # compared from another directory
    assert not is_marked_paragraph(paragraph, fragment)
