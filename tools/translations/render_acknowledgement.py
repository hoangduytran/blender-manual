"""A transient Sphinx write receipt, consumed only after a successful exit."""

from dataclasses import asdict, replace
from enum import StrEnum
from functools import cache
from pathlib import Path
import json
import os
import tempfile
from typing import TYPE_CHECKING

from common.constants import ENV_FLAG_ON, FILE_ENCODING, HTML_BUILDER_NAME
from common.scratch import OwnedScratch, discard_abandoned_scratch
from translations.mihr_reconciliation import MIHR_DURABLE_RENDER
from translations.mihr_profile import RenderProfile
from translations.pending_invalidations import RenderTicket, acknowledge

if TYPE_CHECKING:  # annotation only; imported lazily at runtime like the other render modules
    from translations.smart_mo_compile import ShardRunConfig


RENDER_PROOF_ENV = "BF_RENDER_PROOF_DIR"
# Prefix of a render's proof folder in the system temporary directory (an
# owned scratch folder: a killed render's folder is removed by the next process).
RENDER_PROOF_PREFIX = "manual-render-proof-"
PRIORITIZE_TRANSLATED_PAGE = "BF_PRIORITIZE_TRANSLATED_PAGE"
PREWARMED_RENDER = "BF_PREWARMED_SPHINX_RENDER"
# Exit status of a render that published only the eligible pages of its
# generation (per-document fallback); native Sphinx renders the rest.
PARTIAL_RENDER_STATUS = 75
# File of the render proof directory that holds the generation's ticket.
TICKET_FILENAME = "ticket.json"
# Suffix of a proof file recording a retired (removed) document of the ticket.
RETIRED_PROOF_SUFFIX = ".retired"
# Exit status of a native recovery render that stopped before reading because
# Sphinx did not use the environment recovery seeded it with
# (``stop_if_seed_discarded``); ``run_sphinx`` then runs the fresh native build.
SEED_DISCARDED_STATUS = 76
# File of the render proof directory that holds why the seed was not used.
SEED_DISCARDED_FILENAME = "seed-discarded"
# Reason recorded when the guard gave none (no guard installed, the
# environment file missing, or ``-E``).
FRESH_ENVIRONMENT_REASON = "Sphinx created a fresh environment"
# Renders of one run_sphinx call: the requested render and, when Sphinx did
# not use the recovery seed, the fresh native build (which has no seed).
_RENDER_ATTEMPTS = 2
# Sphinx options of a native render that rebuilds the whole environment.
FULL_REBUILD_OPTIONS = ('-E', '-a')


class ReceiptPhase(StrEnum):
    """Profile span names of the durable receipt (read by the drift benchmark)."""

    DURABLE_RECEIPT = 'durable_receipt'
    PARTITION = 'durable_receipt_partition'


@cache
def discard_abandoned_render_proofs() -> list[Path]:
    """Remove, once per process, the proof folders of killed renders (RC-2).

    The owner lock of an :class:`OwnedScratch` folder is free once its
    creator has exited, so only a killed render's folder goes. Once per
    process: a watcher renders on every save, and listing a crowded system
    temporary directory must not land on each one. Folders without an owner
    file (made before the folder had an owner) are left alone.
    """
    return discard_abandoned_scratch(tempfile.gettempdir(), RENDER_PROOF_PREFIX)


def _has_render_proof(directory: Path, index: int) -> bool:
    """Whether the render left a proof (written or retired) for the ticket's document *index*."""
    return (directory / str(index)).is_file() or (directory / f"{index}{RETIRED_PROOF_SUFFIX}").is_file()


