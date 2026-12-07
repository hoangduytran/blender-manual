"""Incremental LiveHTML is optional and independent of Find.

The server gets the feature through one hook (common.incremental_hook), like
Find; neither feature imports the other, and the common infrastructure imports
neither. A checkout without tools/incremental lets Sphinx compile the
monolithic catalogue (manual/conf.py).

Run: python3 -m pytest tests/incremental/test_optional_incremental.py -q
"""

from __future__ import annotations

import os
import re
import shutil
import sys
from pathlib import Path

import pytest
from sphinx.config import Config
from sphinx.util.tags import Tags

from incremental_fixture import REPO_ROOT

import serve_docs  # noqa: E402
from common.incremental_hook import DisabledIncremental, load_incremental  # noqa: E402
from common.search_hook import DisabledSearch  # noqa: E402
from incremental.feature import IncrementalFeature  # noqa: E402
from incremental.html_rebuild import PoHtmlRebuilder  # noqa: E402

TOOLS = REPO_ROOT / "tools"


class _Find(DisabledSearch):
    def po_listener(self, project_root: Path):
        return "find-index-refresh"


def test_hook_gives_the_feature_unless_switched_off() -> None:
    assert isinstance(load_incremental(False), IncrementalFeature)
    assert isinstance(load_incremental(True), DisabledIncremental)


def test_hook_falls_back_when_the_feature_is_not_installed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(sys.modules, "incremental.feature", None)   # import now raises ImportError
    assert isinstance(load_incremental(False), DisabledIncremental)


@pytest.mark.parametrize("find, incremental, rebuild_html, expected", [
    (True, True, True, ["find-index-refresh", PoHtmlRebuilder]),    # search refresh + page rebuild
    (True, False, True, ["find-index-refresh"]),                     # search refresh only
    (False, True, True, [PoHtmlRebuilder]),                          # page rebuild without Find
    (False, False, True, []),                                        # no consumer: no watcher
    (True, True, False, ["find-index-refresh"]),                     # liveall: autobuild rebuilds pages
], ids=["find+incremental", "find-only", "incremental-only", "neither", "liveall"])
def test_server_po_consumers(tmp_path: Path, find, incremental, rebuild_html, expected) -> None:
    listeners = serve_docs.po_listeners(_Find() if find else DisabledSearch(), load_incremental(not incremental),
                                        tmp_path, rebuild_html)
    assert [x if isinstance(x, str) else type(x) for x in listeners] == expected


@pytest.mark.parametrize("argv, incremental", [([], True), (["--no-incremental"], False),
                                               (["--no-find", "--no-incremental", "--live"], False)])
def test_server_option(argv: list[str], incremental: bool) -> None:
    args = serve_docs.build_parser().parse_args(argv)
    assert (not args.no_incremental) is incremental


def _imports(path: Path) -> set[str]:
    text = path.read_text(encoding="utf-8")
    return set(re.findall(r"^\s*(?:from|import)\s+([\w.]+)", text, flags=re.MULTILINE))


def test_features_do_not_import_each_other_and_common_imports_neither() -> None:
    for module in (TOOLS / "incremental").glob("*.py"):
        assert not {m for m in _imports(module) if m.split(".")[0] == "search"}, module
    for module in (TOOLS / "search").glob("*.py"):
        assert not {m for m in _imports(module) if m.split(".")[0] == "incremental"}, module
    for module in (TOOLS / "common").glob("*.py"):
        top_level = {m.split(".")[0] for m in _imports(module)}
        if module.name in {"incremental_hook.py", "search_hook.py"}:
            continue   # each loads its feature lazily, inside load_*()
        assert not top_level & {"incremental", "search"}, module
    server = _imports(TOOLS / "serve_docs.py")
    assert not {m for m in server if m.split(".")[0] in {"incremental", "search"}}


def _conf(tmp_path: Path, incremental: bool, monkeypatch: pytest.MonkeyPatch) -> Config:
    root = tmp_path / ("with" if incremental else "without")
    (root / "manual").mkdir(parents=True)
    shutil.copy(REPO_ROOT / "manual" / "conf.py", root / "manual" / "conf.py")
    shutil.copytree(TOOLS / "common", root / "tools" / "common")
    if incremental:
        (root / "tools" / "incremental").mkdir()
        (root / "tools" / "incremental" / "outdated.py").write_text("", encoding="utf-8")
    for name in [k for k in os.environ if k.startswith("BF_")]:
        monkeypatch.delenv(name)
    return Config.read(root / "manual", overrides={}, tags=Tags())


def test_conf_uses_shards_with_the_feature_and_sphinx_catalogue_without(tmp_path, monkeypatch) -> None:
    with_feature = _conf(tmp_path, True, monkeypatch)
    without = _conf(tmp_path, False, monkeypatch)
    raw_with, raw_without = with_feature._raw_config, without._raw_config   # values as conf.py set them
    assert "i18n_shards" in raw_with["extensions"] and "i18n_shards" not in raw_without["extensions"]
    assert raw_with["gettext_compact"] is False and raw_with["gettext_auto_build"] is False
    assert (raw_without["gettext_compact"], raw_without["gettext_auto_build"], raw_without["locale_dirs"]) == (
        "blender_manual", True, ["../locale/"])


def test_stopping_the_feature_closes_its_rebuilder_and_disabled_stop_is_harmless() -> None:
    DisabledIncremental().stop()
    IncrementalFeature().stop()                          # never asked for a listener: nothing to close
    feature = IncrementalFeature()
    rebuilder = feature.po_listener()
    assert feature.po_listener() is rebuilder           # one rebuilder per server
    feature.stop()
    assert rebuilder.scheduler.wait_idle(0) and rebuilder.scheduler._closed
