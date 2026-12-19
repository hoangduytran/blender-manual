"""The one durability helper (owner 18:52 UTC): policies, F_FULLFSYNC, fallback, single owner."""

import ast
import errno
import fcntl
import os
from pathlib import Path
import re
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
from common import durability  # noqa: E402


@pytest.fixture
def calls(monkeypatch, tmp_path):
    made = []
    monkeypatch.setattr(durability.os, 'fsync', lambda fd: made.append('fsync'))
    path = tmp_path / 'file'
    path.write_bytes(b'x')
    fd = os.open(path, os.O_RDONLY)
    yield made, fd
    os.close(fd)


def test_standard_is_the_default_and_uses_fsync(calls, monkeypatch):
    made, fd = calls
    monkeypatch.delenv(durability.ENV_DURABILITY, raising=False)
    monkeypatch.setattr(durability.fcntl, 'fcntl', lambda *a: made.append('full'))
    durability.sync_fd(fd)
    assert durability.policy() == 'standard' and made == ['fsync']


@pytest.mark.skipif(not hasattr(fcntl, 'F_FULLFSYNC'), reason='F_FULLFSYNC is macOS only')
def test_strict_asks_the_drive_to_flush_its_cache(calls, monkeypatch):
    made, fd = calls
    monkeypatch.setenv(durability.ENV_DURABILITY, 'strict')
    monkeypatch.setattr(durability.fcntl, 'fcntl', lambda fd, op: made.append(op))
    durability.sync_fd(fd)
    assert made == [fcntl.F_FULLFSYNC]


@pytest.mark.skipif(not hasattr(fcntl, 'F_FULLFSYNC'), reason='F_FULLFSYNC is macOS only')
def test_strict_really_flushes_a_real_file(tmp_path, monkeypatch):
    monkeypatch.setenv(durability.ENV_DURABILITY, 'strict')
    with open(tmp_path / 'file', 'wb') as stream:
        stream.write(b'data')
        stream.flush()
        durability.sync_fd(stream.fileno())


@pytest.mark.skipif(not hasattr(fcntl, 'F_FULLFSYNC'), reason='F_FULLFSYNC is macOS only')
@pytest.mark.parametrize('code', [errno.EINVAL, errno.ENOTSUP, errno.ENOTTY])
def test_a_declined_full_flush_falls_back_to_fsync(calls, monkeypatch, code):
    made, fd = calls
    monkeypatch.setenv(durability.ENV_DURABILITY, 'strict')

    def declined(*args):
        raise OSError(code, os.strerror(code))

    monkeypatch.setattr(durability.fcntl, 'fcntl', declined)
    durability.sync_fd(fd)
    assert made == ['fsync']


@pytest.mark.skipif(not hasattr(fcntl, 'F_FULLFSYNC'), reason='F_FULLFSYNC is macOS only')
def test_a_failed_full_flush_is_not_hidden(calls, monkeypatch):
    made, fd = calls
    monkeypatch.setenv(durability.ENV_DURABILITY, 'strict')

    def failed(*args):
        raise OSError(errno.EIO, 'I/O error')

    monkeypatch.setattr(durability.fcntl, 'fcntl', failed)
    with pytest.raises(OSError) as raised:
        durability.sync_fd(fd)
    assert raised.value.errno == errno.EIO and made == []


def test_an_unknown_policy_is_an_error(monkeypatch):
    monkeypatch.setenv(durability.ENV_DURABILITY, 'fast')
    with pytest.raises(ValueError):
        durability.policy()


def test_no_other_module_syncs_on_its_own():
    """One owner of the policy: production code calls sync_fd, not os.fsync."""
    allowed = {ROOT / 'tools/common/durability.py'}
    found = [str(path.relative_to(ROOT)) for folder in ('tools', 'build_files')
             for path in (ROOT / folder).rglob('*.py')
             if path not in allowed and re.search(r'\bos\.fsync\(|\bF_FULLFSYNC\b', path.read_text(encoding='utf-8'))]
    assert found == []


