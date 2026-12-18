import shutil
import subprocess
import threading

import pytest

from translations.mihr_repository import Conflict, MihrRepository, OBSERVED


pytestmark = pytest.mark.skipif(shutil.which('git') is None, reason='Git is required for the private store')

ENGLISH = ['manual/**/*.rst', 'manual/conf.py']


def catalogue(code):
    return f'locale/{code}/LC_MESSAGES/blender_manual.po'


def paths(code):
    return ENGLISH + ([catalogue(code)] if code != 'en' else [])


@pytest.fixture
def setup(tmp_path):
    checkout = tmp_path / 'blender-manual'
    (checkout / 'manual' / 'a').mkdir(parents=True)
    (checkout / 'manual' / 'conf.py').write_text('project = "x"\n')
    (checkout / 'manual' / 'index.rst').write_text('Index\n=====\n')
    (checkout / 'manual' / 'a' / 'page.rst').write_text('Page\n====\n\nText.\n')
    (checkout / 'manual' / 'images').mkdir()
    (checkout / 'manual' / 'images' / 'x.png').write_bytes(b'\x89PNG')
    for code in ('vi', 'fr'):
        po = checkout / catalogue(code)
        po.parent.mkdir(parents=True)
        po.write_text(f'msgid "Page"\nmsgstr "{code}-page"\n')
    # An upstream repository that must never change.
    subprocess.run(['git', 'init', '-q', str(checkout)], check=True)
    parent = tmp_path / 'livehtml_git_repo'
    return checkout, parent, MihrRepository(parent, checkout)


def upstream_state(checkout):
    git = checkout / '.git'
    return sorted((str(p.relative_to(git)), p.stat().st_mtime_ns) for p in git.rglob('*'))


def tree(repo, revision):
    return repo._git('ls-tree', '-r', '--name-only', revision).stdout.decode().split()


def test_successive_sessions_share_one_repository(setup):
    checkout, parent, repo = setup
    before = upstream_state(checkout)
    # Session 1: Vietnamese only.
    vi, created = repo.record('vi', paths('vi'), published=True)
    assert created and repo.state('vi') == (vi, vi) and repo.languages() == ['vi']
    assert tree(repo, vi) == ['locale/vi/LC_MESSAGES/blender_manual.po', 'manual/a/page.rst',
                              'manual/conf.py', 'manual/index.rst']
    # Session 2: English, Vietnamese and French; Vietnamese is unchanged.
    for code in ('en', 'vi', 'fr'):
        repo.record(code, paths(code), published=True)
    assert repo.languages() == ['en', 'fr', 'vi']
    assert repo.state('vi') == (vi, vi)
    # Session 3: French only; a French change does not touch the others.
    (checkout / catalogue('fr')).write_text('msgid "Page"\nmsgstr "fr-page 2"\n')
    states = {code: repo.state(code) for code in ('en', 'vi')}
    _, created = repo.record('fr', paths('fr'))
    assert created and repo.pending('fr') == [catalogue('fr')]
    assert {code: repo.state(code) for code in ('en', 'vi')} == states
    # Exactly one repository, and the upstream one is untouched.
    assert [p.name for p in parent.rglob('*.git')] == ['mihr.git']
    assert upstream_state(checkout) == before


def test_unchanged_content_makes_no_commit(setup):
    checkout, _, repo = setup
    first, _ = repo.record('vi', paths('vi'), published=True)
    (checkout / 'manual' / 'index.rst').touch()
    again, created = repo.record('vi', paths('vi'))
    assert (again, created) == (first, False)
    assert repo._git('rev-list', '--count', OBSERVED + 'vi').stdout.strip() == b'1'


