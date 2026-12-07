"""pytest setup for ``tests/build_config``.

Puts ``<repo>/tools`` (home of ``common.build_config``, the module under test)
and ``<repo>/build_files/extensions`` (the Sphinx extensions ``manual/conf.py``
loads) on ``sys.path`` so the unit tests can import the resolver directly and
the characterisation tests can instantiate the real ``manual/conf.py`` under
Sphinx.  Mirrors the path setup in ``tests/repeatable/test_repeatable_sphinx_build.py``.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT: Path = Path(__file__).resolve().parents[2]
TOOLS_DIR: Path = REPO_ROOT / "tools"
EXTENSIONS_DIR: Path = REPO_ROOT / "build_files" / "extensions"

for _path in (EXTENSIONS_DIR, TOOLS_DIR):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))


@pytest.fixture(scope="session")
def repo_root() -> Path:
    """Absolute path of the blender-manual checkout."""
    return REPO_ROOT
