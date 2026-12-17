"""Unresolved-reference diagnostics live beside the receipt, verified by hash."""
import json
from types import SimpleNamespace

import pytest

from translations import compiler_receipt as receipt


def _cfg(tmp_path, srcdir=None):
    cache = tmp_path / 'cache'
    cache.mkdir()
    return SimpleNamespace(language='vi', cache_dir=cache, srcdir=srcdir)


ROWS = [{'identity': 'A', 'reference': '../../manual/addons/gone.rst'},
        {'identity': 'B', 'reference': '../../manual/editors/other.rst'},
        {'identity': 'C', 'reference': ''},
        {'identity': 'D', 'reference': 'elsewhere/x.py'}]


@pytest.mark.parametrize('reference,roots,partial,expected', [
    ('../../manual/editors/other.rst', ('addons',), True, 'outside_scope'),
    ('../../manual/addons/gone.rst', ('addons',), True, 'missing'),
    ('../../manual/editors/other.rst', (), False, 'missing'),
    ('', ('addons',), True, 'no_location'),
    ('elsewhere/x.py', ('addons',), True, 'invalid'),
    ('../../manual/contribute/manual/index.rst', ('addons',), True, 'outside_scope'),
])
def test_classification(reference, roots, partial, expected):
    assert receipt.classify_reference(reference, 'manual', roots, partial) == expected


def test_record_is_reused_verified_and_retired(tmp_path):
    cfg = _cfg(tmp_path)
    first = receipt.write_unresolved(cfg, ROWS)
    path = cfg.cache_dir / first['record']
    mtime = path.stat().st_mtime_ns
    again = receipt.write_unresolved(cfg, ROWS)
    assert again['reused'] and again['sha256'] == first['sha256'] and path.stat().st_mtime_ns == mtime
    assert receipt.load_unresolved(cfg.cache_dir, again) == ROWS
    # Full build (no declared partial scope): every document-looking path is a real diagnostic.
    assert first['classes'] == {'outside_scope': 0, 'missing': 2, 'no_location': 1, 'invalid': 1}
    changed = receipt.write_unresolved(cfg, ROWS[:1])
    receipt.retire_unresolved(cfg, changed['record'])
    assert not path.exists() and (cfg.cache_dir / changed['record']).is_file()


def test_tampered_or_missing_record_is_refused(tmp_path):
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


def test_legacy_receipt_list_is_still_read(tmp_path):
    assert receipt.load_unresolved(tmp_path, ROWS) == ROWS


def test_partial_scope_is_declared_by_the_layout(tmp_path):
    root = tmp_path / 'project'
    (root / 'tools' / 'common').mkdir(parents=True)
    (root / 'tools' / 'common' / 'build_config.py').write_text('')
    (root / 'tests' / 'manual' / 'addons').mkdir(parents=True)
    (root / 'tests' / 'locale').mkdir(parents=True)
    (root / 'config.py').write_text('TEST_MODE = True\n')
    cfg = _cfg(tmp_path, srcdir=root / 'tests' / 'manual')
    summary = receipt.write_unresolved(cfg, ROWS)
    assert summary['partial_scope'] is True
    assert summary['classes'] == {'outside_scope': 1, 'missing': 1, 'no_location': 1, 'invalid': 1}
    assert json.loads((cfg.cache_dir / summary['record']).read_text())['rows'] == ROWS
