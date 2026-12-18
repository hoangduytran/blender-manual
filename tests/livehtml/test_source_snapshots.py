"""LiveHTML's durable source snapshots (P41 review contract)."""

import shutil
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
        (checkout / catalogue('vi')).write_text('msgid "Page"\nmsgstr "rendered"\n')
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


def test_live_snapshots_never_publish_a_newer_working_catalogue(setup):
    checkout, parent, repo = setup
    lines = []
    live = _live(checkout, parent, repo, lines)
    try:
        live.published(live.begin(['vi']), ['vi'])
        live.drain()
        before = repo.state('vi', live.build)[1]
        (checkout / catalogue('vi')).write_text('msgid "Page"\nmsgstr "rendered"\n')
        handles = live.begin(['vi'])
        # The translator saves again while the first version renders.
        (checkout / catalogue('vi')).write_text('msgid "Page"\nmsgstr "newer, not rendered"\n')
        live.published(handles, ['vi'])
        live.drain()
        observed, published = repo.state('vi', live.build)
        assert published == before
        assert repo.blob(observed, catalogue('vi')) == b'msgid "Page"\nmsgstr "rendered"\n'
        assert 'inputs changed during render' in lines[-1]
        # An English edit during the render is caught the same way.
        handles = live.begin(['vi'])
        (checkout / 'manual' / 'index.rst').write_text('Edited during render\n')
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
        (checkout / catalogue('fr')).write_text('msgid "Page"\nmsgstr "failed"\n')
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


def test_source_paths_cover_every_text_input_but_no_binaries(setup):
    checkout, parent, repo = setup
    (checkout / 'manual' / 'a' / 'part.frag').write_text('fragment\n')
    (checkout / 'manual' / 'a' / 'video.mp4').write_bytes(b'\0')
    config = SimpleNamespace(project_root=checkout, source_dir=checkout / 'manual')
    commit, _ = repo.record('en', source_paths(config))
    assert tree(repo, commit) == ['manual/a/page.rst', 'manual/a/part.frag', 'manual/conf.py', 'manual/index.rst']