# Functions that rename files into place without a sync of their own, and why
# (reviews of 8cf1ce807 and 2b59f799b). The check is per function, so one
# durable write in a module cannot hide another that is not. Every other
# function that renames must itself call the helper (``sync_fd``,
# ``sync_directory``) or one of its documented wrappers. A call of
# ``durability.replace_file`` with ``durable=False`` or ``sync_parent=False``
# is such a rename.
NOT_SYNCED_HERE = {
    # Durable, with the syncs split between functions:
    'tools/translations/mihr_english.py::_replace':
        'data synced by _stage; publish_edit syncs each directory after the renames',
    'tools/translations/mihr_multi_render.py::_publish':
        'data synced by _write_stage/_sync; the caller syncs each directory (sync_directory)',
    'tools/translations/mihr_authoritative.py::_write_owned':
        'publish_authoritative syncs every output directory (sync_directory) before verification',
    'tools/translations/mihr_fragment.py::publish_page':
        'early fragment page; publish_authoritative syncs its directory before the receipt',
    'tools/translations/prewarmed_sphinx.py::handle_page':
        "native translated page; NativeProof.finish syncs each page's directory before acknowledgement",
    'tools/resources/images.py::atomic_copy':
        'data synced; directory entry not: every reuse re-verifies the copy signature (prepared_tree.sync_shared, '
        '_verify_shared_files) or content (actual-static worker), so a lost rename is copied again '
        '(test_prepared_tree.SharedCopyRecoveryTests)',
    'tools/resources/images.py::set_link':
        'a symbolic link to the shared folder; the manifest written after it is durable',
    # Deliberately not durable: regenerated or verified on use.
    'tools/search/heading_cache.py::cached_sections':
        'section-range cache; an unreadable cache is discarded and each record is verified against its RST signature',
    'tools/common/build_config.py::to_json':
        'configuration snapshot, rewritten by every invocation before its children read it',
    'build_files/extensions/repeatable_builder.py::_write_text_atomic':
        'REPEAT QA report, rewritten with the catalogue',
    # Tools outside LiveHTML and the managed build:
    'tools/reduced_manual/fixture.py::copy_if_changed': 'test-fixture preparation',
    'tools/reduced_manual/fixture.py::_sync_implementation': 'test-fixture preparation',
    'tools/reduced_manual/fixture.py::write_source_inventory': 'test-fixture preparation',
    'tools/reduced_manual/fixture.py::_sync_sources': 'test-fixture preparation',
    'tools/reduced_manual/fixture.py::_write_manifest': 'test-fixture preparation',
    'tools/utils_maintenance/image_optimize.py::exec': 'upstream maintenance script',
    'tools/utils_maintenance/update_screenshots.py::move_old_to_preview': 'upstream maintenance script',
}
# A rename is durable only once its directory is synced: a file sync alone
# (``sync_fd``) does not count (review of 0cd0b3d26). These calls sync the
# directory themselves (``fsync_path`` only with ``directory=True``).
DIRECTORY_SYNCS = {'sync_directory', 'durable_json', '_write_po_snapshot', 'atomic_json', 'write_po_atomic'}
# Keywords of ``durability.replace_file`` that, given as ``False``, leave the rename unsynced.
_UNSYNCED_REPLACE_KEYWORDS = {'durable', 'sync_parent'}


def _syncs_directory(call) -> bool:
    name = _call_name(call)
    if name == 'replace_file':
        return not _unsynced_replace(call)
    return name in DIRECTORY_SYNCS or name == 'fsync_path' and any(
        keyword.arg == 'directory' and getattr(keyword.value, 'value', False) is True for keyword in call.keywords)


def _unsynced_replace(call) -> bool:
    return _call_name(call) == 'replace_file' and any(
        keyword.arg in _UNSYNCED_REPLACE_KEYWORDS and isinstance(keyword.value, ast.Constant)
        and keyword.value.value is False for keyword in call.keywords)


def _call_name(call):
    func = call.func
    return func.attr if isinstance(func, ast.Attribute) else func.id if isinstance(func, ast.Name) else None


def _renames(call) -> bool:
    """``os.replace``/``os.rename``, ``Path.rename``, or ``Path.replace(target)`` (not ``str``/``dataclasses``)."""
    if _unsynced_replace(call):
        return True
    func = call.func
    if not isinstance(func, ast.Attribute):
        return False
    if func.attr == 'rename':
        return True
    if func.attr != 'replace' or isinstance(func.value, ast.Constant):
        return False
    if isinstance(func.value, ast.Name) and func.value.id in {'os', 'dataclasses'}:
        return func.value.id == 'os'
    return len(call.args) == 1 and not call.keywords and not isinstance(call.args[0], ast.Constant)


