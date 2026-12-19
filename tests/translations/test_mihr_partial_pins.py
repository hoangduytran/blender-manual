"""Per-document fallback with the authoritative Git environment: partial and completed pins (owner, 17:05 UTC).

A partial pin names the eligible part of the compiled generation, the
documents still pending and the source versions it was rendered from. The
last completed environment stays pinned beside it, so that a stale,
damaged or missing partial pin recovers from Git rather than rebuilding
the language.
"""

from dataclasses import replace
import json
import pickle

import pytest

from translations import environment_authority as authority
from translations.compiler_keys import PIN_PARTIAL, RECEIPT_COMPLETED, RECEIPT_PIN
from translations.compiler_receipt import receipt_path
from translations.pending_invalidations import FIELD, ticket
from translations.render_acknowledgement import PARTIAL_RENDER_STATUS

from test_mihr_multidoc_native import (  # noqa: F401  (fixtures)
    DISTINCT, LOCATORS, git_workspace, markers, multi_timings, workspace,
)
from test_mihr_partition import UPDATES, served  # noqa: F401  (fixture)

SECOND = {DISTINCT[2]: 'Một thay đổi thứ hai trong khi trang z còn chờ.'}


@pytest.fixture
def partial(served):  # noqa: F811
    """A generation whose eligible page y is pinned in Git while z waits for native Sphinx."""
    workspace, state = served
    store, native = git_workspace(workspace)
    completed = authority.record_completed(workspace.cfg, store, store._head())
    assert completed is not None
    compiled = workspace.change(UPDATES)
    state.prepare('vi', compiled.token[:3], compiled.changes)
    workspace.render('git-direct', status=PARTIAL_RENDER_STATUS)
    assert ticket(workspace.cfg).documents == ('z',)
    return workspace, store, native, completed


def receipt(workspace):
    return json.loads(receipt_path(workspace.cfg).read_bytes())


def test_a_partial_pin_names_its_kind_pending_documents_and_sources(partial):
    workspace, store, native, completed = partial
    pin = authority.read_pin(workspace.cfg)
    assert pin['kind'] == PIN_PARTIAL and pin['pending'] == ['z'] and list(pin['sources']) == ['y']
    state = receipt(workspace)[FIELD]
    assert pin['compiler']['generation'] == state['compiled_generation'] > state['rendered_generation']
    # The completed environment is still pinned beside it.
    assert authority.completed_pin(receipt(workspace)) == completed
    store.verify_authoritative(pin)
    store.verify_completed(completed)


def test_restarting_twice_from_one_partial_pin_materializes_the_same_environment(partial, capsys):
    workspace, store, native, _ = partial
    first = authority.prepare_native(workspace.cfg)
    data = native.read_bytes()
    assert first and authority.prepare_native(workspace.cfg)
    assert pickle.loads(native.read_bytes()).all_docs == pickle.loads(data).all_docs
    assert capsys.readouterr().out.count('partial pin materialized') == 2
    workspace.render()
    assert not ticket(workspace.cfg).documents
    assert UPDATES[DISTINCT[1]].split('`')[1].split(' <')[0].encode() in (workspace.record.output_dir / 'z.html').read_bytes()


def published(workspace, native):
    """Pages, doctrees, the native search index and the environment's record of every document."""
    env = pickle.loads(native.read_bytes())
    out, trees = workspace.record.output_dir, workspace.record.doctree_dir
    return dict(
        html={doc: (out / f'{doc}.html').read_bytes() for doc in ('x', 'y', 'z', 'w')},
        doctrees={doc: pickle.loads((trees / f'{doc}.doctree').read_bytes()).pformat() for doc in ('y', 'z', 'w')},
        titles={doc: env.titles[doc].astext() for doc in sorted(env.all_docs)},
        dependencies={doc: sorted(env.dependencies.get(doc, ())) for doc in sorted(env.all_docs)},
        toc={doc: env.tocs[doc].pformat() for doc in sorted(env.all_docs)},
        search_index=(out / 'searchindex.js').read_bytes())


