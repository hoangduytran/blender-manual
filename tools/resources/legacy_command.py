"""Safe launcher adapter for Stage 4A; never publishes production assets."""
from pathlib import Path
import subprocess

from resources.legacy_preparation import BRANCH, ROOT_NAME, prepare


def run_preview(config, repo, *, prepare_fn=prepare, branch_reader=None):
    repo = Path(repo).resolve()
    if branch_reader is None:
        branch_reader = lambda: subprocess.check_output(
            ['git', '-C', str(repo), 'branch', '--show-current'], text=True).strip()
    if branch_reader() != BRANCH:
        raise ValueError(f'Expected branch {BRANCH}')
    # The launcher resolves the languages once. The unified manager independently
    # guarantees English first, deduplication and producer failure propagation.
    # Never pass config.build_root: the preview guard intentionally forbids build/.
    return prepare_fn(repo, repo / ROOT_NAME, config.language_codes)
