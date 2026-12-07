"""``i18n_shards``: a page is outdated when its shard is newer than Sphinx's last read of it.

A stand-in ``app``/``env`` carries only what :func:`outdated_documents` reads;
shard mtimes are set explicitly (microseconds, Sphinx's ``all_docs`` unit).

Run: python3 -m pytest tests/incremental/test_outdated.py -q
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from incremental.outdated import outdated_documents  # noqa: E402

READ_AT = 1_700_000_000_000_000   # µs


def _shard(root: Path, slug: str, offset_us: int) -> None:
    path = root / "vi" / "LC_MESSAGES" / f"{slug}.mo"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    ns = (READ_AT + offset_us) * 1000
    os.utime(path, ns=(ns, ns))


def _app(root: Path, language: str = "vi", catalog: bool = True) -> SimpleNamespace:
    config = SimpleNamespace(language=language, locale_dirs=[str(root)], gettext_compact=False)
    return SimpleNamespace(config=config, srcdir=str(root), builder=SimpleNamespace(use_message_catalog=catalog))


@pytest.fixture
def shards(tmp_path: Path) -> Path:
    _shard(tmp_path, "newer", +5)
    _shard(tmp_path, "older", -5)
    _shard(tmp_path, "sub/newer", +5)
    _shard(tmp_path, "never-read", +5)
    return tmp_path


ENV = SimpleNamespace(found_docs={"newer", "older", "sub/newer", "never-read", "no-shard", "edited"},
                      all_docs={d: READ_AT for d in ("newer", "older", "sub/newer", "no-shard", "edited")})


def test_only_pages_with_a_newer_shard_are_outdated(shards: Path) -> None:
    assert outdated_documents(_app(shards), ENV, set(), {"edited"}, set()) == ["newer", "sub/newer"]


def test_pages_sphinx_already_rebuilds_are_not_repeated(shards: Path) -> None:
    assert outdated_documents(_app(shards), ENV, set(), {"newer"}, set()) == ["sub/newer"]


@pytest.mark.parametrize("app", [dict(language="en"), dict(language=None), dict(catalog=False)],
                         ids=["english", "no-language", "builder-without-catalogues"])
def test_nothing_is_outdated_without_translated_catalogues(shards: Path, app: dict) -> None:
    assert outdated_documents(_app(shards, **app), ENV, set(), set(), set()) == []
