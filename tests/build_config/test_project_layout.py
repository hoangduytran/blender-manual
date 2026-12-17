"""Reduced Manual test mode: one layout resolver, production unchanged by default."""

import json
from pathlib import Path

import pytest

from common.build_config import (
    BuildConfigError,
    MultiLanguageBuildConfig,
    project_layout,
    project_root_for,
)
from livehtml.watcher import Routing
from resources.prepared_tree import managed_root


def _tree(root: Path, *, test: bool, settings: str = "") -> Path:
    (root / "tools" / "common").mkdir(parents=True)
    (root / "tools" / "common" / "build_config.py").write_text("")
    source, locale = ("tests/manual", "tests/locale") if test else ("manual", "locale")
    (root / source / "addons").mkdir(parents=True)
    (root / source / "conf.py").write_text("")
    for code in ("vi", "fr"):
        lc = root / locale / code / "LC_MESSAGES"
        lc.mkdir(parents=True)
        (lc / "blender_manual.po").write_text('msgid ""\nmsgstr ""\n')
    if test:
        (root / "config.py").write_text("TEST_MODE = True\n" + settings)
    return root


def test_production_layout_is_the_default(tmp_path):
    root = _tree(tmp_path, test=False)
    layout = project_layout(root, {})
    assert not layout.test_mode
    assert (layout.source_dir, layout.locale_root, layout.default_build_root) == (
        root / "manual", root / "locale", root / "build")
    config = MultiLanguageBuildConfig.from_environment({}, root)
    assert config.source_dir == root / "manual" and config.build_root == root / "build"
    assert "test_mode" not in config.snapshot()["inputs"]
    assert config.sphinx_values("vi")["locale_dirs"] == ["../build/.i18n_shards/locale", "../locale/"]


def test_config_py_enables_test_mode_and_is_never_executed(tmp_path):
    root = _tree(tmp_path, test=True, settings=(
        'TEST_BUILD_DIR = "build/tests"\n'
        'raise SystemExit("config.py must be read, not executed")\n'))
    layout = project_layout(root, {})
    assert layout.test_mode and layout.test_source_dirs == ("addons",)
    assert layout.source_dir == root / "tests" / "manual"
    assert layout.locale_root == root / "tests" / "locale"
    assert layout.default_build_root == root / "build" / "tests"
    config = MultiLanguageBuildConfig.from_environment({}, root)
    assert config.source_dir == layout.source_dir and config.build_root == root / "build" / "tests"
    assert config.for_language("vi").po_path == root / "tests/locale/vi/LC_MESSAGES/blender_manual.po"
    assert config.sphinx_values("vi")["locale_dirs"] == ["../../build/tests/.i18n_shards/locale", "../locale/"]
    # The snapshot handed to Sphinx children carries the mode.
    snapshot = tmp_path / "snapshot.json"
    config.to_json(snapshot)
    assert json.loads(snapshot.read_text())["inputs"]["test_mode"] is True
    assert MultiLanguageBuildConfig.from_json(snapshot) == config


def test_environment_overrides_the_project_setting(tmp_path):
    root = _tree(tmp_path, test=True)
    assert not project_layout(root, {"BF_TEST_MODE": "0"}).test_mode
    assert project_layout(root, {"BF_TEST_MODE": "1"}).test_mode
    production = _tree(tmp_path / "production", test=False)
    assert not project_layout(production, {}).test_mode


@pytest.mark.parametrize("setting", ['TEST_LOCALE_DIR = "locale"\n', 'TEST_BUILD_DIR = "manual/build"\n',
                                     'TEST_DATA_DIR = "../elsewhere"\n'])
def test_test_paths_never_overlap_production_trees_or_leave_the_root(tmp_path, setting):
    root = _tree(tmp_path, test=True, settings=setting)
    with pytest.raises(BuildConfigError):
        project_layout(root, {})


def test_project_root_is_found_from_a_nested_source(tmp_path):
    root = _tree(tmp_path, test=True)
    assert project_root_for(root / "tests" / "manual" / "addons") == root
    assert project_root_for(tmp_path.parent, default=tmp_path) == tmp_path


def test_watcher_routes_test_sources_and_catalogues(tmp_path):
    root = _tree(tmp_path, test=True)
    router = Routing(root, ["en", "vi"], [])
    batch = router.route([root / "tests/locale/vi/LC_MESSAGES/blender_manual.po",
                          root / "tests/manual/addons/node_wrangler.rst"])
    assert batch.po == {"vi"} and batch.sources == {"addons/node_wrangler.rst"}
    assert root / "tests" / "manual" in router.watch_roots
    assert not batch.configuration


def test_nested_build_root_is_allowed_only_in_test_mode(tmp_path):
    test_root = _tree(tmp_path / "t", test=True, settings='TEST_BUILD_DIR = "build/tests"\n')
    assert managed_root(test_root, "build/tests") == test_root / "build" / "tests"
    with pytest.raises(ValueError):
        managed_root(test_root, "tests/manual/out")
    production = _tree(tmp_path / "p", test=False)
    with pytest.raises(ValueError):
        managed_root(production, "build/tests")
    assert managed_root(production, "build") == production / "build"
