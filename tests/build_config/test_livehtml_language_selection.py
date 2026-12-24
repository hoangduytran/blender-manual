"""``livehtml`` serves exactly one language; ``liveall`` serves every selected one.

Owner decision 2026-12-24 §1: ``livehtml`` must not silently ignore additional
languages. Several languages in ``BF_LANGS``/``--langs`` without an explicit
``--lang`` are a configuration error suggesting ``make liveall``; an explicit
``--lang`` wins over ``BF_LANGS``. Only ``BF_LANG`` on the make command line is
such a selection: make's own ``BF_LANG ?= en`` default and an environment
``BF_LANG`` are not forwarded as ``--lang``, so make and the bare launcher
apply one rule (``BF_LANGS``, else ``BF_LANG``, else English).
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

import launcher
from common.build_config import BuildConfigError, requested_languages

REPO_ROOT = Path(__file__).resolve().parents[2]
PO_FILENAME = "blender_manual.po"
LANGS_ON_DISK = ("vi", "ru")
LIVEALL_HINT = "make liveall"


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A minimal fake checkout with Vietnamese and Russian catalogues, used as the launcher's root."""
    root = (tmp_path / "repo").resolve()
    (root / "manual").mkdir(parents=True)
    (root / "manual" / "conf.py").write_text('project = "fake manual"\n', encoding="utf-8")
    for code in LANGS_ON_DISK:
        messages = root / "locale" / code / "LC_MESSAGES"
        messages.mkdir(parents=True)
        (messages / PO_FILENAME).write_text("", encoding="utf-8")
    monkeypatch.setattr(launcher, "PROJECT_ROOT", root)
    for name in ("BF_LANGS", "BF_LANG"):
        monkeypatch.delenv(name, raising=False)
    return root


def _resolve(argv: list[str]):
    args = launcher._parse(argv)
    return args, launcher.resolve(args)


# -- the selection rule -------------------------------------------------------

def test_no_requested_language_selects_english() -> None:
    assert launcher.livehtml_language(()) == "en"


def test_one_requested_language_is_selected_even_when_repeated() -> None:
    assert launcher.livehtml_language(["vi"]) == "vi"
    assert launcher.livehtml_language(["vi", "vi"]) == "vi"


def test_several_requested_languages_are_refused_with_the_liveall_hint() -> None:
    with pytest.raises(BuildConfigError, match=LIVEALL_HINT) as caught:
        launcher.livehtml_language(["en", "vi"])
    assert "en vi" in str(caught.value), "the message names what was selected"


# -- the one reader of BF_LANGS / BF_LANG ----------------------------------------

def test_requested_languages_prefers_bf_langs_then_bf_lang_then_nothing() -> None:
    assert requested_languages({"BF_LANGS": "vi, ru", "BF_LANG": "fr"}) == ("vi", "ru")
    assert requested_languages({"BF_LANG": "vi"}) == ("vi",)
    assert requested_languages({}) == ()


# -- resolve(): the launcher's single interpretation ---------------------------

def test_livehtml_refuses_several_languages_from_bf_langs(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BF_LANGS", "vi ru")
    with pytest.raises(BuildConfigError, match=LIVEALL_HINT):
        _resolve(["livehtml"])


def test_livehtml_refuses_several_languages_from_langs_option(project: Path) -> None:
    with pytest.raises(BuildConfigError, match=LIVEALL_HINT):
        _resolve(["livehtml", "--langs", "vi,ru"])


def test_livehtml_serves_the_one_language_of_bf_langs(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Before the decision this served English: the first configured language.
    monkeypatch.setenv("BF_LANGS", "vi")
    args, config = _resolve(["livehtml"])
    assert launcher.single_language(args, config) == "vi"


def test_explicit_lang_wins_over_several_bf_langs(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BF_LANGS", "vi ru")
    args, config = _resolve(["livehtml", "--lang", "ru"])
    assert launcher.single_language(args, config) == "ru"


def test_livehtml_serves_an_environment_bf_lang_when_bf_langs_is_unset(
        project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BF_LANG", "ru")
    args, config = _resolve(["livehtml"])
    assert launcher.single_language(args, config) == "ru"


def test_livehtml_prefers_bf_langs_over_an_environment_bf_lang(
        project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # An exported BF_LANG (e.g. from a shell profile) must not override BF_LANGS.
    monkeypatch.setenv("BF_LANG", "en")
    monkeypatch.setenv("BF_LANGS", "vi")
    args, config = _resolve(["livehtml"])
    assert launcher.single_language(args, config) == "vi"


def test_livehtml_refuses_several_bf_langs_despite_an_environment_bf_lang(
        project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BF_LANG", "ru")
    monkeypatch.setenv("BF_LANGS", "vi ru")
    with pytest.raises(BuildConfigError, match=LIVEALL_HINT):
        _resolve(["livehtml"])


def test_livehtml_without_any_selection_serves_english(project: Path) -> None:
    args, config = _resolve(["livehtml"])
    assert launcher.single_language(args, config) == "en"


def test_liveall_keeps_every_selected_language(project: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BF_LANGS", "vi ru")
    _, config = _resolve(["liveall"])
    assert config.language_codes == ("en", "vi", "ru")


# -- the Makefile forwards only a command-line BF_LANG as --lang ----------------

requires_make = pytest.mark.skipif(shutil.which("make") is None, reason="make is not installed")

def _make_dry_run(target: str, *assignments: str, environ: dict[str, str] | None = None) -> str:
    env = {key: value for key, value in os.environ.items() if key not in ("BF_LANG", "BF_LANGS")}
    env.update(environ or {})
    completed = subprocess.run(["make", "-n", "-C", str(REPO_ROOT), target, *assignments],
                               env=env, capture_output=True, text=True, check=True)
    return completed.stdout


@requires_make
@pytest.mark.parametrize("target", ["livehtml", "livehtml-direct"])
def test_make_default_bf_lang_is_not_an_explicit_selection(target: str) -> None:
    assert "--lang " not in _make_dry_run(target, "BF_LANGS=vi ru")


@requires_make
@pytest.mark.parametrize("target", ["livehtml", "livehtml-direct"])
def test_make_forwards_bf_lang_given_on_the_command_line(target: str) -> None:
    assert '--lang "vi"' in _make_dry_run(target, "BF_LANG=vi")
    assert '--lang "vi"' in _make_dry_run(target, "BF_LANG=vi", "BF_LANGS=vi ru")


@requires_make
@pytest.mark.parametrize("target", ["livehtml", "livehtml-direct"])
def test_make_leaves_an_environment_bf_lang_to_the_launcher(target: str) -> None:
    assert "--lang " not in _make_dry_run(target, environ={"BF_LANG": "ru"})


@requires_make
def test_make_empty_bf_lang_on_the_command_line_is_no_selection() -> None:
    # Forwarded as --lang "", which resolve() treats as unselected (blank after strip).
    assert '--lang ""' in _make_dry_run("livehtml", "BF_LANG=")


@requires_make
@pytest.mark.parametrize(("target", "expected"), [
    ("html", '--lang "en"'),
    ("resources", '--lang "en"'),
])
def test_make_other_single_language_targets_keep_forwarding_bf_lang(target: str, expected: str) -> None:
    assert expected in _make_dry_run(target)


@requires_make
def test_make_liveall_passes_no_single_language() -> None:
    output = _make_dry_run("liveall", "BF_LANGS=vi ru")
    assert "--lang " not in output and '--langs "vi ru"' in output
