"""The server without Find: switched off (``--no-find``) or not installed.

Run: python3 -m pytest tests/search/test_search_optional.py -q
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_TOOLS = Path(__file__).resolve().parents[2] / "tools"
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

import serve_docs  # noqa: E402
from common.search_hook import DisabledSearch, load_search  # noqa: E402
from search.feature import SearchFeature  # noqa: E402


def test_no_find_selects_the_disabled_search(tmp_path: Path) -> None:
    assert isinstance(serve_docs.select_search(True, tmp_path), DisabledSearch)
    assert isinstance(serve_docs.select_search(False, tmp_path), SearchFeature)


def test_missing_find_package_falls_back_to_disabled_search(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "search.feature", None)  # import now raises ImportError
    assert isinstance(load_search(tmp_path), DisabledSearch)


def test_server_module_does_not_import_find() -> None:
    source = (_TOOLS / "serve_docs.py").read_text(encoding="utf-8")
    assert "from search" not in source and "import search" not in source