def before_recovery(workspace, store):
    """y's record in the completed environment, and its published page, before recovery."""
    completed = authority.completed_pin(receipt(workspace))
    page = (workspace.record.output_dir / 'y.html').stat()
    return store.recover(completed['revision']).all_docs['y'], (page.st_ino, page.st_mtime_ns)


def assert_y_read_again(workspace, native, earlier):
    """Recovery read y again into the environment and wrote its page again.

    Without the reconciliation the environment keeps y's record from the
    completed environment (before the save) and its page is not rewritten,
    although pages, doctrees and the search index already look current.
    """
    recorded, page = earlier
    assert pickle.loads(native.read_bytes()).all_docs['y'] > recorded
    after = (workspace.record.output_dir / 'y.html').stat()
    assert (after.st_ino, after.st_mtime_ns) != page


def clean_native(workspace, native):
    """The same catalogue rendered by native Sphinx from nothing (the oracle)."""
    workspace.config = replace(workspace.config, environment_git=False, environment_git_authoritative=False)
    workspace.cfg = replace(workspace.cfg, build=workspace.config)
    workspace.config.write_snapshots()
    native.unlink()
    for tree in workspace.record.doctree_dir.glob('*.doctree'):
        tree.unlink()
    for page in workspace.record.output_dir.glob('*.html'):
        page.unlink()
    workspace.render(durable=False)
    return published(workspace, native)


@LOCATORS
def test_one_document_publication_with_authoritative_git_equals_a_clean_native_build(workspace):  # noqa: F811
    """Review of CP8 C3 §2: a one-document PO save with authoritative environment Git, against native Sphinx.

    The Git-off equivalent is ``test_one_document_one_message_without_git_matches_native``.
    Here the ticket of one page is published directly (exit 0; a decline
    exits 84) and pinned in Git, with no environment pickle on disk. The
    pinned environment is then materialized, and pages, doctrees, the search
    index and every document's environment record equal what native Sphinx
    renders from nothing, for each element locator.
    """
    store, native = git_workspace(workspace)
    text = 'Một thông điệp duy nhất khi Git là nguồn chuẩn.'
    compiled = workspace.change({DISTINCT[1]: text})
    assert ticket(workspace.cfg).documents == ('z',)
    workspace.render('git-direct')
    assert multi_timings(workspace)['document_count'] == 1
    assert not ticket(workspace.cfg).documents
    pin = authority.read_pin(workspace.cfg)
    assert pin is not None and not native.exists()
    store.verify_authoritative(pin)
    assert compiled.persist()
    assert authority.prepare_native(workspace.cfg)
    observed = published(workspace, native)
    oracle = clean_native(workspace, native)
    assert observed == oracle
    assert text.encode() in oracle['html']['z']


def test_a_second_save_while_partial_recovers_from_the_completed_pin(partial, capsys):
    workspace, store, native, _ = partial
    workspace.change(SECOND)
    assert set(ticket(workspace.cfg).documents) == {'w', 'z'}
    with pytest.raises(ValueError):
        authority.read_pin(workspace.cfg)  # the partial pin is stale for the new generation
    earlier = before_recovery(workspace, store)
    workspace.render()
    out = capsys.readouterr().out + workspace.log
    assert "completed pin materialized" in out and "documents rendered again: ['y']" in out
    assert 'fresh native build' not in out
    assert not ticket(workspace.cfg).documents
    recovered = published(workspace, native)
    assert UPDATES[DISTINCT[0]].encode() in recovered['html']['y']
    assert SECOND[DISTINCT[2]].encode() in recovered['html']['w']
    assert_y_read_again(workspace, native, earlier)
    # y was published from the abandoned partial environment: recovery
    # rendered it again, so everything equals a clean native build.
    assert recovered == clean_native(workspace, native)


