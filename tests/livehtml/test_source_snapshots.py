"""LiveHTML's durable source snapshots (P41 review contract)."""

import shutil
import threading
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from livehtml.source_snapshots import LiveSnapshots, source_paths
from mihr_fixture import OTHER_BUILD, catalogue, tree
from translations.mihr_repository import MihrRepository


pytestmark = pytest.mark.skipif(shutil.which('git') is None, reason='Git is required for the private store')


def _live(checkout, parent, repo, lines):
    config = SimpleNamespace(
        project_root=checkout, source_dir=checkout / 'manual', build_root=checkout.parent,
        path_for_private_git_livehtml=parent,
        for_language=lambda code: SimpleNamespace(is_translated=code != 'en',
                                                  po_path=checkout / catalogue(code) if code != 'en' else None))
    return LiveSnapshots(config, repo, log=lambda line, **_: lines.append(line))


def test_live_snapshots_publish_exactly_the_captured_inputs(setup):
    checkout, parent, repo = setup
    lines = []
    live = _live(checkout, parent, repo, lines)
    try:
        # Startup: captured before rendering, published once visible.
        live.published(live.begin(['en', 'vi']), ['en', 'vi'])
        live.drain()
        build = live.build
        assert repo.languages() == ['en', 'vi'] and repo.pending('vi', build) == []
        # A successful batch publishes the bytes captured before rendering.
        (checkout / catalogue('vi')).write_text('msgid "Page"\nmsgstr "rendered"\n', encoding='utf-8')
        handles = live.begin(['vi'])
        live.published(handles, ['vi'])
        live.drain()
        observed, published = repo.state('vi', build)
        assert observed == published and not handles
        assert repo.blob(published, catalogue('vi')) == b'msgid "Page"\nmsgstr "rendered"\n'
        assert any('MIHR durable acknowledgement vi' in line for line in lines)
        assert repo.state('fr', build) == (None, None)
    finally:
        live.close()


def _tree_oid(repo, commit):
    return repo._git('rev-parse', f'{commit}^{{tree}}').stdout.decode().strip()


def test_live_snapshots_stage_english_once_per_batch_with_the_per_language_trees(setup):
    """CP8 C4f (plan §4 test 9): one English staging per batch, whatever the number of languages.

    ``begin`` stages the English sources once and gives each language a copy.
    Each language's observed snapshot is the one its own staging gives (the
    per-language index staged before C4f): committing that staging with the
    same catalogue bytes makes no new commit, so the tree OIDs are the same.
    Also after an English save in a batch English is not part of. The
    per-language index files stay, and every index copy is removed.
    """
    checkout, parent, repo = setup
    lines = []
    live = _live(checkout, parent, repo, lines)
    try:
        for codes, text in ((['en', 'vi', 'fr'], b'Text.'), (['vi', 'fr'], b'Edited.')):
            with patch.object(repo, 'stage', wraps=repo.stage) as stage:
                handles = live.begin(codes)
            assert [call.args[0] for call in stage.call_args_list] == ['en']
            assert sorted(handles) == sorted(codes)
            live.published(handles, codes)
            live.drain()
            for code in codes:
                observed, published = repo.state(code, live.build)
                assert observed == published
                blobs = {catalogue(code): (checkout / catalogue(code)).read_bytes()} if code != 'en' else None
                own = repo.commit_snapshot(code, repo.stage(code, live.sources), blobs)
                assert own == (observed, False)
                assert _tree_oid(repo, own[0]) == _tree_oid(repo, observed)
                assert repo.blob(observed, 'manual/a/page.rst') == b'Page\n====\n\n' + text + b'\n'
            assert all((repo.indexes / code).is_file() for code in codes)
            assert not list(repo.indexes.glob('.*.idx'))
            (checkout / 'manual' / 'a' / 'page.rst').write_text('Page\n====\n\nEdited.\n', encoding='utf-8')
    finally:
        live.close()


def test_live_snapshots_never_publish_a_newer_working_catalogue(setup):
    checkout, parent, repo = setup
    lines = []
    live = _live(checkout, parent, repo, lines)
    try:
        live.published(live.begin(['vi']), ['vi'])
        live.drain()
        before = repo.state('vi', live.build)[1]
        (checkout / catalogue('vi')).write_text('msgid "Page"\nmsgstr "rendered"\n', encoding='utf-8')
        handles = live.begin(['vi'])
        # The translator saves again while the first version renders.
        (checkout / catalogue('vi')).write_text('msgid "Page"\nmsgstr "newer, not rendered"\n', encoding='utf-8')
        live.published(handles, ['vi'])
        live.drain()
        observed, published = repo.state('vi', live.build)
        assert published == before
        assert repo.blob(observed, catalogue('vi')) == b'msgid "Page"\nmsgstr "rendered"\n'
        assert 'inputs changed during render' in lines[-1]
        # An English edit during the render is caught the same way.
        handles = live.begin(['vi'])
        (checkout / 'manual' / 'index.rst').write_text('Edited during render\n', encoding='utf-8')
        live.published(handles, ['vi'])
        live.drain()
        assert repo.state('vi', live.build)[1] == before
    finally:
        live.close()


