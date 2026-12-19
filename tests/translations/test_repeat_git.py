"""REPEAT files in the private MIHR repository (REPEAT-JSON.md §5, step 2)."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from translations.repeat_git import ENGLISH, MANIFEST, TRANSLATIONS, RepeatGit, blob_name, document_key

pytestmark = pytest.mark.skipif(shutil.which('git') is None, reason='Git is required for the private store')

TOOLS = Path(__file__).resolve().parents[2] / 'tools'


@pytest.fixture
def store(setup, tmp_path):
    checkout, parent, _ = setup
    build = tmp_path / 'build'
    build.mkdir()
    return lambda language='vi': RepeatGit(parent, checkout, build, language)


def files(name, english='x', translation='t'):
    return f'{{"doc":"{name}","e":"{english}"}}\n'.encode(), f'{{"doc":"{name}","t":"{translation}"}}\n'.encode()


def stored(*names):
    return {document_key(name): files(name, *values) for name, *values in names}


def changes(repeat, old, new):
    output = repeat._git('diff-tree', '-r', '--name-status', old, new).stdout.decode().split('\n')
    return sorted(tuple(line.split('\t')) for line in output if line)


def test_the_first_update_stores_every_file_and_the_manifest(store):
    repeat = store()
    assert repeat.head() is None and repeat.documents() == {}
    head = repeat.update({'a': files('a'), 'b/c': files('b/c', 'é', 'Tiếng Việt')})
    assert head == repeat.head()
    assert repeat.documents() == stored(('a',), ('b/c', 'é', 'Tiếng Việt'))
    assert repeat.work == dict(written=4, removed=0, documents=2, update_ms=repeat.work['update_ms'])
    assert MANIFEST in repeat._git('ls-tree', '--name-only', head).stdout.decode().split()


def test_an_unchanged_update_makes_no_commit(store):
    repeat = store()
    head = repeat.update({'a': files('a')})
    assert repeat.update({'a': files('a')}) is None
    assert repeat.head() == head and repeat.work['written'] == repeat.work['removed'] == 0


def test_languages_name_one_blob_for_the_same_english_file(store):
    vi, fr = store('vi'), store('fr')
    vi_head = vi.update({'a': files('a', 'x', 'vi')})
    fr_head = fr.update({'a': files('a', 'x', 'fr')})
    path = ENGLISH + document_key('a')

    def blob(repeat, head):
        return repeat._git('rev-parse', f'{head}:{path}').stdout.strip()
    assert blob(vi, vi_head) == blob(fr, fr_head)
    assert vi.documents()[document_key('a')][1] == files('a', 'x', 'vi')[1]
    assert fr.documents()[document_key('a')][1] == files('a', 'x', 'fr')[1]


def test_a_language_specific_english_file_overwrites_no_other_language(store):
    vi, fr = store('vi'), store('fr')
    vi.update({'a': files('a', 'Todo', 'vi')})
    fr.update({'a': files('a', 'À faire', 'fr')})
    assert vi.documents()[document_key('a')] == files('a', 'Todo', 'vi')
    assert fr.documents()[document_key('a')] == files('a', 'À faire', 'fr')


def test_a_changed_translation_writes_only_its_translation_file(store):
    repeat = store()
    first = repeat.update({'a': files('a'), 'b': files('b')})
    second = repeat.update({'a': files('a', 'x', 'new'), 'b': files('b')})
    assert changes(repeat, first, second) == [('M', TRANSLATIONS + document_key('a'))]


def test_a_changed_english_message_writes_its_english_file(store):
    repeat = store()
    first = repeat.update({'a': files('a'), 'b': files('b')})
    second = repeat.update({'a': files('a', 'edited'), 'b': files('b')})
    assert changes(repeat, first, second) == [('M', f'{ENGLISH}{document_key("a")}')]


def test_added_and_deleted_documents(store):
    repeat = store()
    first = repeat.update({'a': files('a'), 'c': files('c')})
    second = repeat.update({'a': files('a'), 'd': files('d')})
    c, d = document_key('c'), document_key('d')
    assert changes(repeat, first, second) == sorted([
        ('D', ENGLISH + c), ('D', TRANSLATIONS + c), ('A', ENGLISH + d), ('A', TRANSLATIONS + d)])


def test_a_document_without_its_translation_file_is_refused(store):
    repeat = store()
    head = repeat.update({'a': files('a')})
    damaged = repeat._git('fast-import', '--quiet', '--done', data=(
        f'commit refs/heads/damaged\ncommitter x <x> 0 +0000\ndata 1\nx\nfrom {head}\n'
        f'D {TRANSLATIONS}{document_key("a")}\ndone\n').encode())
    assert not damaged.returncode
    with pytest.raises(ValueError, match='lacks'):
        repeat.documents(repeat._git('rev-parse', 'refs/heads/damaged').stdout.decode().strip())


def test_a_new_process_reads_the_same_files(store):
    store().update({'a': files('a'), 'b': files('b')})
    assert store().documents() == stored(('a',), ('b',))


def test_blob_names_are_git_object_names(store):
    repeat = store()
    repeat.update({'a': files('a')})
    data = 'ü\n'.encode()
    assert blob_name(data) == repeat._git('hash-object', '--stdin', data=data).stdout.decode().strip()


_KILLED = '''
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from translations.repeat_git import RepeatGit
repeat = RepeatGit(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]), 'vi')
RepeatGit._publish = lambda *args: os._exit(9)
repeat.update({'a': (b'killed\\n', b'k\\n'), 'b': (b'new\\n', b'n\\n')})
'''


def test_a_process_killed_before_the_ref_moves_leaves_the_previous_head(store, setup, tmp_path):
    checkout, parent, _ = setup
    repeat = store()
    head = repeat.update({'a': files('a')})
    result = subprocess.run([sys.executable, '-c', _KILLED, str(TOOLS), str(parent), str(checkout),
                             str(tmp_path / 'build')], env={**os.environ, 'PYTHONDONTWRITEBYTECODE': '1'})
    assert result.returncode == 9
    assert repeat.head() == head
    assert repeat.documents() == stored(('a',))
    assert repeat._git('for-each-ref', repeat.staging_prefix + '*').stdout  # the killed writer's staging ref
    assert repeat.update({'a': files('a'), 'b': files('b')}) is not None
    assert not repeat._git('for-each-ref', repeat.staging_prefix + '*').stdout
    assert repeat.documents() == stored(('a',), ('b',))


def test_another_manifest_is_refused(store):
    repeat = store()
    repeat.update({'a': files('a')})
    other = RepeatGit.__new__(RepeatGit)
    other.__dict__.update(repeat.__dict__, manifest=b'{"schema":2}')
    with pytest.raises(ValueError, match='manifest'):
        other.documents()
    with pytest.raises(ValueError, match='manifest'):
        other.update({'a': files('a')})


def test_a_document_name_and_a_valid_language_are_required(store):
    with pytest.raises(ValueError):
        store().update({'': files('')})
    with pytest.raises(ValueError):
        store('../vi')
