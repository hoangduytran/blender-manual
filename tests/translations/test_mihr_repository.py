import os
import shutil
import threading
import time

import pytest

from mihr_fixture import BUILD, catalogue, paths, tree, upstream_state
from translations.mihr_repository import Conflict, MihrRepository, OBSERVED

# Longest wait for a test's worker thread (each Git command is bounded too).
THREAD_TIMEOUT_SECONDS = 120

pytestmark = pytest.mark.skipif(shutil.which('git') is None, reason='Git is required for the private store')


def test_successive_sessions_share_one_repository(setup):
    checkout, parent, repo = setup
    before = upstream_state(checkout)
    # Session 1: Vietnamese only.
    vi, created = repo.record('vi', paths('vi'), build=BUILD)
    assert created and repo.state('vi', BUILD) == (vi, vi) and repo.languages() == ['vi']
    assert tree(repo, vi) == ['locale/vi/LC_MESSAGES/blender_manual.po', 'manual/a/page.rst',
                              'manual/conf.py', 'manual/index.rst']
    # Session 2: English, Vietnamese and French; Vietnamese is unchanged.
    for code in ('en', 'vi', 'fr'):
        repo.record(code, paths(code), build=BUILD)
    assert repo.languages() == ['en', 'fr', 'vi']
    assert repo.state('vi', BUILD) == (vi, vi)
    # Session 3: French only; a French change does not touch the others.
    (checkout / catalogue('fr')).write_text('msgid "Page"\nmsgstr "fr-page 2"\n', encoding='utf-8')
    states = {code: repo.state(code, BUILD) for code in ('en', 'vi')}
    _, created = repo.record('fr', paths('fr'))
    assert created and repo.pending('fr', BUILD) == [catalogue('fr')]
    assert {code: repo.state(code, BUILD) for code in ('en', 'vi')} == states
    # Exactly one repository, and the upstream one is untouched.
    assert [p.name for p in parent.rglob('*.git')] == ['mihr.git']
    assert upstream_state(checkout) == before


def test_unchanged_content_makes_no_commit(setup):
    checkout, _, repo = setup
    first, _ = repo.record('vi', paths('vi'), build=BUILD)
    (checkout / 'manual' / 'index.rst').touch()
    again, created = repo.record('vi', paths('vi'))
    assert (again, created) == (first, False)
    assert repo._git('rev-list', '--count', OBSERVED + 'vi').stdout.strip() == b'1'


def test_english_change_is_pending_for_a_translation(setup):
    checkout, _, repo = setup
    repo.record('vi', paths('vi'), build=BUILD)
    (checkout / 'manual' / 'a' / 'page.rst').write_text('Page\n====\n\nChanged.\n', encoding='utf-8')
    (checkout / 'manual' / 'new.rst').write_text('New\n===\n', encoding='utf-8')
    (checkout / 'manual' / 'index.rst').unlink()
    repo.record('vi', paths('vi'))
    assert repo.pending('vi', BUILD) == ['manual/a/page.rst', 'manual/index.rst', 'manual/new.rst']
    assert b'+Changed.' in repo.diff('vi', BUILD, 'manual/a/page.rst')


def test_failed_render_keeps_the_change_pending_across_restart(setup):
    checkout, parent, repo = setup
    published, _ = repo.record('fr', paths('fr'), build=BUILD)
    (checkout / catalogue('fr')).write_text('msgid "Page"\nmsgstr "changed"\n', encoding='utf-8')
    observed, _ = repo.record('fr', paths('fr'))
    # The render fails: published is not moved. A new process sees the same.
    restarted = MihrRepository(parent, checkout)
    assert restarted.state('fr', BUILD) == (observed, published)
    assert restarted.pending('fr', BUILD) == [catalogue('fr')]
    restarted.publish('fr', observed, build=BUILD, expected=published)
    assert restarted.pending('fr', BUILD) == []


def test_publish_is_compare_and_swap_and_only_for_recorded_snapshots(setup):
    checkout, _, repo = setup
    base, _ = repo.record('vi', paths('vi'), build=BUILD)
    other, _ = repo.record('fr', paths('fr'), build=BUILD)
    (checkout / catalogue('vi')).write_text('msgid "Page"\nmsgstr "v2"\n', encoding='utf-8')
    second, _ = repo.record('vi', paths('vi'))
    with pytest.raises(ValueError, match='not a recorded snapshot'):
        repo.publish('vi', other, build=BUILD)
    repo.publish('vi', second, build=BUILD, expected=base)
    with pytest.raises(Conflict):
        repo.publish('vi', second, build=BUILD, expected=base)


