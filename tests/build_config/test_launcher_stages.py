"""Launcher stages with Find and Incremental LiveHTML installed, switched off, or missing.

Runs ``launcher.main`` over a small fake project; ``run``/``spawn`` record the
child commands instead of starting them, so no build, server or rebuilder runs.

Run: python3 -m pytest tests/build_config/test_launcher_stages.py -q
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

import launcher  # noqa: E402
from common import build_commands, shared_resources  # noqa: E402

INDEX_BUILDER = build_commands.INDEX_BUILDER_SCRIPT
SHARD_COMPILER = build_commands.SMART_MO_SCRIPT


class _Child:
    def poll(self) -> int:
        return 0


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """en + vi + ru with existing output, Find and Incremental LiveHTML installed."""
    root = tmp_path / "proj"
    for lang in ("vi", "ru"):
        po = root / "locale" / lang / "LC_MESSAGES" / "blender_manual.po"
        po.parent.mkdir(parents=True)
        po.write_text("", encoding="utf-8")
    (root / "manual").mkdir()
    for lang in ("en", "vi", "ru"):
        (root / "build" / lang).mkdir(parents=True)
        (root / "build" / lang / "index.html").write_text("x", encoding="utf-8")
    for script in (INDEX_BUILDER, SHARD_COMPILER):
        (root / script).parent.mkdir(parents=True)
        (root / script).write_text("", encoding="utf-8")
    # English has published build/shared earlier (Feature B: consumers start only after that).
    shared_resources.publish(root / "build" / "shared")
    monkeypatch.setattr(launcher, "PROJECT_ROOT", root)
    for name in [k for k in os.environ if k.startswith("BF_")]:
        monkeypatch.delenv(name)
    return root


def _kind(argv: list[str]) -> str:
    text = " ".join(argv)
    for marker, kind in (("--pre-build", "autobuild"), ("index_builder.py", "index"),
                         ("serve_docs.py", "serve"), ("smart_mo_compile.py", "mo"),
                         ("sphinx-build", "sphinx")):
        if marker in text:
            return kind
    return text


def launch(monkeypatch: pytest.MonkeyPatch, *argv: str) -> tuple[object, list[tuple[str, list[str]]]]:
    calls: list[tuple[str, list[str]]] = []
    monkeypatch.setattr(launcher, "run", lambda a, env, check=True: calls.append((_kind(list(map(str, a))), list(map(str, a)))) or 0)
    def spawn(a, env):
        argv = list(map(str, a))
        calls.append((_kind(argv), argv))
        if _kind(argv) == "autobuild" and str(launcher.PROJECT_ROOT / "build" / "en") in argv:
            shared_resources.publish(launcher.PROJECT_ROOT / "build" / "shared")   # its initial build
        return _Child()
    monkeypatch.setattr(launcher, "spawn", spawn)
    monkeypatch.setattr(launcher, "terminate_all", lambda children: None)
    try:
        code: object = launcher.main([*argv, "--no-open"])
    except SystemExit as exc:
        code = exc.code
    return code, calls


def _serve(calls) -> list[str]:
    return [argv for kind, argv in calls if kind == "serve" and "--kill" not in argv][-1]


def test_build_runs_the_search_index_stage_when_find_is_installed(project, monkeypatch) -> None:
    code, calls = launch(monkeypatch, "build")
    assert code == 0
    assert [k for k, _ in calls] == ["sphinx", "mo", "sphinx", "mo", "sphinx", "index", "index"]


@pytest.mark.parametrize("missing", [False, True], ids=["no-find", "find-missing"])
def test_build_without_find_keeps_every_other_stage(project, monkeypatch, missing: bool) -> None:
    if missing:
        (project / INDEX_BUILDER).unlink()
    code, calls = launch(monkeypatch, "build", *([] if missing else ["--no-find"]))
    assert code == 0
    assert [k for k, _ in calls] == ["sphinx", "mo", "sphinx", "mo", "sphinx"]


@pytest.mark.parametrize("langs, built", [(None, ["en", "ru", "vi"]), ("vi", ["en", "vi"])],
                         ids=["multi-language", "single-language"])
def test_liveall_without_find_starts_rebuilders_and_server(project, monkeypatch, langs, built) -> None:
    code, calls = launch(monkeypatch, "liveall", "--no-find", *(["--langs", langs] if langs else []))
    assert code == 0
    assert "index" not in [k for k, _ in calls]
    autobuilds = [argv for kind, argv in calls if kind == "autobuild"]
    assert [argv[argv.index("-D") + 1] for argv in autobuilds] == [f"language={lang}" for lang in built]
    assert "--no-find" in _serve(calls) and "--no-search-html-rebuild" in _serve(calls)


def test_liveall_with_find_builds_indexes_before_the_rebuilders(project, monkeypatch) -> None:
    code, calls = launch(monkeypatch, "liveall")
    kinds = [k for k, _ in calls]
    assert code == 0 and kinds[:2] == ["index", "index"] and kinds.count("autobuild") == 3
    assert "--no-find" not in _serve(calls)


def test_livehtml_is_independent_of_find(project, monkeypatch) -> None:
    with_find = launch(monkeypatch, "livehtml", "--lang", "vi")
    without = launch(monkeypatch, "livehtml", "--lang", "vi", "--no-find")
    assert with_find == without and [k for k, _ in with_find[1]] == ["autobuild"]


def test_serve_passes_no_find_to_the_server(project, monkeypatch) -> None:
    assert "--no-find" not in _serve(launch(monkeypatch, "serve")[1])
    assert "--no-find" in _serve(launch(monkeypatch, "serve", "--no-find")[1])


@pytest.mark.parametrize("missing", [False, True], ids=["no-find", "find-missing"])
def test_search_index_command_needs_find(project, monkeypatch, missing: bool) -> None:
    if missing:
        (project / INDEX_BUILDER).unlink()
    code, calls = launch(monkeypatch, "search-index", *([] if missing else ["--no-find"]))
    assert code == 2 and calls == []


def test_search_index_command_with_find(project, monkeypatch) -> None:
    code, calls = launch(monkeypatch, "search-index")
    assert code == 0 and [k for k, _ in calls] == ["index", "index"]


def test_liveall_server_gets_explicit_live_and_serve_does_not(project, monkeypatch) -> None:
    liveall = _serve(launch(monkeypatch, "liveall")[1])
    serve = _serve(launch(monkeypatch, "serve")[1])
    assert "--live" in liveall and "--no-search-html-rebuild" in liveall
    assert "--live" not in serve and "--no-search-html-rebuild" not in serve


def _autobuild(calls, lang: str) -> list[str]:
    return next(argv for kind, argv in calls if kind == "autobuild" and f"language={lang}" in argv)


def test_liveall_without_incremental_stops_watching_the_po_but_keeps_the_shard_compiler(project, monkeypatch) -> None:
    code, calls = launch(monkeypatch, "liveall", "--no-incremental")
    vi = _autobuild(calls, "vi")
    assert code == 0 and "--pre-build" in vi
    assert str(project / "locale" / "vi" / "LC_MESSAGES") not in vi
    assert "--no-incremental" in _serve(calls) and "--no-find" not in _serve(calls)
    assert str(project / "locale" / "vi" / "LC_MESSAGES") in _autobuild(launch(monkeypatch, "liveall")[1], "vi")


def test_serve_passes_no_incremental_to_the_server(project, monkeypatch) -> None:
    assert "--no-incremental" not in _serve(launch(monkeypatch, "serve")[1])
    assert "--no-incremental" in _serve(launch(monkeypatch, "serve", "--no-incremental")[1])


def test_build_is_the_same_with_incremental_switched_off(project, monkeypatch) -> None:
    assert launch(monkeypatch, "build")[1] == launch(monkeypatch, "build", "--no-incremental")[1]


def test_without_the_feature_no_shard_stage_runs(project, monkeypatch) -> None:
    (project / SHARD_COMPILER).unlink()
    code, calls = launch(monkeypatch, "build")
    assert code == 0 and [k for k, _ in calls] == ["sphinx", "sphinx", "sphinx", "index", "index"]
    code, calls = launch(monkeypatch, "livehtml", "--lang", "vi")
    assert "--pre-build" not in calls[0][1]
    assert "--no-incremental" in _serve(launch(monkeypatch, "serve")[1])


@pytest.mark.parametrize("find, incremental", [(True, True), (True, False), (False, True), (False, False)])
def test_find_and_incremental_switch_independently(project, monkeypatch, find: bool, incremental: bool) -> None:
    flags = [*([] if find else ["--no-find"]), *([] if incremental else ["--no-incremental"])]
    code, calls = launch(monkeypatch, "liveall", *flags)
    kinds = [k for k, _ in calls]
    assert code == 0 and kinds.count("autobuild") == 3
    assert ("index" in kinds) is find
    assert ("--no-find" not in _serve(calls)) is find
    assert ("--no-incremental" not in _serve(calls)) is incremental
