"""A transient Sphinx write receipt, consumed only after a successful exit."""

from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory
import json

from translations.mihr_reconciliation import MIHR_DURABLE_RENDER, acknowledge_reconciled
from translations.pending_invalidations import RenderTicket, acknowledge


RENDER_PROOF_ENV = "BF_RENDER_PROOF_DIR"
PRIORITIZE_TRANSLATED_PAGE = "BF_PRIORITIZE_TRANSLATED_PAGE"
PREWARMED_RENDER = "BF_PREWARMED_SPHINX_RENDER"


def run_sphinx(config, code, argv, env, run, *, require_complete=False):
    record = config.for_language(code)
    if not record.is_translated or config.builder != "html" or not record.po_path.is_file():
        return run(argv, env, check=False)

    with TemporaryDirectory(prefix="manual-render-proof-") as temporary:
        directory = Path(temporary)
        status = run(argv, {**env, RENDER_PROOF_ENV: temporary}, check=False)
        if status:
            return status
        receipt = directory / "ticket.json"
        if not receipt.is_file():
            raise RuntimeError("Translated Sphinx build returned without a render ticket")
        fields = json.loads(receipt.read_text(encoding="utf-8"))
        fields['documents'] = tuple(fields['documents'])
        ticket = RenderTicket(**fields)
        completed = [doc for index, doc in enumerate(ticket.documents)
                     if (directory / str(index)).is_file()
                     or (directory / f"{index}.retired").is_file()]
        if env.get(MIHR_DURABLE_RENDER) == '1':
            from translations.smart_mo_compile import ShardRunConfig
            acknowledge_reconciled(ShardRunConfig.from_build_config(config, code), directory, ticket, completed)
            print(f'MIHR durable document state acknowledged {code} generation {ticket.generation}', flush=True)
        elif completed:
            from translations.smart_mo_compile import ShardRunConfig
            acknowledge(ShardRunConfig.from_build_config(config, code), ticket, completed, success=True)
        if require_complete and len(completed) != len(ticket.documents):
            raise RuntimeError("Translated Sphinx build left requested documents pending")
        return 0


def write_ticket(directory, ticket):
    (directory / "ticket.json").write_text(json.dumps(asdict(ticket)), encoding="utf-8")
