"""Unresolved-reference diagnostics live beside the receipt, verified by hash."""
import json
import threading
from types import SimpleNamespace

import pytest

from translations import compiler_receipt as receipt  # pyright: ignore[reportAttributeAccessIssue]


def _cfg(tmp_path, srcdir=None):
    cache = tmp_path / 'cache'
    cache.mkdir()
    return SimpleNamespace(language='vi', cache_dir=cache, srcdir=srcdir)


ROWS = [{'identity': 'A', 'reference': '../../manual/addons/gone.rst'},
        {'identity': 'B', 'reference': '../../manual/editors/other.rst'},
        {'identity': 'C', 'reference': ''},
        {'identity': 'D', 'reference': 'elsewhere/x.py'},
        {'identity': 'E', 'reference': '../../manual/addons/part.inc'}]


def _scope(partial, inventory):
    return receipt.ReferenceScope('manual', frozenset({'addons/part.inc', 'addons/index.rst'}), partial, inventory,
                                  ('addons',))


@pytest.mark.parametrize('reference,partial,inventory,expected', [
    ('../../manual/editors/other.rst', True, frozenset({'editors/other.rst'}), 'excluded'),
    ('../../manual/editors/nowhere.rst', True, frozenset({'editors/other.rst'}), 'missing'),
    ('../../manual/editors/other.rst', True, None, 'uncertain'),
    ('../../manual/addons/gone.rst', True, None, 'missing'),
    ('../../manual/editors/other.rst', False, None, 'missing'),
    ('../../manual/addons/gone.rst', True, frozenset(), 'missing'),
    ('../../manual/addons/part.inc', True, frozenset(), 'in_scope'),
    ('../../manual/addons/part.inc', False, None, 'in_scope'),
    ('', True, frozenset(), 'uncertain'),
    ('elsewhere/x.py', True, frozenset(), 'invalid'),
    ('../../manual/../x.rst', False, None, 'invalid'),
])
def test_classification(reference, partial, inventory, expected):
    assert _scope(partial, inventory).classify(reference) == expected


def test_outside_the_selected_roots_is_not_automatically_valid():
    scope = receipt.ReferenceScope('manual', frozenset({'editors/preferences/index.rst'}), True,
                                   frozenset({'editors/preferences/index.rst', 'render/index.rst'}))
    assert scope.classify('../../manual/editors/preferences/index.rst') == 'in_scope'
    assert scope.classify('../../manual/render/index.rst') == 'excluded'
    assert scope.classify('../../manual/render/gone.rst') == 'missing'


def test_unchanged_rows_reuse_the_verified_identity_without_io(tmp_path):
    cfg = _cfg(tmp_path)
    first = receipt.write_unresolved(cfg, ROWS)
    assert first['written_bytes'] == first['serialized_bytes'] == first['bytes'] > 0
    path = cfg.cache_dir / first['record']
    mtime = path.stat().st_mtime_ns
    again = receipt.write_unresolved(cfg, ROWS)
    assert again['reused'] and again['sha256'] == first['sha256'] and path.stat().st_mtime_ns == mtime
    assert again['serialized_bytes'] == again['read_bytes'] == again['written_bytes'] == 0
    copy = [dict(row) for row in ROWS]  # equal content, new list: verified against the file
    third = receipt.write_unresolved(cfg, copy)
    assert third['reused'] and third['read_bytes'] == third['bytes'] and third['written_bytes'] == 0
    assert receipt.load_unresolved(cfg.cache_dir, third) == ROWS
    # Full build: every source path absent from the build is a real diagnostic.
    # (no srcdir: part.inc is not known to exist in this build either)
    assert first['classes'] == {'in_scope': 0, 'excluded': 0, 'missing': 3, 'invalid': 1, 'uncertain': 1}


def test_a_replaced_record_is_not_trusted_by_identity(tmp_path):
    cfg = _cfg(tmp_path)
    first = receipt.write_unresolved(cfg, ROWS)
    path = cfg.cache_dir / first['record']
    path.write_bytes(path.read_bytes().replace(b'gone', b'here'))
    again = receipt.write_unresolved(cfg, ROWS)  # same list object, file identity changed
    assert not again['reused'] and again['written_bytes'] == again['bytes']
    assert receipt.load_unresolved(cfg.cache_dir, again) == ROWS


