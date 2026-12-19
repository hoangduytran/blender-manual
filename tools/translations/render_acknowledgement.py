"""A transient Sphinx write receipt, consumed only after a successful exit."""

from dataclasses import asdict, replace
from enum import StrEnum
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from typing import TYPE_CHECKING

from common.constants import ENV_FLAG_ON, FILE_ENCODING, HTML_BUILDER_NAME
from translations.mihr_reconciliation import MIHR_DURABLE_RENDER
from translations.mihr_profile import RenderProfile
from translations.pending_invalidations import RenderTicket, acknowledge

if TYPE_CHECKING:  # annotation only; imported lazily at runtime like the other render modules
    from translations.smart_mo_compile import ShardRunConfig


RENDER_PROOF_ENV = "BF_RENDER_PROOF_DIR"
PRIORITIZE_TRANSLATED_PAGE = "BF_PRIORITIZE_TRANSLATED_PAGE"
PREWARMED_RENDER = "BF_PREWARMED_SPHINX_RENDER"
# Exit status of a render that published only the eligible pages of its
# generation (per-document fallback); native Sphinx renders the rest.
PARTIAL_RENDER_STATUS = 75
# File of the render proof directory that holds the generation's ticket.
TICKET_FILENAME = "ticket.json"
# Suffix of a proof file recording a retired (removed) document of the ticket.
RETIRED_PROOF_SUFFIX = ".retired"
# File of the render proof directory written when Sphinx discarded the
# environment native recovery seeded it with (``mark_seed_discarded``).
SEED_DISCARDED_FILENAME = "seed-discarded"
# Sphinx options of a native render that rebuilds the whole environment.
FULL_REBUILD_OPTIONS = ('-E', '-a')


class ReceiptPhase(StrEnum):
    """Profile span names of the durable receipt (read by the drift benchmark)."""

    DURABLE_RECEIPT = 'durable_receipt'
    PARTITION = 'durable_receipt_partition'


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
        from common.build_commands import ENV_TRACKED_DOCUMENTS, ENV_SOURCE_EVENTS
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
            # A fresh environment knows no document's dependencies before it
            # reads them, so it cannot prove MIHR document state; it renders
            # every page and acknowledges natively.
            env.pop(MIHR_DURABLE_RENDER, None)
            env.pop(authority.NATIVE_SEED, None)
            env.pop(ENV_TRACKED_DOCUMENTS, None)
            env.pop(ENV_SOURCE_EVENTS, None)
            argv = [arg for arg in argv if arg not in filenames] + list(FULL_REBUILD_OPTIONS)

    with TemporaryDirectory(prefix="manual-render-proof-") as temporary:
        directory = Path(temporary)
        profile = RenderProfile(directory)
        status = run(argv, {**env, RENDER_PROOF_ENV: temporary}, check=False)
        # A recovery whose materialized environment Sphinx discarded (for any
        # reason, such as an older environment version) read every page into
        # a fresh environment, which cannot prove MIHR document state; like a
        # recovery that selected a fresh build, it acknowledges natively.
        is_seed_discarded = recovering and (directory / SEED_DISCARDED_FILENAME).is_file()
        if is_seed_discarded:
            print(f'MIHR Git environment of {code} discarded by Sphinx; acknowledged natively', flush=True)
        is_durable_render = env.get(MIHR_DURABLE_RENDER) == ENV_FLAG_ON and not is_seed_discarded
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
                print(f'MIHR durable document state acknowledged {code} generation {ticket.generation}', flush=True)
            elif completed or recovering:
                acknowledge(cfg, ticket, completed, success=True, native_environment=recovering)
            if recovering:
                guard_retired = authority.retire_native_guard(cfg)
                if not guard_retired:
                    raise RuntimeError('Native recovery did not acknowledge the complete environment')
        return 0


def acknowledge_partition(cfg: 'ShardRunConfig', directory: Path, code: str, profile: RenderProfile) -> None:
    """Acknowledge the eligible pages MIHR published; the refused ones stay pending for native Sphinx."""
    from translations.mihr_multi_proof import acknowledge_reconciled
    from translations.mihr_multi_render import read_partition

    part = read_partition(directory)
    with profile.span(ReceiptPhase.PARTITION, generation=part.generation, language=code):
        acknowledge_reconciled(cfg, directory, part, part.documents, partial=True)
    print(f'MIHR durable eligible pages acknowledged {code} generation {part.generation}: '
          f'{len(part.documents)} pages', flush=True)


def mark_seed_discarded(directory) -> None:
    """Record in the render proof *directory* that Sphinx did not use the seeded environment.

    Written by the render (``i18n_shards._start_render``) when native recovery
    materialized an environment (``environment_authority.NATIVE_SEED``) and
    Sphinx started from a fresh one instead; read by :func:`run_sphinx`.
    """
    (Path(directory) / SEED_DISCARDED_FILENAME).touch()


def write_ticket(directory, ticket):
    (directory / TICKET_FILENAME).write_text(json.dumps(asdict(ticket)), encoding=FILE_ENCODING)
