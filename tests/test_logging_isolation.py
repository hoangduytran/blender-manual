"""One test leaves no logging state for the next (CP8 C5 logging L3b, review V4): ``tests/logging_isolation.py``.

Protected behaviour: after an in-process entry-point configuration and an in-process Sphinx application's logging
setup, the project namespaces, their ``sphinx.<namespace>`` twins, the ``sphinx`` logger and the owned root handler
are as they were; pytest's and other foreign root handlers stay.
"""

from __future__ import annotations

import io
import logging

from sphinx.util import logging as sphinx_logging

import logging_isolation
from common.process_logging import configure_process_logging, is_process_handler


class _App:
    """The attributes ``sphinx.util.logging.setup`` reads from an application."""

    _exception_on_warning = False
    config = None
    env = None


def _state(name: str) -> tuple:
    logger = logging.getLogger(name)
    return logger.level, logger.propagate, logger.disabled, list(logger.handlers), list(logger.filters)


def test_an_entry_point_configuration_and_a_sphinx_setup_are_undone(monkeypatch):
    monkeypatch.setenv('BF_VERBOSE', '1')
    names = ('sphinx', 'search', 'sphinx.search', 'translations', 'sphinx.common')
    before = {name: _state(name) for name in names}
    root = logging.getLogger()
    root_before = (root.level, list(root.handlers))
    saved = logging_isolation.snapshot()

    root_handlers, root.handlers[:] = list(root.handlers), []   # no handler: the owner installs its own
    try:
        configure_process_logging()
        owned = [h for h in root.handlers if is_process_handler(h)]
    finally:
        root.handlers[:] = root_handlers + owned
    sphinx_logging.setup(_App(), io.StringIO(), io.StringIO())
    logging.getLogger('sphinx').addFilter(logging.Filter('planted'))
    logging.getLogger('sphinx.common').disabled = True
    root.setLevel(logging.ERROR if root.level != logging.ERROR else logging.CRITICAL)   # review N3: root level too
    changed = {name: _state(name) for name in names}
    assert owned and all(changed[name] != before[name] for name in ('sphinx', 'search', 'sphinx.search'))
    assert root.level != root_before[0]

    logging_isolation.restore(saved)
    assert {name: _state(name) for name in names} == before
    assert (root.level, list(root.handlers)) == root_before


def test_a_foreign_root_handler_is_kept():
    """pytest's handlers, or anyone else's, belong to their owner: only the project's owned handler is removed."""
    root = logging.getLogger()
    saved = logging_isolation.snapshot()
    foreign = logging.StreamHandler(io.StringIO())
    root.addHandler(foreign)
    try:
        logging_isolation.restore(saved)
        assert foreign in root.handlers
    finally:
        root.removeHandler(foreign)


def test_every_test_runs_with_the_isolation_fixture(request):
    assert '_isolated_logging_state' in request.fixturenames


def test_a_sphinx_namespace_record_after_an_in_process_sphinx_setup_is_not_translated(caplog):
    """The L3a finding: a finished application's handlers do not rewrite a later test's ``sphinx.*`` record.

    Within this test the setup is applied and undone, as the fixture does between two tests.
    """
    saved = logging_isolation.snapshot()
    sphinx_logging.setup(_App(), io.StringIO(), io.StringIO())
    logging_isolation.restore(saved)
    with caplog.at_level(logging.WARNING, logger='sphinx.common.probe'):
        sphinx_logging.getLogger('common.probe').warning('probe %s', 1)
    assert [r.getMessage() for r in caplog.records if r.name == 'sphinx.common.probe'] == ['probe 1']
