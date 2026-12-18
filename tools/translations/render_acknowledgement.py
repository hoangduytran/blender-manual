"""A transient Sphinx write receipt, consumed only after a successful exit."""

from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
import json
from typing import TYPE_CHECKING

from translations.mihr_reconciliation import MIHR_DURABLE_RENDER, acknowledge_reconciled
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


def run_sphinx(config, code, argv, env, run, *, require_complete=False, before_ack=None,
               prewarmed=False, filenames=()):
    record = config.for_language(code)
    if not record.is_translated or config.builder != "html" or not record.po_path.is_file():
        status = run(argv, env, check=False)
        if not status and before_ack is not None:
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
        if not after or after != before:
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
            argv = [arg for arg in argv if arg not in filenames] + ['-E', '-a']

    with TemporaryDirectory(prefix="manual-render-proof-") as temporary:
        directory = Path(temporary)
        profile = RenderProfile(directory)
        status = run(argv, {**env, RENDER_PROOF_ENV: temporary}, check=False)
        if status == PARTIAL_RENDER_STATUS and env.get(MIHR_DURABLE_RENDER) == '1' and not recovering:
            acknowledge_partition(cfg, directory, code, profile)
        if status:
            return status
        if before_ack is not None:
            before_ack()
        receipt = directory / "ticket.json"
        if not receipt.is_file():
            raise RuntimeError("Translated Sphinx build returned without a render ticket")
        fields = json.loads(receipt.read_text(encoding="utf-8"))
        fields['documents'] = tuple(fields['documents'])
        ticket = RenderTicket(**fields)
        completed = [doc for index, doc in enumerate(ticket.documents)
                     if (directory / str(index)).is_file()
                     or (directory / f"{index}.retired").is_file()]
        if require_complete and len(completed) != len(ticket.documents):
            raise RuntimeError("Translated Sphinx build left requested documents pending")
        with profile.span('durable_receipt', generation=ticket.generation, language=code):
            if env.get(MIHR_DURABLE_RENDER) == '1':
                acknowledge_reconciled(cfg, directory, ticket, completed, native_environment=recovering)
                print(f'MIHR durable document state acknowledged {code} generation {ticket.generation}', flush=True)
            elif completed or recovering:
                acknowledge(cfg, ticket, completed, success=True, native_environment=recovering)
            if recovering and not authority.retire_native_guard(cfg):
                raise RuntimeError('Native recovery did not acknowledge the complete environment')
        return 0


def acknowledge_partition(cfg: 'ShardRunConfig', directory: Path, code: str, profile: RenderProfile) -> None:
    """Acknowledge the eligible pages MIHR published; the refused ones stay pending for native Sphinx."""
    from translations.mihr_multi_render import read_partition

    part = read_partition(directory)
    with profile.span('durable_receipt_partition', generation=part.generation, language=code):
        acknowledge_reconciled(cfg, directory, part, part.documents, partial=True)
    print(f'MIHR durable eligible pages acknowledged {code} generation {part.generation}: '
          f'{len(part.documents)} pages', flush=True)


def write_ticket(directory, ticket):
    (directory / "ticket.json").write_text(json.dumps(asdict(ticket)), encoding="utf-8")
