"""The one owner of logging configuration for this project's processes (owner 2026-12-20 03:06, LR-2).

Configuration happens once per process, at its entry point, never at import. Library modules only obtain
loggers:

- code that runs inside Sphinx (the import closure of ``manual/conf.py``) uses ``sphinx.util.logging.getLogger``;
- any other code uses ``logging.getLogger(__name__)``.

Dual-use modules (in the Sphinx closure, but also run in this project's own processes: ``smart_mo_compile``,
``index_builder``, the search workers) log through the Sphinx logger, named ``sphinx.<module>`` (Conductor decision
under the owner's 03:06 conditions). In a process started by a project entry point, the configuration below gives
``sphinx.<namespace>``, for each project namespace, the same INFO or DEBUG level as the namespace itself, and the
records propagate to the root handler here. Every other ``sphinx.*`` logger stays at WARNING. Once a Sphinx
application exists in the process (the prewarmed renderer, the static-asset worker), ``sphinx.util.logging.setup``
gives the ``sphinx`` namespace its own handlers and stops propagation: Sphinx then formats and filters those records
by its own verbosity, after the project level. sphinx-build never calls this function, so there Sphinx's
configuration alone governs. This configuration never changes Sphinx's warnings, locations or ``-W``. The
architecture check *i* enforces the rules it can see statically.

Records go to the inherited stderr. There is no log file and no rotation. Child processes configure themselves
at their own entry point and read the same inherited ``BF_VERBOSE``.

Machine-readable contract lines (``STAGE6 …``, ``MIHR …``, ``COMPILER_RECEIPT …``) are a protocol, not logs. They
stay ``print(..., flush=True)`` on stdout.
"""

from __future__ import annotations

import logging
import os

from common.build_config import TranslationOptions

# Timestamp, severity, process identity and logger identity on every record. Callers pass the language and the
# generation in the message arguments where they apply.
LOG_FORMAT = '%(asctime)s %(levelname)s %(processName)s[%(process)d] %(name)s: %(message)s'
# The project's own logger namespaces: the top-level packages and modules that a configured process imports
# (``__main__`` is the entry script itself). They log at INFO, or DEBUG under BF_VERBOSE. Every other logger,
# third-party libraries included, stays at the stdlib default, WARNING. Named here only: architecture check i
# compares this list with the import closure of the entry points.
PROJECT_LOGGER_NAMESPACES = ('__main__', 'common', 'incremental_build', 'launcher', 'livehtml', 'resources', 'search',
                             'serve_docs', 'translations')


_OWNED = '_process_logging_owner'   # marks the handler this module installs


def is_process_handler(handler: logging.Handler) -> bool:
    """Whether *handler* is the root handler that :func:`configure_process_logging` installed.

    The tests' logging isolation (tests/logging_isolation.py) removes only such handlers between tests.
    """
    return bool(getattr(handler, _OWNED, False))


def _set_project_level(level: int) -> None:
    """Give each project namespace, and its Sphinx-logger twin ``sphinx.<namespace>``, *level*."""
    for namespace in PROJECT_LOGGER_NAMESPACES:
        logging.getLogger(namespace).setLevel(level)
        logging.getLogger(f'sphinx.{namespace}').setLevel(level)


def configure_process_logging() -> None:
    """Send this process's log records to stderr in :data:`LOG_FORMAT`.

    The root logger stays at WARNING, so a third-party library's INFO records (``watchfiles`` reports every change)
    are not printed. The :data:`PROJECT_LOGGER_NAMESPACES` log at INFO, or at DEBUG under ``BF_VERBOSE``, read
    through its compiler reading (:class:`~common.build_config.TranslationOptions`), which is off when the variable
    is unset. The handler passes every level it receives.

    Call it as the first statement of a process entry point. A second call, or a call in a forked child that
    inherited this handler, changes nothing. If the root logger already has a handler that this module did not
    install (a test runner, or a library that configured logging at import), no handler is added, so nothing is
    printed twice, but the project levels are still set.
    """
    root = logging.getLogger()
    if any(map(is_process_handler, root.handlers)):
        return
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        setattr(handler, _OWNED, True)
        root.addHandler(handler)
        root.setLevel(logging.WARNING)
    _set_project_level(logging.DEBUG if TranslationOptions.from_environment(os.environ).verbose else logging.INFO)


def use_debug_level() -> None:
    """Lower the project namespaces to DEBUG: an entry point's own ``--verbose`` means what ``BF_VERBOSE`` means.

    Call it at the entry point, after :func:`configure_process_logging`, once the command line is parsed.
    """
    _set_project_level(logging.DEBUG)
