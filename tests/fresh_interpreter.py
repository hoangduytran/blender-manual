"""Run a test that forks in a fresh, single-threaded interpreter (CP8 C6-e).

A test marked ``fresh_interpreter`` forks a child that publishes from the warm in-memory Sphinx application,
as the renderer does (``prewarmed_sphinx.py``). A fork is safe only from a process with one OS thread: an
xdist worker also runs execnet's I/O thread, started with ``_thread`` and invisible to ``threading``, so the
fork could deadlock the child.

The marked test therefore runs again, alone, in a new interpreter: ``python -m pytest -p no:xdist
-p no:cacheprovider --fresh-interpreter-child <nodeid>`` from the root directory, in a new session, under a
time limit. Its result is the test's result: a pass, a skip with its reason, or a failure with its output (an
error in the new interpreter's setup or teardown is reported as a failure). On a time-out the whole session
is killed, the hung forked process included, so nothing outlives the test.

- In the new interpreter (``--fresh-interpreter-child``, an option no one passes by accident) the test runs
  in-process, and Python's own fork-with-threads warning (it counts OS threads) fails it. The warning is
  recorded, because ``-W error`` cannot fail it: ``os.fork`` discards the exception.
- The parent's own options (``-W``, ``-o``, ``--basetemp`` and so on) are not passed on; the new interpreter
  reads the same ``pytest.ini``.
- ``xfail`` is refused on a marked test that is selected to run (checked after deselection): the new
  interpreter's outcome would be judged a second time by the parent's marker.
- The parent still sets up the test's fixtures before the hook runs; they are not used.
"""

import os
import signal
import subprocess
import sys
import tempfile
import warnings
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import pytest

MARK = 'fresh_interpreter'
CHILD_OPTION = '--fresh-interpreter-child'
TIME_LIMIT_SECONDS = 300
_OUTPUT_TAIL = 6000
# Python's DeprecationWarning when os.fork() runs with more than one OS thread.
_FORK_WITH_THREADS = 'This process'


def pytest_addoption(parser):
    parser.addoption(CHILD_OPTION, action='store_true', help='internal: run fresh_interpreter tests in-process')


def pytest_configure(config):
    config.addinivalue_line('markers', f'{MARK}: the test forks; run it alone in a new single-threaded interpreter')


def pytest_collection_finish(session):
    """Refuse xfail on a marked test that will run: after deselection, so a deselected one stops nothing."""
    refused = [item.nodeid for item in session.items
               if item.get_closest_marker(MARK) is not None and item.get_closest_marker('xfail') is not None]
    if refused:
        raise pytest.UsageError(f'{MARK} cannot be combined with xfail (the outcome would be judged twice): '
                                + ', '.join(refused))


def _is_child(config) -> bool:
    return config.getoption(CHILD_OPTION)


def _tail(text) -> str:
    text = text.decode(errors='replace') if isinstance(text, bytes) else text or ''
    return text[-_OUTPUT_TAIL:]


def _skip_reason(report: Path) -> str | None:
    """The reason of the one test case of a JUnit report when it was skipped, else None."""
    cases = list(ElementTree.parse(report).getroot().iter('testcase'))
    outcomes = [child for case in cases for child in case if child.tag in ('skipped', 'failure', 'error')]
    if len(cases) == 1 and [child.tag for child in outcomes] == ['skipped']:
        return outcomes[0].get('message') or 'skipped'
    return None


@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem):
    """Run a marked test in a new interpreter, unless this is that interpreter."""
    if pyfuncitem.get_closest_marker(MARK) is None or _is_child(pyfuncitem.config):
        return None
    with tempfile.TemporaryDirectory(prefix='fresh-interpreter-') as scratch:
        report = Path(scratch) / 'report.xml'
        command = [sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', '-p', 'no:xdist',
                   CHILD_OPTION, f'--junitxml={report}', pyfuncitem.nodeid]
        child = subprocess.Popen(command, cwd=pyfuncitem.config.rootpath, stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, start_new_session=True)
        try:
            out, err = child.communicate(timeout=TIME_LIMIT_SECONDS)
        except subprocess.TimeoutExpired:
            # The child leads its own session: the group holds it and every process it forked.
            os.killpg(child.pid, signal.SIGKILL)
            out, err = child.communicate()
            pytest.fail(f'{pyfuncitem.nodeid} did not finish in {TIME_LIMIT_SECONDS} s in a fresh interpreter '
                        f'(a forked child may be hung; its session was killed)\n{_tail(out)}{_tail(err)}',
                        pytrace=False)
        if child.returncode != 0:
            pytest.fail(f'{pyfuncitem.nodeid} failed in a fresh interpreter (exit {child.returncode})\n'
                        f'{_tail(out)}{_tail(err)}', pytrace=False)
        reason = _skip_reason(report)
    if reason is not None:
        pytest.skip(f'in a fresh interpreter: {reason}')
    return True


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    """In the new interpreter, fail a marked test whose fork ran with more than one OS thread."""
    if item.get_closest_marker(MARK) is None or not _is_child(item.config):
        return (yield)
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter('always', DeprecationWarning)
        result = yield
    threaded = [str(warning.message) for warning in caught if str(warning.message).startswith(_FORK_WITH_THREADS)]
    if threaded:
        pytest.fail(f'a fork ran with more than one OS thread: {threaded[0]}', pytrace=False)
    return result