def test_live_snapshots_failed_batch_stays_pending_and_restart_recovers(setup):
    checkout, parent, repo = setup
    lines = []
    live = _live(checkout, parent, repo, lines)
    try:
        live.published(live.begin(['fr']), ['fr'])
        live.drain()
        (checkout / catalogue('fr')).write_text('msgid "Page"\nmsgstr "failed"\n', encoding='utf-8')
        live.abandon(live.begin(['fr']))
        live.drain()
        assert repo.pending('fr', live.build) == [catalogue('fr')]
        assert 'render failed' in lines[-1]
    finally:
        live.close()
    # Restart: the startup render publishes the working catalogue.
    restarted = _live(checkout, parent, MihrRepository(parent, checkout), lines)
    try:
        restarted.published(restarted.begin(['fr']), ['fr'])
        restarted.drain()
        assert restarted.repository.pending('fr', restarted.build) == []
    finally:
        restarted.close()


def test_live_snapshots_qualify_published_refs_by_build(setup):
    checkout, parent, repo = setup
    lines = []
    live = _live(checkout, parent, repo, lines)
    try:
        live.published(live.begin(['vi']), ['vi'])
        live.drain()
        assert repo.state('vi', OTHER_BUILD)[1] is None
        assert repo.state('vi', live.build)[1] is not None
    finally:
        live.close()


def test_live_snapshots_report_git_failures_without_raising(setup):
    checkout, parent, repo = setup
    lines = []
    live = _live(checkout, parent, repo, lines)
    try:
        handles = live.begin(['vi'])
        with patch.object(repo, 'commit_snapshot', side_effect=RuntimeError('disk full')):
            live.published(handles, ['vi'])
            live.drain()
        assert 'could not record vi: disk full' in lines[-1]
        assert repo.state('vi', live.build) == (None, None)
        assert not list(repo.indexes.glob('.vi.*.idx'))
    finally:
        live.close()


# Longest wait for a test's worker thread (each Git command is bounded too).
THREAD_TIMEOUT_SECONDS = 120


def test_live_snapshots_record_languages_concurrently_with_saves_and_compaction(setup):
    """Two sessions record two languages at once while the catalogues change and compaction runs.

    Each language's published snapshot is exactly one that was captured for
    it, every saved version is observed, and compaction never loses one.
    """
    checkout, parent, repo = setup
    lines = []
    sessions = [_live(checkout, parent, repo, lines), _live(checkout, parent, MihrRepository(parent, checkout), lines)]
    barrier = threading.Barrier(3)
    errors, captured = [], {'vi': set(), 'fr': set()}

    def save(live, code):
        try:
            barrier.wait()
            for round in range(4):
                text = f'msgid "Page"\nmsgstr "{code} {round}"\n'
                (checkout / catalogue(code)).write_text(text, encoding='utf-8')
                captured[code].add(text.encode())
                live.published(live.begin([code]), [code])
                live.drain()
        except Exception as error:  # pragma: no cover - reported below
            errors.append(error)

    def compact():
        try:
            barrier.wait()
            for _ in range(4):
                repo.compact(minimum_loose=1)
        except Exception as error:  # pragma: no cover - reported below
            errors.append(error)

    threads = [threading.Thread(target=save, args=(sessions[0], 'vi')),
               threading.Thread(target=save, args=(sessions[1], 'fr')), threading.Thread(target=compact)]
    try:
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=THREAD_TIMEOUT_SECONDS)
            assert not thread.is_alive(), 'a concurrent recorder did not finish'
    finally:
        for live in sessions:
            live.close()
    assert not errors
    assert not any('could not' in line or 'compaction failed' in line for line in lines), lines
    for code in ('vi', 'fr'):
        observed, published = repo.state(code, sessions[0].build)
        assert observed == published
        assert repo.blob(published, catalogue(code)) == f'msgid "Page"\nmsgstr "{code} 3"\n'.encode()
    repo._git('fsck', '--full', '--no-dangling')


def test_source_paths_cover_every_text_input_but_no_binaries(setup):
    checkout, parent, repo = setup
    (checkout / 'manual' / 'a' / 'part.frag').write_text('fragment\n', encoding='utf-8')
    (checkout / 'manual' / 'a' / 'video.mp4').write_bytes(b'\0')
    config = SimpleNamespace(project_root=checkout, source_dir=checkout / 'manual')
    commit, _ = repo.record('en', source_paths(config))
    assert tree(repo, commit) == ['manual/a/page.rst', 'manual/a/part.frag', 'manual/conf.py', 'manual/index.rst']