def test_languages_record_at_the_same_time(setup):
    checkout, _, repo = setup
    for code in ('vi', 'fr'):
        repo.record(code, paths(code), build=BUILD)
    barrier = threading.Barrier(2)
    errors, results = [], {}

    def save(code):
        try:
            barrier.wait()
            for round in range(5):
                (checkout / catalogue(code)).write_text(f'msgid "Page"\nmsgstr "{code} {round}"\n', encoding='utf-8')
                results[code] = repo.record(code, paths(code))[0]
        except Exception as error:  # pragma: no cover - reported below
            errors.append(error)

    threads = [threading.Thread(target=save, args=(code,)) for code in ('vi', 'fr')]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=THREAD_TIMEOUT_SECONDS)
        assert not thread.is_alive(), 'a concurrent save did not finish'
    assert not errors
    for code in ('vi', 'fr'):
        assert repo.state(code, BUILD)[0] == results[code]
        assert repo.blob(results[code], catalogue(code)) == f'msgid "Page"\nmsgstr "{code} 4"\n'.encode()
        assert repo._git('rev-list', '--count', OBSERVED + code).stdout.strip() == b'6'


def test_interrupted_snapshot_leaves_refs_and_recovers(setup):
    checkout, _, repo = setup
    first, _ = repo.record('vi', paths('vi'), build=BUILD)
    # A killed "git add" leaves the index lock behind; objects may be written
    # but no ref moved.
    (repo.indexes / 'vi.lock').write_bytes(b'')
    repo._git('hash-object', '-w', '--stdin', data=b'orphan')
    assert repo.state('vi', BUILD) == (first, first)
    (checkout / catalogue('vi')).write_text('msgid "Page"\nmsgstr "after"\n', encoding='utf-8')
    second, created = repo.record('vi', paths('vi'))
    assert created and second != first and not (repo.indexes / 'vi.lock').exists()


def test_compaction_packs_every_language(setup):
    checkout, _, repo = setup
    for round in range(3):
        for code in ('vi', 'fr'):
            (checkout / catalogue(code)).write_text(f'msgid "Page"\nmsgstr "{code} {round}"\n', encoding='utf-8')
            repo.record(code, paths(code), build=BUILD if round == 0 else None)
    assert repo.compact(minimum_loose=10_000) is None
    result = repo.compact(minimum_loose=1)
    assert result['loose_after'] == 0
    # Logged as an f-string by LiveHTML: plain keys, as in the recorded evidence (review of the CP8 style cleanup).
    assert all(type(key) is str for key in result)
    assert repr(result).startswith("{'loose_before': ")
    for code in ('vi', 'fr'):
        observed, _ = repo.state(code, BUILD)
        assert repo.blob(observed, catalogue(code)).endswith(f'{code} 2"\n'.encode())


def test_paths_must_stay_inside_the_checkout(setup):
    _, _, repo = setup
    for bad in (['/etc/passwd'], ['../x'], []):
        with pytest.raises(ValueError):
            repo.record('vi', bad)
    with pytest.raises(ValueError):
        repo.record('VI', paths('vi'))


def test_parent_inside_the_checkout_is_refused(setup):
    checkout, _, _ = setup
    with pytest.raises(ValueError, match='separate'):
        MihrRepository(checkout / 'private', checkout)


def test_git_failures_name_the_subcommand(setup):
    """A failed command names its subcommand, not the work tree path before it."""
    _, _, repo = setup
    repo.record('vi', paths('vi'), build=BUILD)
    with pytest.raises(RuntimeError, match=r'^Git cat-file failed'):
        repo._git('cat-file', 'blob', '0' * 40)
    with pytest.raises(ValueError, match='subcommand'):
        repo._git('--no-pager', 'status')


def test_a_language_records_again_after_its_history_was_salvaged_away(setup):
    """Salvage resets the per-language indexes, so unchanged files are re-hashed into the new repository."""
    checkout, _, repo = setup
    # Files older than the index are not racily clean: Git trusts their cached hashes.
    old = time.time() - 3600
    for path in checkout.rglob('*'):
        if path.is_file() and '.git' not in path.parts:
            os.utime(path, (old, old))
    vi, _ = repo.record('vi', paths('vi'), build=BUILD)
    page = repo._git('rev-parse', f'{vi}:manual/a/page.rst').stdout.decode().strip()
    # Damage one blob the Vietnamese history needs: its refs no longer validate.
    loose = repo.repo / 'objects' / page[:2] / page[2:]
    loose.chmod(0o600)
    loose.write_bytes(b'damaged')
    with repo.locked(exclusive=True):
        report = repo.salvage()
    assert f'{OBSERVED}vi' in report['dropped'] and not (repo.indexes / 'vi').exists()
    again, created = repo.record('vi', paths('vi'), build=BUILD)
    assert created and repo._git('rev-parse', f'{again}:manual/a/page.rst').stdout.decode().strip() == page
    assert repo._git('fsck', '--full', '--no-dangling', check=False).returncode == 0