def run_sphinx(config, code, argv, env, run, *, require_complete=False, before_ack=None,
               prewarmed=False, filenames=()):
    record = config.for_language(code)
    is_translated_html = record.is_translated and config.builder == HTML_BUILDER_NAME and record.po_path.is_file()
    if not is_translated_html:
        status = run(argv, env, check=False)
        should_run_before_ack = status == 0 and before_ack is not None
        if should_run_before_ack:
            before_ack()
        return status

    from translations.smart_mo_compile import ShardRunConfig
    from translations import environment_authority as authority

    cfg = ShardRunConfig.from_build_config(config, code)
    recovering = not prewarmed and authority.needs_native_preparation(cfg)
    if recovering:
        from translations.pending_invalidations import ticket as current_ticket

        before = set(current_ticket(cfg).documents)
        verified = authority.prepare_native(cfg)
        env = dict(env)
        after = set(current_ticket(cfg).documents)
        has_nothing_to_prove = not after
        made_documents_pending = after != before
        if has_nothing_to_prove or made_documents_pending:
            # Nothing to prove, or recovery from the completed environment
            # made acknowledged documents pending again: those have no MIHR
            # proof inputs, so the generation is acknowledged natively.
            env.pop(MIHR_DURABLE_RENDER, None)
        if verified:
            env[authority.NATIVE_SEED] = verified
        else:
            argv, env = _fresh_native_build(argv, env, filenames)

    discard_abandoned_render_proofs()
    for _attempt in range(_RENDER_ATTEMPTS):
        # The Sphinx child writes the proofs; only this process reads them and
        # acknowledges, so it alone holds the owner lock. A sweep after this
        # process dies can only fail a surviving child's proof write: nothing
        # is acknowledged, and the generation stays pending.
        with OwnedScratch(tempfile.gettempdir(), RENDER_PROOF_PREFIX) as scratch:
            directory = scratch.path
            profile = RenderProfile(directory)
            status = run(argv, {**env, RENDER_PROOF_ENV: str(directory)}, check=False)
            marker = directory / SEED_DISCARDED_FILENAME
            is_seed_discarded = (authority.NATIVE_SEED in env and status == SEED_DISCARDED_STATUS
                                 and marker.is_file())
            if is_seed_discarded:
                # Sphinx did not use the materialized seed and the render
                # stopped before reading anything: render the fresh native
                # build, exactly as when prepare_native selects one.
                reason = marker.read_text(encoding=FILE_ENCODING)
                print(f'MIHR Git environment of {code} not used ({reason}); rendering a fresh native build',
                      flush=True)
                argv, env = _fresh_native_build(argv, env, filenames)
                continue
            is_durable_render = env.get(MIHR_DURABLE_RENDER) == ENV_FLAG_ON
            is_partial_render = status == PARTIAL_RENDER_STATUS
            if is_partial_render and is_durable_render and not recovering:
                acknowledge_partition(cfg, directory, code, profile)
            if status:
                return status
            if before_ack is not None:
                before_ack()
            receipt = directory / TICKET_FILENAME
            if not receipt.is_file():
                raise RuntimeError("Translated Sphinx build returned without a render ticket")
            ticket = RenderTicket(**json.loads(receipt.read_text(encoding=FILE_ENCODING)))
            ticket = replace(ticket, documents=tuple(ticket.documents))
            completed = [doc for index, doc in enumerate(ticket.documents) if _has_render_proof(directory, index)]
            left_documents_pending = len(completed) != len(ticket.documents)
            if require_complete and left_documents_pending:
                raise RuntimeError("Translated Sphinx build left requested documents pending")
            with profile.span(ReceiptPhase.DURABLE_RECEIPT, generation=ticket.generation, language=code):
                if is_durable_render:
                    from translations.mihr_multi_proof import acknowledge_reconciled

                    acknowledge_reconciled(cfg, directory, ticket, completed, native_environment=recovering)
                    print(f'MIHR durable document state acknowledged {code} generation {ticket.generation}',
                          flush=True)
                elif completed or recovering:
                    acknowledge(cfg, ticket, completed, success=True, native_environment=recovering)
                if recovering:
                    guard_retired = authority.retire_native_guard(cfg)
                    if not guard_retired:
                        raise RuntimeError('Native recovery did not acknowledge the complete environment')
            return 0
    raise RuntimeError('The fresh native build of a recovery stopped as if it had a seed')


def _fresh_native_build(argv, env, filenames):
    """Return the argv and environment of a native recovery that rebuilds the environment.

    A fresh environment knows no document's dependencies before it reads
    them, so it cannot prove MIHR document state: the render reads and writes
    every page (``FULL_REBUILD_OPTIONS``, without *filenames*), without the
    durable proof, the seed, tracked documents or source events, and the
    generation is acknowledged natively. Used when ``prepare_native`` selects a
    fresh build and when Sphinx did not use the seed it materialized.
    """
    from common.build_commands import ENV_TRACKED_DOCUMENTS, ENV_SOURCE_EVENTS
    from translations.environment_authority import NATIVE_SEED

    dropped = {MIHR_DURABLE_RENDER, NATIVE_SEED, ENV_TRACKED_DOCUMENTS, ENV_SOURCE_EVENTS}
    fresh_env = {name: value for name, value in env.items() if name not in dropped}
    fresh_argv = [arg for arg in argv if arg not in filenames] + list(FULL_REBUILD_OPTIONS)
    return fresh_argv, fresh_env


def acknowledge_partition(cfg: 'ShardRunConfig', directory: Path, code: str, profile: RenderProfile) -> None:
    """Acknowledge the eligible pages MIHR published; the refused ones stay pending for native Sphinx."""
    from translations.mihr_multi_proof import acknowledge_reconciled
    from translations.mihr_multi_render import read_partition

    part = read_partition(directory)
    with profile.span(ReceiptPhase.PARTITION, generation=part.generation, language=code):
        acknowledge_reconciled(cfg, directory, part, part.documents, partial=True)
    print(f'MIHR durable eligible pages acknowledged {code} generation {part.generation}: '
          f'{len(part.documents)} pages', flush=True)


def stop_if_seed_discarded(app, directory: str | Path) -> None:
    """Stop a native recovery render whose seeded environment Sphinx did not use.

    Runs in the Sphinx child at ``builder-inited`` (``i18n_shards._start_render``),
    after Sphinx loaded or created the environment and before anything is read
    or written. When native recovery materialized an environment
    (``environment_authority.NATIVE_SEED``) and Sphinx started from a fresh one
    instead, it writes the reason (``environment_authority.SEED_DISCARD_REASON_ATTR``,
    recorded by ``guard_sphinx``) to the render proof *directory* and stops the
    render; :func:`run_sphinx` then runs the fresh native build.

    Raises:
        SystemExit: with :data:`SEED_DISCARDED_STATUS` when the seed was not used.
    """
    from translations.environment_authority import NATIVE_SEED, SEED_DISCARD_REASON_ATTR

    is_seed_discarded = bool(os.environ.get(NATIVE_SEED)) and app.fresh_env_used
    if not is_seed_discarded:
        return
    reason = getattr(app, SEED_DISCARD_REASON_ATTR, FRESH_ENVIRONMENT_REASON)
    (Path(directory) / SEED_DISCARDED_FILENAME).write_text(reason, encoding=FILE_ENCODING)
    raise SystemExit(SEED_DISCARDED_STATUS)


def write_ticket(directory, ticket):
    (directory / TICKET_FILENAME).write_text(json.dumps(asdict(ticket)), encoding=FILE_ENCODING)
