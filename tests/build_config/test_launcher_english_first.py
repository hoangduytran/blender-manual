"""English-first build orchestration (owner decision 2026-12-06, Feature B).

English is the only producer of build/shared; every other language consumes it. The launcher
builds English first, whatever order was requested. It starts another language only once English
has published build/shared (common/shared_resources.py), and starts none after a failed English
build. A Vietnamese-only build reuses a valid published tree without rebuilding English.

The stage functions run in-process. ``build_language`` and ``spawn`` are replaced by fakes that
record the order and, for English, publish (or fail to publish) a real build/shared, so no Sphinx
process runs.
"""

from __future__ import annotations

import dataclasses
import sys
from pathlib import Path

import pytest

TOOLS = Path(__file__).resolve().parents[2] / "tools"
sys.path.insert(0, str(TOOLS))

import launcher  # noqa: E402
from common import shared_resources  # noqa: E402
from common.build_config import MultiLanguageBuildConfig  # noqa: E402
from common.constants import SHARED_ASSETS_OWNER_LANGUAGE, SHARED_ASSETS_READY_STAMP  # noqa: E402

OWNER = SHARED_ASSETS_OWNER_LANGUAGE


def make_config(tmp_path: Path, languages: list[str], *, enabled: bool = True) -> MultiLanguageBuildConfig:
    config = MultiLanguageBuildConfig.from_inputs(
        tmp_path, languages=languages, build_root=tmp_path / "build",
        _available_languages=("en", "ru", "vi", "zh-hans"), _po_stats={})
    # dataclasses.replace, not SharedAssetsConfig(...): the class lives in common.build_config
    # here and in common.feature_settings after the common-infrastructure packet.
    return dataclasses.replace(config, shared_assets=dataclasses.replace(config.shared_assets, enabled=enabled))


def publish_english(config: MultiLanguageBuildConfig) -> None:
    shared = shared_resources.shared_dir_for(config)
    (shared / "_images").mkdir(parents=True, exist_ok=True)
    (shared / "_images" / "a.png").write_bytes(b"png")
    shared_resources.publish(shared)


class FakeBuilds:
    """Records each build with the shared readiness problems seen at its start."""

    def __init__(self, *, english: str = "publish") -> None:
        self.english = english          # "publish" | "fail" | "silent" (succeeds, publishes nothing)
        self.calls: list[tuple[str, list[str]]] = []

    def __call__(self, config, code, *, quiet=False) -> None:
        self.calls.append((code, shared_resources.readiness_problems(shared_resources.shared_dir_for(config))))
        if code != OWNER:
            return
        if self.english == "fail":
            raise SystemExit(2)          # what launcher.run does on a non-zero exit
        if self.english == "publish":
            publish_english(config)

    @property
    def order(self) -> list[str]:
        return [code for code, _ in self.calls]


@pytest.fixture
def builds(monkeypatch: pytest.MonkeyPatch) -> FakeBuilds:
    fake = FakeBuilds()
    monkeypatch.setattr(launcher, "build_language", fake)
    return fake


@pytest.mark.parametrize("requested, expected", [
    (("vi", "en"), ["en", "vi"]),
    (("ru", "vi", "en"), ["en", "ru", "vi"]),
    (("vi", "en", "vi"), ["en", "vi"]),
])
def test_requested_order_is_executed_english_first(tmp_path, builds, requested, expected) -> None:
    config = make_config(tmp_path, list(requested))
    launcher.build_languages(config, requested, quiet=True)
    assert builds.order == expected


def test_consumers_start_only_after_english_published(tmp_path, builds) -> None:
    config = make_config(tmp_path, ["ru", "vi", "en"])
    launcher.build_languages(config, ("ru", "vi", "en"), quiet=True)
    assert builds.calls[0][0] == OWNER
    assert all(problems == [] for code, problems in builds.calls if code != OWNER)


@pytest.mark.parametrize("english", ["fail", "silent"])
def test_failed_english_preparation_starts_no_dependent_build(tmp_path, monkeypatch, english) -> None:
    fake = FakeBuilds(english=english)
    monkeypatch.setattr(launcher, "build_language", fake)
    config = make_config(tmp_path, ["vi", "ru", "en"])
    with pytest.raises(SystemExit):
        launcher.build_languages(config, ("vi", "ru", "en"), quiet=True)
    assert fake.order == [OWNER]


