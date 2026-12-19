"""Commands and exit statuses of ``tools/launcher.py``.

The launcher, the managed one-shot commands (``resources.managed_command``)
and the acceptance tools that drive the launcher programmatically share this
vocabulary, so a command name is spelled once.
"""

from __future__ import annotations

from enum import IntEnum, StrEnum


class LauncherCommand(StrEnum):
    """The launcher's positional command (the Makefile targets), in help order."""

    HTML = "html"
    BUILD = "build"
    LIVEHTML = "livehtml"
    LIVEALL = "liveall"
    SERVE = "serve"
    RESTART_SERVER = "restart-server"
    STOP = "stop"
    SEARCH_INDEX = "search-index"
    ENSURE = "ensure"
    SNAPSHOT = "snapshot"
    RESOURCES_PREVIEW = "resources-preview"
    RESOURCES = "resources"


class LauncherExit(IntEnum):
    """Process exit statuses the launcher itself returns."""

    OK = 0
    FAILED = 1        # a stage or managed operation failed
    USAGE = 2         # the configuration or the command line was refused


# Managed one-shot commands that run inside a LiveHTML session lock and
# prepare English-first resources before building.
PREPARING_COMMANDS = frozenset({
    LauncherCommand.RESOURCES,
    LauncherCommand.HTML,
    LauncherCommand.BUILD,
    LauncherCommand.ENSURE,
    LauncherCommand.SERVE,
})