def test_english_change_is_pending_for_a_translation(setup):
    checkout, _, repo = setup
    repo.record('vi', paths('vi'), published=True)
    (checkout / 'manual' / 'a' / 'page.rst').write_text('Page\n====\n\nChanged.\n')
    (checkout / 'manual' / 'new.rst').write_text('New\n===\n')
    (checkout / 'manual' / 'index.rst').unlink()
    repo.record('vi', paths('vi'))
    assert repo.pending('vi') == ['manual/a/page.rst', 'manual/index.rst', 'manual/new.rst']
    assert b'+Changed.' in repo.diff('vi', 'manual/a/page.rst')


def test_failed_render_keeps_the_change_pending_across_restart(setup):
    checkout, parent, repo = setup
    published, _ = repo.record('fr', paths('fr'), published=True)
    (checkout / catalogue('fr')).write_text('msgid "Page"\nmsgstr "changed"\n')
    observed, _ = repo.record('fr', paths('fr'))
    # The render fails: published is not moved. A new process sees the same.
    restarted = MihrRepository(parent, checkout)
    assert restarted.state('fr') == (observed, published)
    assert restarted.pending('fr') == [catalogue('fr')]
    restarted.publish('fr', observed, expected=published)
    assert restarted.pending('fr') == []


def test_publish_is_compare_and_swap_and_only_for_recorded_snapshots(setup):
    checkout, _, repo = setup
    base, _ = repo.record('vi', paths('vi'), published=True)
    other, _ = repo.record('fr', paths('fr'), published=True)
    (checkout / catalogue('vi')).write_text('msgid "Page"\nmsgstr "v2"\n')
    second, _ = repo.record('vi', paths('vi'))
    with pytest.raises(ValueError, match='not a recorded snapshot'):
        repo.publish('vi', other)
    repo.publish('vi', second, expected=base)
    with pytest.raises(Conflict):
        repo.publish('vi', second, expected=base)


def test_languages_record_at_the_same_time(setup):
    checkout, _, repo = setup
    for code in ('vi', 'fr'):
        repo.record(code, paths(code), published=True)
    barrier = threading.Barrier(2)
    errors, results = [], {}

    def save(code):
        try:
            barrier.wait()
            for round in range(5):
                (checkout / catalogue(code)).write_text(f'msgid "Page"\nmsgstr "{code} {round}"\n')
                results[code] = repo.record(code, paths(code))[0]
        except Exception as error:  # pragma: no cover - reported below
            errors.append(error)

    threads = [threading.Thread(target=save, args=(code,)) for code in ('vi', 'fr')]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert not errors
    for code in ('vi', 'fr'):
        assert repo.state(code)[0] == results[code]
        assert repo.blob(results[code], catalogue(code)) == f'msgid "Page"\nmsgstr "{code} 4"\n'.encode()
        assert repo._git('rev-list', '--count', OBSERVED + code).stdout.strip() == b'6'


def test_interrupted_snapshot_leaves_refs_and_recovers(setup):
    checkout, _, repo = setup
    first, _ = repo.record('vi', paths('vi'), published=True)
    # A killed "git add" leaves the index lock behind; objects may be written
    # but no ref moved.
    (repo.indexes / 'vi.lock').write_bytes(b'')
    repo._git('hash-object', '-w', '--stdin', data=b'orphan')
    assert repo.state('vi') == (first, first)
    (checkout / catalogue('vi')).write_text('msgid "Page"\nmsgstr "after"\n')
    second, created = repo.record('vi', paths('vi'))
    assert created and second != first and not (repo.indexes / 'vi.lock').exists()


def test_compaction_packs_every_language(setup):
    checkout, _, repo = setup
    for round in range(3):
        for code in ('vi', 'fr'):
            (checkout / catalogue(code)).write_text(f'msgid "Page"\nmsgstr "{code} {round}"\n')
            repo.record(code, paths(code), published=round == 0)
    assert repo.compact(minimum_loose=10_000) is None
    result = repo.compact(minimum_loose=1)
    assert result['loose_after'] == 0
    for code in ('vi', 'fr'):
        observed, _ = repo.state(code)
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
