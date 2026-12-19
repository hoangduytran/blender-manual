"""pytest fixtures for ``tests/repeatable``: the tiny vi project of ``repeatable_project``.

A test module that needs another project (more labels, other catalogues)
defines its own ``project`` fixture, which overrides this one.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from repeatable_project import write_project


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    """The tiny vi project in the test's temporary directory."""
    write_project(tmp_path)
    return tmp_path
