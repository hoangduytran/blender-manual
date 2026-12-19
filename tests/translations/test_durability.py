"""The one durability helper (owner 18:52 UTC): policies, F_FULLFSYNC, fallback, single owner."""

import errno
import hashlib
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


# Every function that renames a file into place is catalogued, with whether it
# syncs its directory and why it is not ``replace_file``, in the one rename
# catalogue: tests/architecture/test_architecture.py ``RENAMES`` (check d).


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


def test_replace_file_exact_permissions_and_a_cancelled_replacement(tmp_path, monkeypatch):
    """``permissions`` ignores the umask (the MIHR writers keep the replaced file's bits); ``False`` cancels."""
    target = tmp_path / 'page.html'
    target.write_bytes(b'old')
    umask = os.umask(0o022)
    try:
        assert durability.replace_file(target, b'new', durable=False, permissions=0o664)
    finally:
        os.umask(umask)
    assert target.read_bytes() == b'new' and target.stat().st_mode & 0o777 == 0o664
    made = _syncs(monkeypatch)
    assert not durability.replace_file(target, b'newer', sync_parent=False, before_replace=lambda: False)
    # The data was synced before the check; nothing was renamed and no temporary is left.
    assert target.read_bytes() == b'new' and made == ['file'] and os.listdir(tmp_path) == ['page.html']


_KILLED_WRITE = '''
import os, signal, sys
sys.path.insert(0, sys.argv[1])
from common import durability
durability.replace_file(sys.argv[2], lambda stream: (stream.write(b"partial"), os.kill(os.getpid(), signal.SIGKILL)),
                        durable=False, mode=durability.OPEN_FILE_MODE)
'''


def _killed_write(target):
    """A process killed during ``replace_file``: the target is untouched and its temporary left behind."""
    import subprocess
    before = set(os.listdir(target.parent))
    result = subprocess.run([sys.executable, '-c', _KILLED_WRITE, str(ROOT / 'tools'), str(target)], check=False)
    assert result.returncode == -9
    orphans = sorted(set(os.listdir(target.parent)) - before)
    assert len(orphans) == 1 and re.fullmatch(re.escape(target.name) + r'\.[0-9a-f]{16}', orphans[0])
    return orphans[0]


def test_the_next_write_removes_the_temporary_of_a_killed_writer(tmp_path):
    """Review of ab537aa55 §1.4: a SIGKILL leaves a random-named temporary; the owner's next write removes it.

    Only names of the owner's own pattern in that directory are removed. Negative
    control: without ``remove_stale`` the orphan stays.
    """
    target = tmp_path / 'repeatable.po'
    target.write_bytes(b'old')
    keep = ['repeatable.po.backup', 'other.po.0123456789abcdef', 'repeatable.po.0123456789abcdeg']
    for name in keep:
        (tmp_path / name).write_bytes(b'x')
    orphan = _killed_write(target)
    assert target.read_bytes() == b'old'
    durability.replace_file(target, b'v2', durable=False, mode=durability.OPEN_FILE_MODE)
    assert (tmp_path / orphan).exists()                     # negative control: not removed without remove_stale
    durability.replace_file(target, b'v3', durable=False, mode=durability.OPEN_FILE_MODE, remove_stale=True)
    assert target.read_bytes() == b'v3' and sorted(os.listdir(tmp_path)) == sorted(keep + ['repeatable.po'])
    with pytest.raises(ValueError):
        durability.replace_file(target, b'v4', remove_stale=True)   # only _create_temporary names are known


def test_the_single_writer_owners_remove_their_stale_temporaries(tmp_path):
    """The REPEAT report (served build/<lang>/ output, one Sphinx build per outdir) opts in."""
    import repeatable_builder  # build_files/extensions is on the path (tests/conftest.py)

    report = tmp_path / 'repeatable.po'
    orphan = _killed_write(report)
    repeatable_builder._write_text_atomic('report', report)
    assert report.read_text() == 'report' and not (tmp_path / orphan).exists()


def test_an_owned_mihr_output_keeps_its_bits_and_a_concurrent_change_is_refused(tmp_path):
    """``mihr_authoritative._write_owned`` through ``replace_file``: exact bits, no rename over a changed file."""
    from translations import mihr_authoritative

    output = tmp_path / 'doc.doctree'
    output.write_bytes(b'old')
    output.chmod(0o664)
    before = durability.file_version(output)
    after = mihr_authoritative._write_owned(output, before, lambda out: out.write(b'new'))
    assert output.read_bytes() == b'new' and output.stat().st_mode & 0o777 == 0o664
    assert after == durability.file_version(output) and os.listdir(tmp_path) == ['doc.doctree']

    def write_while_another_writer_replaces(out):
        out.write(b'mine')
        (tmp_path / 'other').write_bytes(b'theirs')
        os.replace(tmp_path / 'other', output)

    with pytest.raises(RuntimeError, match='changed before publication'):
        mihr_authoritative._write_owned(output, after, write_while_another_writer_replaces)
    assert output.read_bytes() == b'theirs' and os.listdir(tmp_path) == ['doc.doctree']


