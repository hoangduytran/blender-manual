"""A search publication that returns False while still pending is reported (C5 logging L3g, L3d review N3).

``SearchMaintenance.step`` blocks the language until the next retry; before L3g it said nothing. A superseded update
that returns False is not blocked and stays silent; an exception is the watcher's failed batch (L3d), not this.
"""
from concurrent.futures import wait
import logging

import pytest

from livehtml import maintenance  # type: ignore[import-not-found]

HELD = ('Search publication for %s did not complete (superseded or not current); its update is held until the next '
        'batch retries it')


def test_the_publication_logger_is_the_modules_own_project_logger():
    """Review S-2: a project logger (livehtml is in PROJECT_LOGGER_NAMESPACES), not the root or an unlisted name."""
    assert maintenance._logger.name == 'livehtml.maintenance'
    assert isinstance(maintenance._logger, logging.Logger)


@pytest.fixture
def records(caplog):
    with caplog.at_level(logging.DEBUG, logger=maintenance._logger.name):
        yield lambda: [r for r in caplog.records if r.name == maintenance._logger.name]


def _collect(work):
    """Wait for the publication in flight, then collect it without scheduling the next one."""
    wait([work.active.future])
    return work.step(schedule=False)


def test_a_pending_publication_that_returns_false_is_one_warning_and_held(records):
    published = []
    pending = {'vi': 'update-1'}
    work = maintenance.SearchMaintenance(pending, ['vi'], lambda code, update: published.append(update) or False)
    try:
        work.step()
        assert _collect(work) == []
        assert work.blocked == {'vi'} and pending == {'vi': 'update-1'}
        assert [(r.levelno, r.msg, r.args, r.exc_info) for r in records()] == [
            (logging.WARNING, HELD, ('vi',), None)]
        work.step(retry=True)   # the next batch retries it
        assert work.active is not None and work.active.update == 'update-1'
        _collect(work)
    finally:
        work.close()
    assert published == ['update-1', 'update-1']


def test_a_superseded_publication_that_returns_false_is_silent(records):
    pending = {'vi': 'update-1'}
    work = maintenance.SearchMaintenance(pending, ['vi'], lambda code, update: False)
    try:
        work.step()
        wait([work.active.future])
        pending['vi'] = 'update-2'   # a newer update arrived (on the owning thread) before the result is collected
        assert work.step(schedule=False) == []
        assert work.blocked == set() and pending == {'vi': 'update-2'}
    finally:
        work.executor.shutdown(wait=True)
    assert records() == []


def test_a_successful_publication_is_silent_and_leaves_nothing_pending(records):
    pending = {'vi': 'update-1'}
    work = maintenance.SearchMaintenance(pending, ['vi'], lambda code, update: True)
    try:
        work.step()
        assert _collect(work) == []
        assert pending == {} and work.blocked == set()
    finally:
        work.close()
    assert records() == []
