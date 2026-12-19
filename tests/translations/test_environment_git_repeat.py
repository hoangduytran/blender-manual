"""REPEAT JSON inside each environment commit (REPEAT-JSON.md §4 and §5, step 2).

The REPEAT files belong to the environment commit beside them: the commit a
receipt pin names carries exactly that generation's records, and pins,
retention and recovery need nothing of their own.
"""

from pathlib import Path
import pickle
import shutil
import sys
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXTENSIONS = ROOT / 'build_files' / 'extensions'
if str(EXTENSIONS) not in sys.path:
    sys.path.insert(0, str(EXTENSIONS))

from repeatable_record import RepeatableRecord  # noqa: E402
from translations.environment_git import (  # noqa: E402
    REPEAT_ENGLISH, REPEAT_MANIFEST, REPEAT_TRANSLATIONS, EnvironmentGit, _repeat_key, _stamp,
)

pytestmark = pytest.mark.skipif(shutil.which('git') is None, reason='Git is required for the private store')


def record(doc, line, msgid, msgstr, language='vi', ordinal=None):
    return RepeatableRecord(docname=doc, source_path=f'manual/{doc}.rst', source_line=line, node_tagname='title',
                            msgid=msgid, msgstr=msgstr, html_page=f'/{language}/{doc}.html', section_id='s',
                            ordinal=line if ordinal is None else ordinal)


def records(language='vi', one='Một'):
    return {'one': (record('one', 1, 'One', one, language),),
            'two': (record('two', 1, 'Two', f'{language}-two', language), record('two', 4, 'Mask', 'M', language))}


@pytest.fixture
def workspace(tmp_path):
    checkout = tmp_path / 'checkout'
    (checkout / 'build_files').mkdir(parents=True)
    # The store imports the record classes and the codec from the checkout's extensions.
    (checkout / 'build_files' / 'extensions').symlink_to(EXTENSIONS)
    build = checkout / 'build'
    build.mkdir()

    def native(language, all_docs, store_records):
        path = build / f'{language}.pickle'
        env = SimpleNamespace(all_docs=all_docs, dependencies={})
        if store_records is not None:
            env.repeatable_records = store_records
        path.write_bytes(pickle.dumps(env))
        return EnvironmentGit(tmp_path / 'private', checkout, build, language), path
    return native


def stored(store, revision):
    return {doc: tuple(items) for doc, items in store.repeat_records(revision).items()}


def tree(store, revision):
    return store._git('ls-tree', '-r', '--name-only', revision, '--', 'repeat/').stdout.decode().split()


def test_a_bootstrap_stores_the_records_of_its_generation(workspace):
    store, native = workspace('vi', {'one': 1, 'two': 2}, records())
    first, _ = store.bootstrap(native)
    assert store.work['repeat_encoded'] == 2 and store.work['repeat_reused'] == 0
    assert stored(store, first) == records()
    assert REPEAT_MANIFEST in tree(store, first)


def test_only_re_read_documents_are_encoded_and_older_commits_keep_their_records(workspace):
    store, native = workspace('vi', {'one': 1, 'two': 2}, records())
    first, _ = store.bootstrap(native)
    # A PO change re-read 'one': its read time and its translation changed.
    store, native = workspace('vi', {'one': 5, 'two': 2}, records(one='Một (mới)'))
    second, _ = store.bootstrap(native)
    assert store.work['repeat_encoded'] == 1 and store.work['repeat_reused'] == 1
    assert stored(store, second) == records(one='Một (mới)')
    # Negative control for a stale generation: the earlier commit (a pin of
    # the earlier generation) still gives the earlier records, never the head's.
    assert stored(store, first) == records()
    changed = store._git('diff-tree', '-r', '--name-only', first, second, '--', 'repeat/').stdout.decode().split()
    assert changed == [REPEAT_TRANSLATIONS + _repeat_key('one')]


def test_an_environment_update_carries_the_records_unchanged(workspace):
    store, native = workspace('vi', {'one': 1, 'two': 2}, records())
    first, _ = store.bootstrap(native)
    stamp = _stamp(native)
    revision, _ = store.update(stamp, stamp, {'one': 3}, compiler={'generation': 1}, serving=None)
    assert stored(store, revision) == records()
    assert tree(store, revision) == tree(store, first)


def test_a_deleted_document_loses_its_files(workspace):
    store, native = workspace('vi', {'one': 1, 'two': 2}, records())
    store.bootstrap(native)
    store, native = workspace('vi', {'one': 1}, {'one': records()['one']})
    second, _ = store.bootstrap(native)
    assert stored(store, second) == {'one': records()['one']}
    assert not any(_repeat_key('two') in path for path in tree(store, second))