def test_an_early_fragment_page_is_not_published_over_a_changed_proof(tmp_path):
    """``FragmentRender.publish_page``: ``_proof_unchanged`` decides, after the sync and before the rename."""
    from types import SimpleNamespace
    from unittest import mock

    from translations import mihr_fragment
    from translations.mihr_keys import OutputKey

    page = tmp_path / 'doc.html'
    page.write_bytes(b'old')
    page.chmod(0o644)
    render = object.__new__(mihr_fragment.FragmentRender)
    render.proof, render.published = SimpleNamespace(outputs={OutputKey.HTML: page}), None
    with mock.patch.object(mihr_fragment, '_proof_unchanged', return_value=False):
        assert render.publish_page(b'early') is False
    assert page.read_bytes() == b'old' and render.published is None and os.listdir(tmp_path) == ['doc.html']
    with mock.patch.object(mihr_fragment, '_proof_unchanged', return_value=True):
        assert render.publish_page(b'early') is True
    assert page.read_bytes() == b'early' and page.stat().st_mode & 0o777 == 0o644
    assert render.published == (durability.file_version(page), hashlib.sha256(b'early').digest())


def _staged_mihr_output(tmp_path, data):
    """``mihr_multi_render._write_stage``: a staged copy of ``doc.doctree`` holding *data*, and its target."""
    from translations import mihr_multi_render
    from translations.mihr_profile import RenderProfile

    output = tmp_path / 'doc.doctree'
    if not output.exists():
        output.write_bytes(b'old')
        output.chmod(0o664)
    stage = tmp_path / 'stage'
    stage.mkdir(exist_ok=True)
    staged = stage / 'tree'
    mihr_multi_render._write_stage(staged, output, lambda out: out.write(data), RenderProfile(stage))
    return staged, output


def test_a_published_mihr_output_keeps_its_bits_and_a_concurrent_change_is_refused(tmp_path):
    """CP8 C3b port of the ``_write_owned`` test to the multi lane: ``_write_stage`` then ``_publish``.

    Exact bits and mode, a rename only over the version the proof recorded; a
    file another writer replaced meanwhile is neither overwritten nor removed.
    """
    from translations import mihr_multi_render

    staged, output = _staged_mihr_output(tmp_path, b'new')
    before = durability.file_version(output)
    assert staged.stat().st_mode & 0o777 == 0o664
    after = mihr_multi_render._publish(staged, output, before)
    assert output.read_bytes() == b'new' and output.stat().st_mode & 0o777 == 0o664
    assert after == durability.file_version(output) and sorted(os.listdir(tmp_path)) == ['doc.doctree', 'stage']
    assert os.listdir(tmp_path / 'stage') == []

    staged, _ = _staged_mihr_output(tmp_path, b'mine')
    (tmp_path / 'other').write_bytes(b'theirs')
    os.replace(tmp_path / 'other', output)
    with pytest.raises(RuntimeError, match='Unexpected destination revision'):
        mihr_multi_render._publish(staged, output, after)
    assert output.read_bytes() == b'theirs' and staged.read_bytes() == b'mine'


def test_a_staged_mihr_output_is_not_published_over_a_changed_proof_or_from_another_device(tmp_path):
    """CP8 C3b port of the early-fragment test: ``_publish`` refuses a target the proof no longer describes.

    The proof records the target's version (``before``); a different recorded
    version, or a stage on another device than that version (no atomic
    rename), is refused before the rename, and the target keeps its bytes.
    """
    from translations import mihr_multi_render

    staged, output = _staged_mihr_output(tmp_path, b'early')
    current = durability.file_version(output)
    changed_proof = list(current)
    changed_proof[4] += 1                                       # another ctime: another version
    with pytest.raises(RuntimeError, match='Unexpected destination revision'):
        mihr_multi_render._publish(staged, output, changed_proof)
    from types import SimpleNamespace

    class OnAnotherDevice(type(staged)):
        """The staged file as seen from another device than the recorded target version."""

        def stat(self, **kwargs):
            return SimpleNamespace(st_dev=super().stat(**kwargs).st_dev + 1)

    with pytest.raises(RuntimeError, match='Unexpected destination revision'):
        mihr_multi_render._publish(OnAnotherDevice(staged), output, current)
    assert output.read_bytes() == b'old' and staged.read_bytes() == b'early'
    assert mihr_multi_render._publish(staged, output, current) == durability.file_version(output)
    assert output.read_bytes() == b'early' and output.stat().st_mode & 0o777 == 0o664


def test_a_traced_sync_reads_the_policy_once_and_survives_a_failed_trace_write(tmp_path, monkeypatch):
    """D1 fixes: one ``policy()`` call per sync; an ``os.write`` error of the trace is not raised."""
    trace = tmp_path / 'syncs.log'
    monkeypatch.setenv(durability.ENV_DURABILITY_TRACE, str(trace))
    monkeypatch.delenv(durability.ENV_DURABILITY, raising=False)
    selected = []
    real_policy = durability.policy
    monkeypatch.setattr(durability, 'policy', lambda: selected.append(1) or real_policy())

    def full_disk(fd, data):
        raise OSError(28, 'No space left on device')

    with open(tmp_path / 'file', 'wb') as stream:
        stream.write(b'x')
        stream.flush()
        durability.sync_fd(stream.fileno())
        assert selected == [1] and trace.read_text().split()[2] == 'standard'
        monkeypatch.setattr(durability.os, 'write', full_disk)
        durability.sync_fd(stream.fileno())


def test_fsync_path_is_annotated_for_the_paths_it_accepts():
    """D1 fix: ``fsync_path`` opens *path* by name, so only a path is annotated (not int or IO)."""
    import typing

    from translations import private_git

    assert typing.get_type_hints(private_git.fsync_path)['path'] is Path
