"""Feature settings sections: ownership and compatibility with existing snapshots.

``data/snapshot_before_feature_sections.json`` was written by the resolver as it
was before the sections existed (commit 0f4b1645b), with non-default values for
every feature. Loading it must give back the same bytes, fingerprints and
``conf.py`` values.

Run: python3 -m pytest tests/build_config/test_feature_settings.py -q
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from common.build_config import BuildConfigError, MultiLanguageBuildConfig  # noqa: E402
from common.feature_settings import (  # noqa: E402
    FEATURE_SECTIONS,
    RepeatableSettings,
    SearchIndexSettings,
    SharedAssetsConfig,
)

GOLDEN = Path(__file__).parent / "data" / "snapshot_before_feature_sections.json"

#: conf.py names in the order the pre-section resolver emitted them.
SPHINX_VALUE_ORDER = [
    "language", "locale_dirs", "gettext_compact", "html_use_opensearch",
    "is_pilling_repeatable", "is_check_repeatable", "repeatable_pickle_filename",
    "repeatable_po_filename", "repeatable_mismatch_filename", "shared_assets_enabled",
    "shared_assets_subdirs", "shared_assets_link_mode", "shared_assets_copy_new",
    "shared_assets_root", "shared_assets_override_root", "intersphinx_cache_limit",
]


@pytest.fixture
def golden(tmp_path: Path) -> tuple[Path, str]:
    """The old snapshot, pointed at a project laid out like the one it described."""
    project = tmp_path / "proj"
    for lang in ("vi", "ru"):
        po = project / "locale" / lang / "LC_MESSAGES" / "blender_manual.po"
        po.parent.mkdir(parents=True)
        po.write_text("", encoding="utf-8")
    (project / "manual").mkdir()
    text = GOLDEN.read_text(encoding="utf-8").replace("@PROJECT@", str(project.resolve()))
    path = tmp_path / "old.json"
    path.write_text(text, encoding="utf-8")
    return path, text


def test_snapshot_written_before_the_sections_round_trips_byte_identically(golden, tmp_path: Path) -> None:
    path, text = golden
    config = MultiLanguageBuildConfig.from_json(path)
    assert config.to_json(tmp_path / "new.json").read_text(encoding="utf-8") == text
    assert json.loads(text)["fingerprints"] == config.snapshot()["fingerprints"]


def test_old_snapshot_values_land_in_their_feature_sections(golden) -> None:
    config = MultiLanguageBuildConfig.from_json(golden[0])
    assert config.feature(RepeatableSettings) == RepeatableSettings(check=False, pilling=True)
    assert config.feature(SharedAssetsConfig) == SharedAssetsConfig(
        subdirs=("_static", "_images"), link_mode="copy", copy_new=False, root="shared_x")
    values = config.sphinx_values("vi")
    assert list(values) == SPHINX_VALUE_ORDER
    assert values["is_pilling_repeatable"] is True and values["is_check_repeatable"] is False
    assert values["shared_assets_subdirs"] == ["_static", "_images"]


def test_each_section_round_trips_its_own_inputs() -> None:
    for section in (RepeatableSettings(check=False, pilling=True),
                    SharedAssetsConfig(enabled=False, subdirs=("_static",), link_mode="copy"),
                    SearchIndexSettings()):
        stored = json.loads(json.dumps(section.inputs()))
        assert type(section).from_inputs(stored) == section
        assert stored == {}, "from_inputs must take exactly the keys inputs() wrote"


def test_unknown_input_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(TypeError, match="unknown build configuration inputs: not_a_feature"):
        MultiLanguageBuildConfig.from_inputs(tmp_path, _available_languages=("en",), not_a_feature=1)


def test_environment_overrides_reach_the_owning_section(tmp_path: Path) -> None:
    config = MultiLanguageBuildConfig.from_environment(
        {"BF_CHECK_REPEATABLE": "0"}, tmp_path, check_repeatable=True, pilling_repeatable=True)
    assert config.feature(RepeatableSettings) == RepeatableSettings(check=True, pilling=True)


def test_sections_are_explicit_and_findable(tmp_path: Path) -> None:
    config = MultiLanguageBuildConfig.from_inputs(tmp_path, _available_languages=("en",))
    assert tuple(type(section) for section in config.features) == FEATURE_SECTIONS
    with pytest.raises(BuildConfigError):
        config.feature(os.PathLike)  # type: ignore[type-abstract]
