"""The managed live session's validation (``watcher.run_live``), before any root is opened.

CP8 C3e folded the four MIHR lane switches into ``BF_LIVEHTML_MIHR``; CP8 C5c
folded synchronized Find, live DOM updates and incremental compiler recovery
into it too, and moved the configuration refusals into
``ManagedBuildOptions.validate`` (their order and messages are tested in
``tests/build_config/test_managed_build_options.py``). Here:

1. a refusal of ``validate`` reaches ``run_live``'s caller before anything is opened;
2. the retired switches select nothing, whatever their value;
3. managed MIHR refuses a linked compiler shard directory (review of C3e SF1)
   or a linked shard file inside it (review of CP8 C3 §5), with
   ``watcher.LINKED_SHARD_REFUSAL``.

A configuration that passes reaches ``session`` (the session lock), which the tests replace
with a sentinel, so nothing is opened or written.
"""

from pathlib import Path
from types import SimpleNamespace

import pytest

from livehtml import watcher  # pyright: ignore
from common.constants import ENV_LIVEHTML_MIHR, HTML_BUILDER_NAME  # pyright: ignore

MIHR = ENV_LIVEHTML_MIHR
# Retired in CP8 C5c (part of MIHR): spelled out, since no constant names them any more.
RETIRED = ('BF_LIVEHTML_MIHR_SYNC_FIND', 'BF_LIVEHTML_MIHR_DOM', 'BF_LIVEHTML_INCREMENTAL_RECOVERY',
           'BF_LIVEHTML_FAST', 'BF_LIVEHTML_BACKGROUND_SEARCH')
AUTHORITATIVE_GIT = 'Authoritative environment Git requires managed MIHR'
LINKED_SHARDS = watcher.LINKED_SHARD_REFUSAL


class Reached(Exception):
    """Validation passed: ``run_live`` went on to open the managed root."""


def _stop(*args, **kwargs):
    raise Reached()


def _run(monkeypatch, tmp_path, switches, *, authoritative=False, shards=None):
    """Run ``run_live`` with *switches* on (and no other), returning the refusal message or ``None``."""
    for name in (MIHR, *RETIRED):
        monkeypatch.delenv(name, raising=False)
    for name in switches:
        monkeypatch.setenv(name, '1')
    monkeypatch.setenv('BF_MANAGED_BUILD', '1')
    monkeypatch.setattr(watcher, 'session', _stop)
    if shards is None:
        shards = tmp_path / 'build' / '.i18n_shards' / 'locale' / 'vi' / 'LC_MESSAGES'
        shards.mkdir(parents=True)
    record = SimpleNamespace(is_translated=True, shard_lc_dir=shards)
    config = SimpleNamespace(
        builder=HTML_BUILDER_NAME, translation=SimpleNamespace(no_touch_rst=True),
        server=SimpleNamespace(extra_serve_opts=[]), environment_git=authoritative,
        environment_git_authoritative=authoritative, language_codes=['vi'], build_root=tmp_path / 'build',
        for_language=lambda code: record)
    launcher = SimpleNamespace(PROJECT_ROOT=tmp_path, single_language=lambda args, config: 'vi')
    args = SimpleNamespace(command=watcher.LauncherCommand.LIVEHTML, quiet=True)
    try:
        watcher.run_live(args, config, launcher)
    except Reached:
        return None
    except ValueError as exc:
        return str(exc)
    raise AssertionError('run_live returned before opening its root')


@pytest.mark.parametrize('switches, authoritative, expected', [
    ((), False, None),
    ((MIHR,), False, None),
    ((MIHR,), True, None),
    # A refusal of ManagedBuildOptions.validate reaches the caller.
    ((), True, AUTHORITATIVE_GIT),
    # The retired switches neither enable MIHR nor refuse anything.
    (RETIRED, True, AUTHORITATIVE_GIT),
    (RETIRED, False, None),
    ((MIHR, *RETIRED), True, None),
], ids=lambda value: ','.join(name.rsplit('_', 1)[-1] for name in value) if isinstance(value, tuple) else repr(value))
def test_validation_refusals_and_retired_switches(monkeypatch, tmp_path, switches, authoritative, expected):
    assert _run(monkeypatch, tmp_path, switches, authoritative=authoritative) == expected


def test_a_linked_shard_directory_is_refused_once_at_session_start(monkeypatch, tmp_path):
    """Review of C3e SF1: MIHR refuses the layout before any compile, with the directory named."""
    real = tmp_path / 'real-vi'
    (real / 'LC_MESSAGES').mkdir(parents=True)
    locale = tmp_path / 'build' / '.i18n_shards' / 'locale'
    locale.mkdir(parents=True)
    (locale / 'vi').symlink_to(real, target_is_directory=True)
    shards = locale / 'vi' / 'LC_MESSAGES'
    refusal = _run(monkeypatch, tmp_path, (MIHR,), shards=shards)
    assert refusal == f'{LINKED_SHARDS}: {shards}'
    # Without MIHR nothing proves shards by path: the native session starts.
    assert _run(monkeypatch, tmp_path, (), shards=shards) is None


def test_a_linked_shard_file_is_refused_once_at_session_start(monkeypatch, tmp_path):
    """Review of CP8 C3 §5: a linked shard file, at any depth, is refused like a linked directory.

    ``compiler_receipt.pending_mo`` never stamps it, so every save of its
    document would render natively; the compiler rewrites it only when the
    shard's bytes change.
    """
    shards = tmp_path / 'build' / '.i18n_shards' / 'locale' / 'vi' / 'LC_MESSAGES'
    (shards / 'section').mkdir(parents=True)
    (shards / 'x.mo').write_bytes(b'regular')
    real = tmp_path / 'elsewhere.mo'
    real.write_bytes(b'linked')
    linked = shards / 'section' / 'y.mo'
    linked.symlink_to(real)
    assert _run(monkeypatch, tmp_path, (MIHR,), shards=shards) == f'{LINKED_SHARDS}: {linked}'
    # Without MIHR nothing proves shards by path: the native session starts.
    assert _run(monkeypatch, tmp_path, (), shards=shards) is None
    # The same layout with only regular shards starts under MIHR.
    linked.unlink()
    linked.write_bytes(b'regular')
    assert _run(monkeypatch, tmp_path, (MIHR,), shards=shards) is None


def test_an_unlinked_shard_directory_that_does_not_exist_yet_is_accepted(monkeypatch, tmp_path):
    """A first session has no shard directory yet; it is not a link."""
    assert _run(monkeypatch, tmp_path, (MIHR,), shards=Path(tmp_path / 'fresh' / 'LC_MESSAGES')) is None