def _unsynced_renames():
    found = {}
    for folder in ('tools', 'build_files'):
        for path in sorted((ROOT / folder).rglob('*.py')):
            tree = ast.parse(path.read_text(encoding='utf-8'))
            for function in ast.walk(tree):
                if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                nested = {id(node) for inner in ast.walk(function) if inner is not function
                          and isinstance(inner, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
                          for node in ast.walk(inner)}
                calls = [node for node in ast.walk(function) if isinstance(node, ast.Call) and id(node) not in nested]
                if any(_renames(call) for call in calls) and not any(_syncs_directory(call) for call in calls):
                    found[f'{path.relative_to(ROOT)}::{function.name}'] = [
                        call.lineno for call in calls if _renames(call)]
    return found


def test_every_function_that_renames_files_into_place_syncs_or_is_classified():
    assert sorted(set(_unsynced_renames()) - set(NOT_SYNCED_HERE)) == []


def test_the_classified_functions_still_rename_without_a_sync():
    """A classification whose function was changed or removed must be revisited."""
    assert sorted(set(NOT_SYNCED_HERE) - set(_unsynced_renames())) == []


def test_the_per_function_check_sees_a_rename_beside_a_durable_write(tmp_path):
    """Review of 2b59f799b: a module-level check let one durable call hide another rename."""
    module = ast.parse(
        'import os\n'
        'def durable(a, b):\n    sync_fd(1)\n    os.replace(a, b)\n    sync_directory(b.parent)\n'
        'def not_durable(a, b):\n    os.replace(a, b)\n'
        'def file_only(a, b):\n    sync_fd(1)\n    os.replace(a, b)\n'
        'def file_path_only(a, b):\n    fsync_path(a)\n    os.replace(a, b)\n'
        'def path_directory(a, b):\n    os.replace(a, b)\n    fsync_path(b.parent, directory=True)\n'
        'def copy(c):\n    return dataclasses.replace(c, x=1)\n')
    renaming = [function.name for function in module.body if isinstance(function, ast.FunctionDef)
                and any(_renames(call) for call in ast.walk(function) if isinstance(call, ast.Call))
                and not any(_syncs_directory(call) for call in ast.walk(function) if isinstance(call, ast.Call))]
    # Review of 0cd0b3d26: a file sync beside a bare rename is not enough.
    assert renaming == ['not_durable', 'file_only', 'file_path_only']


def test_the_opt_in_trace_records_each_sync(tmp_path, monkeypatch):
    trace = tmp_path / 'syncs.log'
    monkeypatch.setenv(durability.ENV_DURABILITY_TRACE, str(trace))
    monkeypatch.delenv(durability.ENV_DURABILITY, raising=False)
    with open(tmp_path / 'file', 'wb') as stream:
        stream.write(b'x')
        stream.flush()
        durability.sync_fd(stream.fileno())
    durability.sync_directory(tmp_path)
    lines = trace.read_text().splitlines()
    assert len(lines) == 2 and all(line.split()[2] == 'standard' for line in lines)
    assert lines[0].split()[4].startswith('test_durability.py:')


def test_a_refused_trace_write_does_not_change_the_sync(tmp_path, monkeypatch):
    """Resource generation forbids writes outside its scratch folder with an audit hook."""
    monkeypatch.setenv(durability.ENV_DURABILITY_TRACE, str(tmp_path / 'syncs.log'))
    real_open = os.open

    def forbidden(path, flags, *args):
        if str(path).endswith('syncs.log'):
            raise RuntimeError('Forbidden write in resource generation')
        return real_open(path, flags, *args)

    monkeypatch.setattr(durability.os, 'open', forbidden)
    with open(tmp_path / 'file', 'wb') as stream:
        stream.write(b'x')
        stream.flush()
        durability.sync_fd(stream.fileno())
    assert not (tmp_path / 'syncs.log').exists()


def test_git_flushes_the_packs_and_refs_it_writes_under_our_config(tmp_path):
    """Environment Git no longer re-syncs Git's own files: Git flushes them (trace2 counts each flush).

    Without ``core.fsync`` Git flushes nothing, so this fails if the setting is
    ever dropped from ``GIT_CONFIG``.
    """
    import subprocess

    from translations.git_commands import run_git

    repo = tmp_path / 'r.git'
    subprocess.run(['git', 'init', '-q', '--bare', str(repo)], check=True)
    blobs = b''.join(b'blob\nmark :%d\ndata 4\n%04d\n' % (i + 1, i) for i in range(3))
    stream = blobs + b'commit refs/heads/x\ncommitter a <a> 0 +0000\ndata 1\nx\n' + b''.join(
        b'M 100644 :%d f%d\n' % (i + 1, i) for i in range(3)) + b'\n'

    def flushes(*args, data=None, config=()):
        trace = tmp_path / 'trace'
        trace.unlink(missing_ok=True)
        run_git(repo, args, data=data, config=config, env={'GIT_TRACE2_PERF': str(trace)})
        counts = re.findall(r'\| fsync +\| name:hardware-flush value:(\d+)', trace.read_text())
        return int(counts[-1]) if counts else 0

    # pack, its index and the ref
    assert flushes('fast-import', '--quiet', data=stream, config=('fastimport.unpackLimit=0',)) >= 3
    assert flushes('update-ref', '--no-deref', 'refs/pin/a', 'refs/heads/x', '0' * 40) >= 1
    assert flushes('update-ref', '--no-deref', 'refs/pin/b', 'refs/heads/x', '0' * 40,
                   config=('core.fsync=none',)) == 0


def _syncs(monkeypatch):
    made = []
    monkeypatch.setattr(durability, 'sync_fd', lambda fd: made.append('file'))
    monkeypatch.setattr(durability, 'sync_directory', lambda path: made.append('directory'))
    return made


@pytest.mark.parametrize(('options', 'expected'), [
    ({}, ['file', 'directory']),
    ({'sync_parent': False}, ['file']),
    ({'durable': False}, []),
])
def test_replace_file_syncs_as_asked(tmp_path, monkeypatch, options, expected):
    made = _syncs(monkeypatch)
    target = tmp_path / 'record'
    durability.replace_file(target, b'new', **options)
    assert target.read_bytes() == b'new' and made == expected and os.listdir(tmp_path) == ['record']


def test_replace_file_modes_and_writer(tmp_path):
    """Private by default (``mkstemp``); ``OPEN_FILE_MODE`` as ``open()`` creates (the umask decides)."""
    private, shared = tmp_path / 'private', tmp_path / 'shared'
    durability.replace_file(private, lambda stream: stream.write(b'streamed'), durable=False)
    umask = os.umask(0o022)
    try:
        durability.replace_file(shared, b'x', durable=False, mode=durability.OPEN_FILE_MODE)
    finally:
        os.umask(umask)
    assert private.read_bytes() == b'streamed'
    assert private.stat().st_mode & 0o777 == 0o600 and shared.stat().st_mode & 0o777 == 0o644


@pytest.mark.parametrize('mode', [None, durability.OPEN_FILE_MODE])
def test_replace_file_failure_keeps_the_target_and_removes_the_temporary(tmp_path, monkeypatch, mode):
    target = tmp_path / 'record'
    target.write_bytes(b'old')
    monkeypatch.setattr(durability.os, 'replace', lambda *a: (_ for _ in ()).throw(PermissionError('injected')))
    with pytest.raises(PermissionError, match='injected'):
        durability.replace_file(target, b'new', mode=mode)
    assert target.read_bytes() == b'old' and os.listdir(tmp_path) == ['record']


def test_durable_json_is_canonical_skips_identical_bytes_and_refuses_a_link(tmp_path, monkeypatch):
    target = tmp_path / 'sub' / 'record.json'
    durability.durable_json(target, {'b': 1, 'a': 'é'})
    assert target.read_bytes() == b'{"a":"\\u00e9","b":1}\n'
    made = _syncs(monkeypatch)
    durability.durable_json(target, {'a': 'é', 'b': 1})
    assert made == []
    link = tmp_path / 'link.json'
    link.symlink_to(target)
    with pytest.raises(RuntimeError, match='Linked'):
        durability.durable_json(link, {})
