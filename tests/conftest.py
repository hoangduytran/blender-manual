"""Make the checkout's tools and Sphinx extensions importable for every test.

Several native tests start Sphinx in a subprocess. Those subprocesses
import the Manual's extensions (for example ``translations``) from
``PYTHONPATH``, so the plain ``python -m pytest -q tests`` command must
provide the same import path that ``tests/README-warm-benchmark.md``
documents for focused runs.
"""

import gettext
import os
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent
_PATHS = [str(_ROOT / 'tools'), str(_ROOT / 'build_files' / 'extensions')]

for _path in reversed(_PATHS):
    if _path not in sys.path:
        sys.path.insert(0, _path)

_existing = [p for p in os.environ.get('PYTHONPATH', '').split(os.pathsep) if p]
os.environ['PYTHONPATH'] = os.pathsep.join(
    _PATHS + [p for p in _existing if p not in _PATHS])


# Shared fixtures for the private MIHR repository tests (tests/mihr_fixture.py); the fresh-interpreter marker
# for tests that fork (tests/fresh_interpreter.py).
pytest_plugins = ['mihr_fixture', 'fresh_interpreter']

import logging_isolation  # noqa: E402  (needs the tools path above)


def _reset_sphinx_translations(base: Path) -> None:
    """Forget the translation state Sphinx and gettext keep for the whole process.

    ``sphinx.locale.translators`` holds one translator per (namespace, catalogue)
    and a later build in another language only adds a fallback to it, so an
    in-process build in one test would change the built-in labels another test
    sees on the same worker. ``gettext`` also caches parsed catalogues by path;
    only those under the tests' temporary directory are dropped. Close to the
    cleanup of ``sphinx.testing``; production renderers reset only the
    project's own catalogues (``tools/translations/prewarmed_sphinx.py``).
    Defence in depth: the regression test for the observed leak exercises the
    reset in ``tests/repeatable/repeatable_project.build_app``; this
    fixture has no negative control of its own.

    :param base: the session's temporary base directory.
    """
    try:
        from sphinx import locale
    except ImportError:
        return
    locale.translators.clear()
    for key in tuple(gettext._translations):
        if Path(key[1]).is_relative_to(base):
            del gettext._translations[key]


@pytest.fixture(autouse=True)
def _isolated_sphinx_translations(tmp_path_factory):
    """Run every test with no translation state left by an earlier test."""
    base = tmp_path_factory.getbasetemp()
    _reset_sphinx_translations(base)
    yield
    _reset_sphinx_translations(base)


@pytest.fixture(autouse=True)
def _isolated_logging_state():
    """Run every test with the logging state the worker had before it (tests/logging_isolation.py, review V4)."""
    saved = logging_isolation.snapshot()
    yield
    logging_isolation.restore(saved)