def test_retirement_keeps_named_records(tmp_path):
    cfg = _cfg(tmp_path)
    old = receipt.write_unresolved(cfg, ROWS)
    newer = receipt.write_unresolved(cfg, ROWS[:2])
    newest = receipt.write_unresolved(cfg, ROWS[:1])
    receipt.retire_unresolved(cfg, {newest['record'], newer['record']})
    assert not (cfg.cache_dir / old['record']).exists()
    assert (cfg.cache_dir / newer['record']).is_file() and (cfg.cache_dir / newest['record']).is_file()


def test_tampered_missing_or_unsafe_record_is_refused(tmp_path):
    cfg = _cfg(tmp_path)
    summary = receipt.write_unresolved(cfg, ROWS)
    path = cfg.cache_dir / summary['record']
    path.write_bytes(path.read_bytes().replace(b'gone', b'here'))
    with pytest.raises(RuntimeError):
        receipt.load_unresolved(cfg.cache_dir, summary)
    path.unlink()
    with pytest.raises(FileNotFoundError):
        receipt.load_unresolved(cfg.cache_dir, summary)
    with pytest.raises(RuntimeError):
        receipt.load_unresolved(cfg.cache_dir, dict(summary, record='../escape.json'))


def test_record_count_mismatch_is_refused(tmp_path):
    cfg = _cfg(tmp_path)
    summary = receipt.write_unresolved(cfg, ROWS)
    with pytest.raises(RuntimeError):
        receipt.load_unresolved(cfg.cache_dir, dict(summary, count=summary['count'] + 1))


def test_interrupted_publication_leaves_no_partial_record(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)

    def crash(*args):
        raise OSError('simulated crash before rename')

    monkeypatch.setattr(receipt.os, 'replace', crash)
    with pytest.raises(OSError):
        receipt.write_unresolved(cfg, [dict(row) for row in ROWS])
    assert list(cfg.cache_dir.iterdir()) == []


def test_concurrent_readers_see_a_complete_record(tmp_path):
    cfg = _cfg(tmp_path)
    summary = receipt.write_unresolved(cfg, ROWS)
    errors = []

    def read():
        try:
            for _ in range(50):
                assert receipt.load_unresolved(cfg.cache_dir, summary) == ROWS
        except Exception as exc:  # noqa: BLE001
            errors.append(exc)

    readers = [threading.Thread(target=read) for _ in range(4)]
    for thread in readers:
        thread.start()
    for _ in range(20):
        receipt.write_unresolved(cfg, [dict(row) for row in ROWS])
    for thread in readers:
        thread.join()
    assert errors == []


def test_legacy_receipt_list_is_still_read(tmp_path):
    assert receipt.load_unresolved(tmp_path, ROWS) == ROWS


def test_partial_scope_uses_the_full_source_inventory(tmp_path):
    root = tmp_path / 'project'
    (root / 'tools' / 'common').mkdir(parents=True)
    (root / 'tools' / 'common' / 'build_config.py').write_text('')
    (root / 'tests' / 'manual' / 'addons').mkdir(parents=True)
    (root / 'tests' / 'manual' / 'addons' / 'part.inc').write_text('')
    (root / 'tests' / 'locale').mkdir(parents=True)
    (root / 'config.py').write_text('TEST_MODE = True\n')
    cfg = _cfg(tmp_path, srcdir=root / 'tests' / 'manual')
    summary = receipt.write_unresolved(cfg, [dict(row) for row in ROWS])
    assert summary['partial_scope'] is True and summary['full_inventory'] is False
    assert summary['classes'] == {'in_scope': 1, 'excluded': 0, 'missing': 1, 'invalid': 1, 'uncertain': 2}
    (root / 'tests' / 'full_source_inventory.json').write_text(json.dumps(
        {'schema': 1, 'files': ['editors/other.rst', 'addons/part.inc']}))
    cfg = SimpleNamespace(language='fr', cache_dir=cfg.cache_dir, srcdir=cfg.srcdir)
    summary = receipt.write_unresolved(cfg, [dict(row) for row in ROWS])
    assert summary['full_inventory'] is True
    assert summary['classes'] == {'in_scope': 1, 'excluded': 1, 'missing': 1, 'invalid': 1, 'uncertain': 1}
    assert json.loads((cfg.cache_dir / summary['record']).read_text())['rows'] == ROWS