def test_vietnamese_only_build_reuses_valid_shared_without_english(tmp_path, builds) -> None:
    config = make_config(tmp_path, ["vi"])
    publish_english(config)
    launcher.cmd_html(config, "vi", quiet=True)
    assert builds.order == ["vi"]


def test_vietnamese_only_build_with_missing_shared_builds_english_first(tmp_path, builds, capsys) -> None:
    config = make_config(tmp_path, ["vi"])
    launcher.cmd_html(config, "vi", quiet=True)
    assert builds.order == ["en", "vi"]
    assert builds.calls[1][1] == []
    assert SHARED_ASSETS_READY_STAMP in capsys.readouterr().out


def test_published_file_gone_makes_english_repair_before_vietnamese(tmp_path, builds) -> None:
    config = make_config(tmp_path, ["vi"])
    publish_english(config)
    (shared_resources.shared_dir_for(config) / "_images" / "a.png").unlink()
    launcher.cmd_html(config, "vi", quiet=True)
    assert builds.order == ["en", "vi"]


def test_ensure_builds_missing_languages_english_first(tmp_path, builds) -> None:
    config = make_config(tmp_path, ["vi", "ru"])
    launcher.cmd_ensure(config, quiet=True)
    assert builds.order == ["en", "vi", "ru"]


def test_ensure_with_english_present_and_published_builds_only_the_missing(tmp_path, builds) -> None:
    config = make_config(tmp_path, ["vi"])
    (config.for_language("en").output_dir).mkdir(parents=True)
    (config.for_language("en").output_dir / "index.html").write_text("en")
    publish_english(config)
    launcher.cmd_ensure(config, quiet=True)
    assert builds.order == ["vi"]


def test_disabled_shared_assets_has_no_gate(tmp_path, builds) -> None:
    config = make_config(tmp_path, ["vi"], enabled=False)
    launcher.cmd_html(config, "vi", quiet=True)
    assert builds.order == ["vi"]


class FakeChild:
    def __init__(self, alive: bool) -> None:
        self.alive = alive

    def poll(self):
        return None if self.alive else 1


def fake_spawning(monkeypatch, config, *, english_publishes: bool) -> list[str]:
    started: list[str] = []
    monkeypatch.setattr(launcher.commands, "autobuild_argv", lambda config, code, **_: [code])
    monkeypatch.setattr(launcher.commands, "child_environment", lambda config, code, base=None: {})

    def spawn(argv, env):
        code = argv[0]
        started.append(code)
        if code == OWNER and english_publishes:
            publish_english(config)      # the rebuilder's initial build
        return FakeChild(alive=english_publishes or code != OWNER)
    monkeypatch.setattr(launcher, "spawn", spawn)
    return started


def test_liveall_starts_other_rebuilders_after_english_published(tmp_path, monkeypatch) -> None:
    config = make_config(tmp_path, ["vi", "ru"])
    started = fake_spawning(monkeypatch, config, english_publishes=True)
    launcher.start_live_rebuilders(config, [])
    assert started == ["en", "vi", "ru"]


def test_liveall_starts_no_other_rebuilder_when_english_ends_unpublished(tmp_path, monkeypatch) -> None:
    config = make_config(tmp_path, ["vi", "ru"])
    started = fake_spawning(monkeypatch, config, english_publishes=False)
    with pytest.raises(SystemExit):
        launcher.start_live_rebuilders(config, [])
    assert started == ["en"]


def test_liveall_ignores_a_publication_older_than_the_english_rebuilder(tmp_path, monkeypatch) -> None:
    config = make_config(tmp_path, ["vi"])
    publish_english(config)              # previous session's stamp
    shared = shared_resources.shared_dir_for(config)
    stale = shared_resources.published_ns(shared)
    assert stale is not None
    ticks = iter(range(100))
    assert not shared_resources.wait_for_publication(
        shared, stale + 1, lambda: True, timeout_s=3, sleep=lambda _: None, clock=lambda: next(ticks))
