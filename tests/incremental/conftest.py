"""pytest setup for ``tests/incremental``: the ``project`` fixture (helpers in incremental_fixture)."""

from __future__ import annotations

from pathlib import Path

import pytest

from incremental_fixture import Project


@pytest.fixture
def project(tmp_path: Path) -> Project:
    return Project(tmp_path / "proj")
