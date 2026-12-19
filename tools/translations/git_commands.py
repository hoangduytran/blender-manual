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
# Prefix of the environment variables Git reads; the user's own are removed.
GIT_ENV_PREFIX = 'GIT_'
# Values of Git's boolean environment variables.
GIT_ENV_ON = '1'
GIT_ENV_OFF = '0'
GIT_EXECUTABLE = 'git'
# Git's global option that sets one configuration value for a command.
GIT_CONFIG_OPTION = '-c'
# Leading character of a command-line option (never a subcommand).
OPTION_PREFIX = '-'


def sanitized_git_env() -> dict[str, str]:
    """The process environment without any ``GIT_*`` setting of the user, and no global config."""
    env = {key: value for key, value in os.environ.items() if not key.startswith(GIT_ENV_PREFIX)}
    # Receipt revisions identify the stored objects, even if replace refs exist.
    env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM=GIT_ENV_ON, GIT_TERMINAL_PROMPT=GIT_ENV_OFF,
               GIT_ALLOW_PROTOCOL='', GIT_NO_LAZY_FETCH=GIT_ENV_ON, GIT_NO_REPLACE_OBJECTS=GIT_ENV_ON)
    return env


def run_git(git_dir: Path, args: Sequence[str], *, work_tree: Path | None = None, config: Sequence[str] = (),
            data: bytes | None = None, check: bool = True, env: dict[str, str] | None = None,
            cwd: Path | None = None) -> subprocess.CompletedProcess:
    """Run one Git command on *git_dir* with :data:`GIT_CONFIG` plus *config*, bounded by the timeout.

    *args* starts with the subcommand (``args[0]``), which a failure message
    names. A failed command raises when *check* is true.

    The command is ``git --git-dir <git_dir> [--work-tree <work_tree>]
    -c <setting>... <args>``, run without a shell. *data* is sent on standard
    input; *env* is merged over :func:`sanitized_git_env` (so a caller can
    set ``GIT_INDEX_FILE`` and similar); *cwd* is the working directory.

    Returns the :class:`subprocess.CompletedProcess` with ``stdout`` and
    ``stderr`` captured as bytes, also for a failure when *check* is false.

    Raises :class:`ValueError` when *args* is empty or starts with an option;
    :class:`RuntimeError` with Git's standard error when the command fails and
    *check* is true; :class:`subprocess.TimeoutExpired` after
    :data:`GIT_TIMEOUT_SECONDS` (the child is killed).
    """
    starts_with_subcommand = bool(args) and not args[0].startswith(OPTION_PREFIX)
    if not starts_with_subcommand:
        raise ValueError(f'A Git command starts with its subcommand: {args!r}')
    settings = [item for setting in (*GIT_CONFIG, *config) for item in (GIT_CONFIG_OPTION, setting)]
    tree = ('--work-tree', str(work_tree)) if work_tree is not None else ()
    command = (GIT_EXECUTABLE, '--git-dir', str(git_dir), *tree, *settings, *args)
    result = subprocess.run(command, input=data, capture_output=True, env={**sanitized_git_env(), **(env or {})},
                            timeout=GIT_TIMEOUT_SECONDS, cwd=cwd, check=False)
    has_failed = result.returncode != 0
    if check and has_failed:
        raise RuntimeError(f'Git {args[0]} failed: {result.stderr.decode(errors="replace").strip()}')
    return result
