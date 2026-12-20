"""Logging state that one test must not leave for the next (CP8 C5 logging L3b, review V4).

Two things change process-wide logging state in a test worker and outlive the test:

- an in-process call of a process entry point runs ``configure_process_logging()``, which sets the project
  namespaces and their ``sphinx.<namespace>`` twins to INFO or DEBUG (and, with no root handler, installs the
  owned root handler at WARNING);
- an in-process Sphinx application runs ``sphinx.util.logging.setup``, which leaves the ``sphinx`` logger at DEBUG,
  not propagating, with handlers bound to that application and its streams. A later test's ``sphinx.*`` record
  then goes through that finished application's warning translator.

:func:`snapshot` and :func:`restore` save and put back exactly that state. pytest's own root handlers are never
touched: pytest adds and removes them around each test phase. ``tests/conftest.py`` applies them to every test.
"""

from __future__ import annotations

import logging

from common.process_logging import _OWNED, PROJECT_LOGGER_NAMESPACES

SPHINX_NAMESPACE = 'sphinx'
LOGGER_NAMES = (SPHINX_NAMESPACE, *PROJECT_LOGGER_NAMESPACES,
                *(f'{SPHINX_NAMESPACE}.{namespace}' for namespace in PROJECT_LOGGER_NAMESPACES))


def _is_owned(handler: logging.Handler) -> bool:
    return getattr(handler, _OWNED, False)


def snapshot() -> dict:
    """The level, propagation, disabled flag, handlers and filters of each logger of :data:`LOGGER_NAMES`, and the
    root level and owned root handlers."""
    loggers = {}
    for name in LOGGER_NAMES:
        logger = logging.getLogger(name)
        loggers[name] = (logger.level, logger.propagate, logger.disabled, list(logger.handlers), list(logger.filters))
    root = logging.getLogger()
    return {'loggers': loggers, 'root_level': root.level, 'root_owned': [h for h in root.handlers if _is_owned(h)]}


def restore(saved: dict) -> None:
    """Put back the state :func:`snapshot` saved; remove only the owned root handlers added since."""
    for name, (level, propagate, disabled, handlers, filters) in saved['loggers'].items():
        logger = logging.getLogger(name)
        logger.setLevel(level)
        logger.propagate, logger.disabled = propagate, disabled
        logger.handlers[:] = handlers
        logger.filters[:] = filters
    root = logging.getLogger()
    for handler in [h for h in root.handlers if _is_owned(h) and h not in saved['root_owned']]:
        root.removeHandler(handler)
    root.setLevel(saved['root_level'])
