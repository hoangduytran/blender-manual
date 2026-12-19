"""Names shared by the durable MIHR render, its proof and its coordinator.

A durable render (``MIHR_DURABLE_RENDER``) proves its native or direct writes
in ``PROOF_FILE`` (``mihr_multi_proof``) before the coordinator acknowledges
its ticket; :class:`ReconciliationError` is how an unproven render is
reported. An interrupted build leaves the existing compiler receipt pending.
"""
import os

from common.constants import (
    ENVIRONMENT_PICKLE,
    DOCTREE_SUFFIX,
    HTML_SUFFIX,
    ENV_FLAG_ON, ENV_MIHR_AUTHORITATIVE, ENV_MIHR_FRAGMENT, ENV_MIHR_GROUPED, ENV_MIHR_MULTIDOC,
)
from translations.compiler_keys import CompilationMode, ReceiptField
from translations.mihr_keys import OutputKey


MIHR_DURABLE_RENDER = 'BF_MIHR_DURABLE_RENDER'
# The proof file a durable MIHR render leaves in its proof directory.
PROOF_FILE = 'document-state.json'


def multidoc_enabled():
    """Keep the multi-document renderer behind the existing MIHR opt-in flags."""
    return all(os.environ.get(flag) == ENV_FLAG_ON for flag in
               (ENV_MIHR_FRAGMENT, ENV_MIHR_AUTHORITATIVE, ENV_MIHR_GROUPED, ENV_MIHR_MULTIDOC))


class ReconciliationError(RuntimeError):
    """A nominally successful build could not prove durable document state."""


def incremental_changes(receipt):
    """The changed messages an incremental compilation recorded; ``None`` for any other compilation."""
    is_incremental = receipt.get(ReceiptField.COMPILATION_MODE) == CompilationMode.INCREMENTAL
    return receipt.get(ReceiptField.CHANGED_EFFECTIVE_TRANSLATIONS) if is_incremental else None


def outputs(cfg, doc):
    """The HTML page, doctree and environment pickle a native render of *doc* writes, keyed by ``OutputKey``."""
    return {
        OutputKey.HTML.value: cfg.record.output_dir / (doc + HTML_SUFFIX),
        OutputKey.DOCTREE.value: cfg.doctree_dir / (doc + DOCTREE_SUFFIX),
        OutputKey.ENVIRONMENT.value: cfg.doctree_dir / ENVIRONMENT_PICKLE,
    }
