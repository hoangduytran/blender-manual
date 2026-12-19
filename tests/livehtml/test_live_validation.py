"""The managed live session's switch validation (``watcher.run_live``), before any root is opened.

CP8 C3e folded the four MIHR lane switches into ``BF_LIVEHTML_MIHR``. The chain
is checked in this order, each refusal with its own message:

1. authoritative environment Git requires managed MIHR;
2. live DOM updates require synchronized Find;
3. synchronized Find requires managed MIHR;
4. incremental compiler recovery requires synchronized Find;

(2 and 4 apply without synchronized Find and 3 only with it, so the order
that can be observed is 1 before the rest and 2 before 4.)
5. managed MIHR refuses a linked compiler shard directory (review of C3e SF1)
   or a linked shard file inside it (review of CP8 C3 §5), with
   ``watcher.LINKED_SHARD_REFUSAL``.

A configuration that passes reaches ``marked_root``, which the tests replace
with a sentinel, so nothing is opened or written.
"""

from pathlib import Path
from types import SimpleNamespace

import pytest

from livehtml import watcher  # pyright: ignore
from common.constants import (  # pyright: ignore
    ENV_INCREMENTAL_RECOVERY, ENV_LIVEHTML_MIHR, ENV_MIHR_DOM, ENV_MIHR_SYNC_FIND, HTML_BUILDER_NAME,
)

MIHR, SYNC, DOM, RECOVERY = ENV_LIVEHTML_MIHR, ENV_MIHR_SYNC_FIND, ENV_MIHR_DOM, ENV_INCREMENTAL_RECOVERY
AUTHORITATIVE_GIT = 'Authoritative environment Git requires managed MIHR'
DOM_FIND = 'Live DOM updates require synchronized Find'
FIND_MIHR = 'Synchronized Find requires managed MIHR'
RECOVERY_FIND = 'Incremental compiler recovery requires synchronized Find'
LINKED_SHARDS = watcher.LINKED_SHARD_REFUSAL


class Reached(Exception):
    """Validation passed: ``run_live`` went on to open the managed root."""


def _stop(*args, **kwargs):
    raise Reached()


def _run(monkeypatch, tmp_path, switches, *, authoritative=False, shards=None):
    """Run ``run_live`` with *switches* on (and no other), returning the refusal message or ``None``."""
    for name in (MIHR, SYNC, DOM, RECOVERY):
        monkeypatch.delenv(name, raising=False)
    for name in switches:
        monkeypatch.setenv(name, '1')
    monkeypatch.setenv('BF_MANAGED_BUILD', '1')
    monkeypatch.setattr(watcher, 'marked_root', _stop)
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
    # Accepted: MIHR alone, and each feature with what it needs.
    ((), False, None),
    ((MIHR,), False, None),
    ((MIHR,), True, None),
    ((MIHR, SYNC), False, None),
    ((MIHR, SYNC, DOM, RECOVERY), True, None),
    # 1. Authoritative environment Git without MIHR, whatever else is on (checked first).
    ((), True, AUTHORITATIVE_GIT),
    ((SYNC, DOM, RECOVERY), True, AUTHORITATIVE_GIT),
    ((DOM, RECOVERY), True, AUTHORITATIVE_GIT),
    # 2. DOM without synchronized Find (before the recovery check of 4; 2 and 3 never both apply).
    ((MIHR, DOM), False, DOM_FIND),
    ((DOM,), False, DOM_FIND),
    ((DOM, RECOVERY), False, DOM_FIND),
    ((MIHR, DOM, RECOVERY), False, DOM_FIND),
    # 3. Synchronized Find without MIHR (before the recovery check of 4).
    ((SYNC,), False, FIND_MIHR),
    ((SYNC, DOM, RECOVERY), False, FIND_MIHR),
    # 4. Incremental recovery without synchronized Find.
    ((MIHR, RECOVERY), False, RECOVERY_FIND),
    ((RECOVERY,), False, RECOVERY_FIND),
], ids=lambda value: ','.join(name.rsplit('_', 1)[-1] for name in value) if isinstance(value, tuple) else repr(value))
def test_validation_chain_order_and_messages(monkeypatch, tmp_path, switches, authoritative, expected):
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