@pytest.mark.parametrize('damage', ['revision', 'retired-ref', 'sources'])
def test_a_damaged_or_stale_partial_pin_recovers_from_the_completed_pin(partial, damage, capsys):
    workspace, store, native, _ = partial
    pin = authority.read_pin(workspace.cfg)
    if damage == 'revision':
        data = receipt(workspace)
        data[RECEIPT_PIN]['revision'] = '0' * 39 + '1'
        receipt_path(workspace.cfg).write_text(json.dumps(data), encoding='utf-8')
    elif damage == 'retired-ref':
        store._git('update-ref', '-d', store.ref_prefix + 'pin-' + pin['revision'])
    else:
        source = workspace.config.source_dir / 'y.rst'
        source.write_text(source.read_text(encoding='utf-8'), encoding='utf-8')  # new version, same text
    earlier = before_recovery(workspace, store)
    assert authority.prepare_native(workspace.cfg)
    out = capsys.readouterr().out
    assert 'completed pin materialized' in out and 'fresh native build' not in out
    assert set(ticket(workspace.cfg).documents) == {'y', 'z'}  # y, acknowledged after the completed pin, again
    workspace.render()
    assert not ticket(workspace.cfg).documents
    assert_y_read_again(workspace, native, earlier)
    assert published(workspace, native) == clean_native(workspace, native)


def test_without_any_usable_pin_the_language_is_rebuilt_natively(partial, capsys):
    workspace, store, native, completed = partial
    data = receipt(workspace)
    data.pop(RECEIPT_COMPLETED)
    data[RECEIPT_PIN]['pending'] = []
    receipt_path(workspace.cfg).write_text(json.dumps(data), encoding='utf-8')
    workspace.render()
    assert 'requires a fresh native build' in capsys.readouterr().out
    assert not ticket(workspace.cfg).documents


def test_retention_and_compaction_keep_the_partial_and_completed_pins(partial):
    workspace, store, native, completed = partial
    pin = authority.read_pin(workspace.cfg)
    protected = authority.protected_revisions(workspace.cfg)
    assert protected == {pin['revision'], completed['revision']}
    store.retain(tuple(protected), keep=0, minimum_packs=0)
    store.compact(minimum_packs=0)
    store.verify_authoritative(pin)
    store.verify_completed(completed)
    assert authority.prepare_native(workspace.cfg)


def test_git_disabled_from_a_partial_state_renders_the_rest_natively(partial):
    workspace, store, native, _ = partial
    workspace.config = replace(workspace.config, environment_git=False, environment_git_authoritative=False)
    workspace.cfg = replace(workspace.cfg, build=workspace.config)
    workspace.config.write_snapshots()
    workspace.render()
    assert not ticket(workspace.cfg).documents
    assert authority.read_pin(workspace.cfg) is None and not authority.guarded(native.parent)
    assert UPDATES[DISTINCT[0]].encode() in (workspace.record.output_dir / 'y.html').read_bytes()


def test_a_kill_before_the_partial_commit_recovers_from_the_completed_pin(served, capsys):  # noqa: F811
    workspace, state = served
    store, native = git_workspace(workspace)
    assert authority.record_completed(workspace.cfg, store, store._head())
    compiled = workspace.change(UPDATES)
    state.prepare('vi', compiled.token[:3], compiled.changes)
    workspace.render('git-exit-before-commit', status=83)
    assert authority.guarded(native.parent) and authority.read_pin(workspace.cfg) is None
    assert set(ticket(workspace.cfg).documents) == {'y', 'z'}
    workspace.render()
    out = capsys.readouterr().out
    assert 'completed pin materialized' in out and 'fresh native build' not in out
    assert not ticket(workspace.cfg).documents


def test_a_partial_acknowledgement_must_leave_documents_pending(partial):
    from translations.pending_invalidations import acknowledge_locked, render_lock
    workspace, store, native, _ = partial
    pin = authority.read_pin(workspace.cfg)
    token = ticket(workspace.cfg)
    with render_lock(workspace.cfg), pytest.raises(RuntimeError, match='superseded'):
        acknowledge_locked(workspace.cfg, token, token.documents, success=True, environment_pin=pin, partial=True)
