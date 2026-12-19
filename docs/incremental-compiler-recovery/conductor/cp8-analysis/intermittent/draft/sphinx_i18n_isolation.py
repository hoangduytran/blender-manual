"""DRAFT (not applied): body proposed for tests/conftest.py.

Sphinx keeps process-wide translation state: sphinx.locale.translators holds one
translator per (namespace, catalog), and a later locale.init() for another language
only appends a fallback (sphinx/locale/__init__.py init()). gettext._translations
caches parsed .mo files by path. Under xdist one worker runs many in-process builds,
so a build's built-in labels depend on which languages earlier tests built.
Same idea as tools/translations/prewarmed_sphinx.py:461-468, applied per test.
"""
import gettext
from pathlib import Path

import pytest


def _reset_sphinx_i18n(base: Path) -> None:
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
    base = tmp_path_factory.getbasetemp()
    _reset_sphinx_i18n(base)
    yield
    _reset_sphinx_i18n(base)