def test_languages_share_the_english_blob(workspace):
    vi, vi_native = workspace('vi', {'one': 1, 'two': 2}, records('vi'))
    fr, fr_native = workspace('fr', {'one': 1, 'two': 2}, records('fr', one='Un'))
    vi_head, _ = vi.bootstrap(vi_native)
    fr_head, _ = fr.bootstrap(fr_native)
    path = REPEAT_ENGLISH + _repeat_key('two')
    assert vi._git('rev-parse', f'{vi_head}:{path}').stdout == fr._git('rev-parse', f'{fr_head}:{path}').stdout
    assert stored(fr, fr_head) == records('fr', one='Un')


def test_english_has_no_repeat_files(workspace):
    store, native = workspace('en', {'one': 1}, None)
    revision, _ = store.bootstrap(native)
    assert tree(store, revision) == [] and store.repeat_records(revision) == {}


def test_another_codec_schema_is_encoded_again(workspace, monkeypatch):
    store, native = workspace('vi', {'one': 1, 'two': 2}, records())
    store.bootstrap(native)
    import repeatable_json
    monkeypatch.setattr(repeatable_json, 'REPEAT_JSON_SCHEMA_VERSION', repeatable_json.REPEAT_JSON_SCHEMA_VERSION + 1)
    store, native = workspace('vi', {'one': 1, 'two': 2}, records())
    store.bootstrap(native)
    assert store.work['repeat_encoded'] == 2 and store.work['repeat_reused'] == 0


def test_a_document_without_its_translation_file_is_refused(workspace):
    store, native = workspace('vi', {'one': 1, 'two': 2}, records())
    head, _ = store.bootstrap(native)
    result = store._git('fast-import', '--quiet', '--done', data=(
        f'commit refs/heads/damaged\ncommitter x <x> 0 +0000\ndata 1\nx\nfrom {head}\n'
        f'D {REPEAT_TRANSLATIONS}{_repeat_key("one")}\ndone\n').encode())
    assert not result.returncode
    damaged = store._git('rev-parse', 'refs/heads/damaged').stdout.decode().strip()
    with pytest.raises(ValueError, match='lacks'):
        store.repeat_records(damaged)


@pytest.mark.parametrize('commit', ['update', 'commit_authoritative'])
def test_a_mihr_commit_encodes_its_documents_records_so_reuse_never_carries_stale_ones(workspace, commit):
    """Every commit that writes a freshness record writes the REPEAT files from the same environment.

    Had a MIHR publication changed a record without the REPEAT check, the
    commit still holds the environment's records, and a later bootstrap that
    reuses the files of an unchanged freshness reuses those. Negative
    control: a commit without them leaves the stale files to be reused.
    """
    store, native = workspace('vi', {'one': 1, 'two': 2}, records())
    first, _ = store.bootstrap(native)
    changed = records(one='Một (MIHR)')
    stamp = _stamp(native)

    def mihr(repeat):
        if commit == 'update':
            return store.update(stamp, stamp, {'one': 3}, compiler={'generation': 1}, repeat=repeat)[0]
        return store.commit_authoritative(None, stamp, {'one': 3}, compiler={'generation': 1}, serving=None,
                                          repeat=repeat)[0]
    revision = mihr({'one': changed['one']})
    assert stored(store, revision) == changed
    # The native environment after that publication: 'one' read at 3, as the commit says.
    store, native = workspace('vi', {'one': 3, 'two': 2}, changed)
    bootstrapped, _ = store.bootstrap(native)
    assert store.work['repeat_reused'] == 2
    assert stored(store, bootstrapped) == changed


def test_negative_control_a_mihr_commit_without_records_leaves_them_stale(workspace):
    store, native = workspace('vi', {'one': 1, 'two': 2}, records())
    store.bootstrap(native)
    stamp = _stamp(native)
    store.update(stamp, stamp, {'one': 3}, compiler={'generation': 1})
    changed = records(one='Một (MIHR)')
    store, native = workspace('vi', {'one': 3, 'two': 2}, changed)
    bootstrapped, _ = store.bootstrap(native)
    assert stored(store, bootstrapped) == records()  # stale: why every MIHR commit passes its records


def test_a_mihr_commit_removes_the_files_of_a_document_without_records(workspace):
    store, native = workspace('vi', {'one': 1, 'two': 2}, records())
    store.bootstrap(native)
    stamp = _stamp(native)
    revision, _ = store.update(stamp, stamp, {'one': 3}, compiler={'generation': 1}, repeat={'one': ()})
    assert stored(store, revision) == {'two': records()['two']}
