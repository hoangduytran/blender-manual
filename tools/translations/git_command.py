"""The one Git command builder of the private MIHR repository.

Every Git process that :mod:`translations.mihr_repository` and
:mod:`translations.environment_git` start goes through :func:`run_git`: a
sanitized environment (no user ``GIT_*`` settings, no global or system
config), the settings in :data:`GIT_CONFIG`, an argument list, a timeout and
an explicit failure check.
"""

from collections.abc import Sequence
import os
from pathlib import Path
import subprocess


# Longest time one Git command of ours may run; also the age after which a
# temporary pack file can belong to no running Git process of ours.
GIT_TIMEOUT_SECONDS = 120
# Git settings every command of ours uses: durable writes, no hooks, no
# automatic maintenance (the repository has one maintenance owner).
GIT_CONFIG = ('core.fsync=all', 'core.fsyncMethod=fsync', 'core.logAllRefUpdates=false',
              'core.hooksPath=' + os.devnull, 'gc.auto=0', 'maintenance.auto=false')


def sanitized_git_env() -> dict[str, str]:
    """The process environment without any ``GIT_*`` setting of the user, and no global config."""
    env = {key: value for key, value in os.environ.items() if not key.startswith('GIT_')}
    # Receipt revisions identify the stored objects, even if replace refs exist.
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1', GIT_TERMINAL_PROMPT='0',
               GIT_ALLOW_PROTOCOL='', GIT_NO_LAZY_FETCH='1', GIT_NO_REPLACE_OBJECTS='1')
    return env


def run_git(git_dir: Path, args: Sequence[str], *, work_tree: Path | None = None, config: Sequence[str] = (),
            data: bytes | None = None, check: bool = True, env: dict[str, str] | None = None,
            cwd: Path | None = None) -> subprocess.CompletedProcess:
    """Run one Git command on *git_dir* with :data:`GIT_CONFIG` plus *config*, bounded by the timeout.

    *args* starts with the subcommand (``args[0]``), which a failure message
    names. A failed command raises when *check* is true.
    """
    if not args or args[0].startswith('-'):
        raise ValueError(f'A Git command starts with its subcommand: {args!r}')
    settings = [item for setting in (*GIT_CONFIG, *config) for item in ('-c', setting)]
    tree = ('--work-tree', str(work_tree)) if work_tree is not None else ()
    command = ('git', '--git-dir', str(git_dir), *tree, *settings, *args)
    result = subprocess.run(command, input=data, capture_output=True, env={**sanitized_git_env(), **(env or {})},
                            timeout=GIT_TIMEOUT_SECONDS, cwd=cwd, check=False)
    if check and result.returncode:
        raise RuntimeError(f'Git {args[0]} failed: {result.stderr.decode(errors="replace").strip()}')
    return result
