"""Unit tests for the canonical build configuration (``tools/common/build_config.py``).

Invariant protected: **one resolver, deterministic identity**.  The manual is
built for several languages by several cooperating processes (Make, the
launcher, ``smart_mo_compile``, ``sphinx-build``, ``serve_docs``, the search
indexer).  Every one of them must see the *same* answer to "what are we
building, where, and with which options", and the identity Sphinx uses to
decide how much of a build to redo must change only when something that
genuinely affects that stage changes.

These tests are written against the API contract in
``project_files/redesign/reduce_make_time/build_config_design.md``:

* section 4 -- the dataclasses, constructors, projections and fingerprints;
* section 5 -- which option belongs to which projection (ENV / HTML / POST / RT);
* section 6 -- the identity decisions (``check_repeatable`` is post-build only,
  intersphinx is a runtime policy, ``locale_dirs`` derives from ``build_root``);
* section 7 -- the ``sphinx_values()`` boundary consumed by ``manual/conf.py``;
* section 9 -- the enumerated RED-first test list this file implements.

The module under test does not exist yet, so this file is RED with an
``ImportError`` at collection time; it must stay RED until every function
below passes.  No Sphinx is involved: a throw-away project tree is created
under ``tmp_path`` with ``manual/conf.py`` and ``locale/<lang>/LC_MESSAGES/
blender_manual.po`` for vi, ru and zh-hans (plus a ``locale/fr`` directory
*without* a PO, which must never be detected).

Run: python3 -m pytest tests/build_config/test_build_config.py -q
"""

from __future__ import annotations

import dataclasses
import json
import os
import pickle
import re
from pathlib import Path
from typing import Any, Mapping

import pytest

# Imported directly on purpose (no importorskip): the contract says this module
# is the single resolver, and its absence must be a failure, not a skip.
from common import build_config  # noqa: E402
from common.build_config import (  # noqa: E402
    BuildConfigError,
    LanguageBuildConfig,
    MultiLanguageBuildConfig,
    ServerConfig,
    SharedAssetsConfig,
    TranslationOptions,
    diff_snapshots,
    format_diff,
    sphinx_config_for_this_process,
)

REPO_ROOT: Path = Path(__file__).resolve().parents[2]
RESOLVER_MODULE: Path = REPO_ROOT / "tools" / "common" / "build_config.py"

# Contract section 4 module constants.  Their *values* are used below so that a
# module exporting them under a different name fails only the constants test.
CONTRACT_SNAPSHOT_FILENAME = ".build_config.json"
CONTRACT_ENV_BUILD_CONFIG = "BF_BUILD_CONFIG"
CONTRACT_ENV_LANGUAGE = "BF_LANG"

DOMAIN = "blender_manual"
PO_FILENAME = f"{DOMAIN}.po"

#: Languages the fake project has a PO for (deliberately not alphabetical).
LANGS_ON_DISK: tuple[str, ...] = ("vi", "ru", "zh-hans")
#: Expected ``available_languages``: English first, the rest sorted.
AVAILABLE: tuple[str, ...] = ("en", "ru", "vi", "zh-hans")
#: The "requested order" used by most tests (matches the design's examples).
REQUESTED: tuple[str, ...] = ("en", "vi", "ru", "zh-hans")
BF_LANGS_REQUESTED = " ".join(REQUESTED)

SHA256_HEX = re.compile(r"^[0-9a-f]{64}$")


# ---------------------------------------------------------------------------
# Fixtures and helpers
# ---------------------------------------------------------------------------


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    """A minimal fake checkout: manual/conf.py + three PO files + one empty locale."""
    root = (tmp_path / "repo").resolve()
    (root / "manual").mkdir(parents=True)
    (root / "manual" / "conf.py").write_text('project = "fake manual"\n', encoding="utf-8")
    for lang in LANGS_ON_DISK:
        lc_messages = root / "locale" / lang / "LC_MESSAGES"
        lc_messages.mkdir(parents=True)
        (lc_messages / PO_FILENAME).write_text("", encoding="utf-8")
    # A locale directory with NO catalogue: must never count as available.
    (root / "locale" / "fr").mkdir()
    return root


def _po_path(root: Path, lang: str) -> Path:
    return root / "locale" / lang / "LC_MESSAGES" / PO_FILENAME


def _env(**overrides: str) -> dict[str, str]:
    """An environment mapping requesting the four languages in REQUESTED order."""
    env = {"BF_LANGS": BF_LANGS_REQUESTED}
    env.update(overrides)
    return env


def _from_env(root: Path, **overrides: str) -> MultiLanguageBuildConfig:
    return MultiLanguageBuildConfig.from_environment(_env(**overrides), root)


def _codes(cfg: MultiLanguageBuildConfig) -> tuple[str, ...]:
    return tuple(lc.language for lc in cfg.languages)


def _translated_codes(cfg: MultiLanguageBuildConfig) -> tuple[str, ...]:
    return tuple(lc.language for lc in cfg.languages if lc.is_translated)


def _all_fingerprints(cfg: MultiLanguageBuildConfig) -> dict[str, str]:
    """Every fingerprint the contract defines, keyed ``<projection>[:<lang>]``."""
    fps: dict[str, str] = {
        "invocation": cfg.invocation_fingerprint(),
        "post_build": cfg.post_build_fingerprint(),
        "runtime": cfg.runtime_fingerprint(),
        "client": cfg.client_fingerprint(),
    }
    for lang in _codes(cfg):
        fps[f"env:{lang}"] = cfg.sphinx_env_fingerprint(lang)
        fps[f"html:{lang}"] = cfg.sphinx_html_fingerprint(lang)
    for lang in _translated_codes(cfg):
        fps[f"translation:{lang}"] = cfg.translation_fingerprint(lang)
    return fps


def _all_projections(cfg: MultiLanguageBuildConfig) -> dict[str, dict]:
    """Every projection the contract defines, keyed like :func:`_all_fingerprints`."""
    projections: dict[str, dict] = {
        "invocation": cfg.invocation_projection(),
        "post_build": cfg.post_build_projection(),
        "runtime": cfg.runtime_projection(),
        "client": cfg.client_projection(),
    }
    for lang in _codes(cfg):
        projections[f"env:{lang}"] = cfg.sphinx_env_projection(lang)
        projections[f"html:{lang}"] = cfg.sphinx_html_projection(lang)
    for lang in _translated_codes(cfg):
        projections[f"translation:{lang}"] = cfg.translation_projection(lang)
    return projections


def _assert_only_these_changed(
    before: Mapping[str, str], after: Mapping[str, str], expected_changed: set[str]
) -> None:
    """Assert exactly ``expected_changed`` fingerprint keys differ between two runs."""
    assert before.keys() == after.keys(), (
        f"fingerprint key sets differ: {sorted(before.keys() ^ after.keys())}"
    )
    changed = {key for key in before if before[key] != after[key]}
    assert changed == expected_changed, (
        f"expected only {sorted(expected_changed)} to change, "
        f"but changed={sorted(changed)}; "
        f"unexpectedly changed={sorted(changed - expected_changed)}, "
        f"unexpectedly unchanged={sorted(expected_changed - changed)}"
    )


def _walk(obj: Any, path: str = "$"):
    """Yield ``(json_path, value)`` for every leaf and container in a JSON-like tree."""
    yield path, obj
    if isinstance(obj, dict):
        for key, value in obj.items():
            yield from _walk(value, f"{path}.{key}")
    elif isinstance(obj, (list, tuple)):
        for index, value in enumerate(obj):
            yield from _walk(value, f"{path}[{index}]")


def _assert_keys_sorted(obj: Any, where: str) -> None:
    for path, node in _walk(obj):
        if isinstance(node, dict):
            keys = list(node.keys())
            assert keys == sorted(keys), f"{where}: keys not sorted at {path}: {keys}"


def _assert_no_absolute_paths(obj: Any, root: Path, where: str) -> None:
    root_text = str(root)
    for path, node in _walk(obj):
        if isinstance(node, str):
            assert not node.startswith("/"), f"{where}: absolute POSIX path at {path}: {node!r}"
            assert not re.match(r"^[A-Za-z]:[\\/]", node), f"{where}: absolute Windows path at {path}: {node!r}"
            assert "\\" not in node, f"{where}: backslash (non-POSIX) path at {path}: {node!r}"
            assert root_text not in node, f"{where}: project root leaked into {path}: {node!r}"


# ---------------------------------------------------------------------------
# Module constants (contract section 4)
# ---------------------------------------------------------------------------


def test_module_constants_match_the_contract() -> None:
    from common import constants

    missing = [name for name in ("DEFAULT_LANGUAGE", "SNAPSHOT_FILENAME", "ENV_BUILD_CONFIG", "ENV_LANGUAGE")
               if not hasattr(build_config, name)]
    assert not missing, f"contract section 4 names missing from common.build_config: {missing}"
    assert build_config.DEFAULT_LANGUAGE == "en" == constants.DEFAULT_LANGUAGE
    assert build_config.SNAPSHOT_FILENAME == CONTRACT_SNAPSHOT_FILENAME
    assert build_config.SNAPSHOT_FILENAME == constants.BUILD_CONFIG_SNAPSHOT_FILENAME
    assert build_config.ENV_BUILD_CONFIG == CONTRACT_ENV_BUILD_CONFIG
    assert build_config.ENV_LANGUAGE == CONTRACT_ENV_LANGUAGE
    assert issubclass(BuildConfigError, ValueError)


# ---------------------------------------------------------------------------
# 1 / 2  Equality and fingerprint identity for identical inputs
# ---------------------------------------------------------------------------


def test_identical_from_inputs_calls_produce_equal_configs(project: Path) -> None:
    first = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    second = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    assert first == second
    assert first.for_language("vi") == second.for_language("vi")
    assert first.languages == second.languages


def test_identical_from_inputs_calls_produce_identical_fingerprints_for_every_projection(project: Path) -> None:
    first = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    second = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    assert _all_fingerprints(first) == _all_fingerprints(second)
    assert _all_projections(first) == _all_projections(second)


def test_fingerprints_are_sha256_hex_digests(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    for name, digest in _all_fingerprints(cfg).items():
        assert isinstance(digest, str) and SHA256_HEX.match(digest), f"{name}: {digest!r} is not a sha256 hex digest"


# ---------------------------------------------------------------------------
# 3  from_environment: deterministic and the only interpreter of the env vars
# ---------------------------------------------------------------------------


def test_from_environment_is_deterministic_for_the_same_mapping(project: Path) -> None:
    mapping = _env(BUILDDIR="build_test", NO_INTERSPHINX="1", BF_CHECK_REPEATABLE="0")
    first = MultiLanguageBuildConfig.from_environment(mapping, project)
    second = MultiLanguageBuildConfig.from_environment(dict(mapping), project)
    assert first == second
    assert _all_fingerprints(first) == _all_fingerprints(second)


def test_from_environment_reads_space_separated_bf_langs(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_environment({"BF_LANGS": "en vi ru zh-hans"}, project)
    assert _codes(cfg) == ("en", "vi", "ru", "zh-hans")


def test_from_environment_reads_comma_separated_bf_langs(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_environment({"BF_LANGS": "en,vi,ru,zh-hans"}, project)
    assert _codes(cfg) == ("en", "vi", "ru", "zh-hans")
    mixed = MultiLanguageBuildConfig.from_environment({"BF_LANGS": "vi, zh-hans ,ru"}, project)
    assert _codes(mixed) == ("en", "vi", "zh-hans", "ru")


def test_from_environment_normalises_duplicates_and_odd_order_in_bf_langs(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_environment({"BF_LANGS": "vi en vi zh-hans"}, project)
    assert _codes(cfg) == ("en", "vi", "zh-hans"), "en must be first exactly once; duplicates removed; order kept"


def test_from_environment_falls_back_to_bf_lang_when_bf_langs_absent(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_environment({"BF_LANG": "vi"}, project)
    assert _codes(cfg) == ("en", "vi")
    english_only = MultiLanguageBuildConfig.from_environment({"BF_LANG": "en"}, project)
    assert _codes(english_only) == ("en",)


def test_from_environment_prefers_bf_langs_over_bf_lang(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_environment({"BF_LANGS": "en ru", "BF_LANG": "vi"}, project)
    assert _codes(cfg) == ("en", "ru")


def test_from_environment_reads_builddir(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_environment(_env(BUILDDIR="build_test"), project)
    assert cfg.build_root == project / "build_test"
    default = MultiLanguageBuildConfig.from_environment(_env(), project)
    assert default.build_root == project / "build"


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1", True), ("", False), ("0", False), (None, False)],
    ids=["one", "empty", "zero", "unset"],
)
def test_from_environment_reads_no_intersphinx(project: Path, value: str | None, expected: bool) -> None:
    env = _env() if value is None else _env(NO_INTERSPHINX=value)
    cfg = MultiLanguageBuildConfig.from_environment(env, project)
    assert cfg.no_intersphinx is expected, f"NO_INTERSPHINX={value!r} -> no_intersphinx should be {expected}"


@pytest.mark.parametrize(
    ("value", "expected"),
    [("0", False), ("1", True), ("yes", True), ("", True), (None, True)],
    ids=["zero", "one", "yes", "empty", "unset"],
)
def test_from_environment_reads_bf_check_repeatable(project: Path, value: str | None, expected: bool) -> None:
    env = _env() if value is None else _env(BF_CHECK_REPEATABLE=value)
    cfg = MultiLanguageBuildConfig.from_environment(env, project)
    assert cfg.check_repeatable is expected, f"BF_CHECK_REPEATABLE={value!r} -> check_repeatable should be {expected}"


@pytest.mark.parametrize(
    ("value", "expected"),
    [("1", True), ("0", False), ("", False), (None, False)],
    ids=["one", "zero", "empty", "unset"],
)
def test_from_environment_reads_is_pilling_repeatable(project: Path, value: str | None, expected: bool) -> None:
    env = _env() if value is None else _env(IS_PILLING_REPEATABLE=value)
    cfg = MultiLanguageBuildConfig.from_environment(env, project)
    assert cfg.pilling_repeatable is expected, f"IS_PILLING_REPEATABLE={value!r} -> pilling_repeatable should be {expected}"


def test_from_environment_reads_bf_shared_variables(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_environment(
        _env(
            BF_SHARED_ASSETS="0",
            BF_SHARED_SUBDIRS="_images",
            BF_SHARED_LINK_MODE="copy",
            BF_SHARED_COPY_NEW="0",
            BF_SHARED_ROOT="shared_root_here",
            BF_SHARED_OVERRIDE_ROOT="override_root_here",
        ),
        project,
    )
    assert cfg.shared_assets == SharedAssetsConfig(
        enabled=False,
        subdirs=("_images",),
        link_mode="copy",
        copy_new=False,
        root="shared_root_here",
        override_root="override_root_here",
    )
    two = MultiLanguageBuildConfig.from_environment(_env(BF_SHARED_SUBDIRS="_static _images"), project)
    assert two.shared_assets.subdirs == ("_static", "_images")


def test_from_environment_uses_contract_defaults_when_unset(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_environment({}, project)
    assert cfg.project_root == project
    assert cfg.source_dir == project / "manual"
    assert cfg.locale_root == project / "locale"
    assert cfg.build_root == project / "build"
    assert cfg.domain == DOMAIN
    assert _codes(cfg) == AVAILABLE, "no BF_LANGS/BF_LANG -> every available language"
    assert cfg.available_languages == AVAILABLE
    assert cfg.builder == "html"
    assert cfg.jobs == "auto"
    assert cfg.live is False
    assert cfg.no_intersphinx is False
    assert cfg.check_repeatable is True
    assert cfg.pilling_repeatable is False
    assert cfg.verbose is True
    assert cfg.shared_assets == SharedAssetsConfig()
    assert cfg.translation == TranslationOptions()
    assert cfg.server == ServerConfig()
    assert SharedAssetsConfig() == SharedAssetsConfig(
        enabled=True, subdirs=("_images", "_static"), link_mode="auto", copy_new=True, root="", override_root=""
    )
    assert TranslationOptions() == TranslationOptions(force_rebuild=False, no_touch_rst=True, verbose=False, quiet=False)
    assert ServerConfig() == ServerConfig(
        host="127.0.0.1", port=8000, autobuild_base_port=8081, delay=0, open_browser=True, extra_serve_opts=()
    )


def test_from_environment_ignores_unknown_variables(project: Path) -> None:
    baseline = MultiLanguageBuildConfig.from_environment({}, project)
    noisy = MultiLanguageBuildConfig.from_environment(
        {"HOME": "/nowhere", "BF_UNKNOWN_THING": "1", "PATH": "/usr/bin", "SOMETHING_ELSE": "x"}, project
    )
    assert noisy == baseline
    assert _all_fingerprints(noisy) == _all_fingerprints(baseline)


# ---------------------------------------------------------------------------
# Language ordering and detection
# ---------------------------------------------------------------------------


def test_languages_put_english_first_exactly_once_regardless_of_input_order(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=("vi", "en", "zh-hans", "en"))
    assert _codes(cfg) == ("en", "vi", "zh-hans")
    assert _codes(cfg).count("en") == 1
    no_en_requested = MultiLanguageBuildConfig.from_inputs(project, languages=("ru", "vi"))
    assert _codes(no_en_requested) == ("en", "ru", "vi"), "en is added even when not requested"


def test_languages_preserve_requested_order_after_english(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=("zh-hans", "ru", "vi"))
    assert _codes(cfg) == ("en", "zh-hans", "ru", "vi")


def test_languages_none_selects_every_available_language_on_disk(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=None)
    assert _codes(cfg) == AVAILABLE
    assert _codes(cfg) == cfg.available_languages


def test_requested_language_without_po_on_disk_raises_build_config_error(project: Path) -> None:
    with pytest.raises(BuildConfigError):
        MultiLanguageBuildConfig.from_inputs(project, languages=("en", "fr"))  # dir exists, no PO
    with pytest.raises(BuildConfigError):
        MultiLanguageBuildConfig.from_inputs(project, languages=("xx",))  # no dir at all
    with pytest.raises(BuildConfigError):
        MultiLanguageBuildConfig.from_environment({"BF_LANGS": "en fr"}, project)


def test_english_never_requires_a_po_file(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=("en",))
    assert _codes(cfg) == ("en",)
    assert not _po_path(project, "en").exists()


def test_available_languages_are_detected_on_disk_and_exclude_locales_without_po(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=("en",))
    assert cfg.available_languages == AVAILABLE
    assert "fr" not in cfg.available_languages
    assert isinstance(cfg.available_languages, tuple)


def test_available_languages_do_not_depend_on_the_requested_subset(project: Path) -> None:
    subset = MultiLanguageBuildConfig.from_inputs(project, languages=("en", "vi"))
    everything = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    assert subset.available_languages == everything.available_languages == AVAILABLE
    assert subset.sphinx_html_projection("en") == everything.sphinx_html_projection("en")
    assert subset.sphinx_html_fingerprint("en") == everything.sphinx_html_fingerprint("en")
    # available_languages is a runtime concern (the unified server's switcher);
    # it must NOT enter Sphinx config: no template reads it, and as an
    # html-scoped value it made every locale checkout rewrite every page.
    assert "html_context" not in subset.sphinx_values("en")


# ---------------------------------------------------------------------------
# for_language and per-language derived paths
# ---------------------------------------------------------------------------


def test_for_language_returns_the_language_build_config(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    vi = cfg.for_language("vi")
    assert isinstance(vi, LanguageBuildConfig)
    assert vi.language == "vi"
    assert vi in cfg.languages
    assert cfg.for_language("en").language == "en"


def test_for_language_unknown_or_unconfigured_raises_build_config_error(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=("en", "vi"))
    with pytest.raises(BuildConfigError):
        cfg.for_language("xx")
    with pytest.raises(BuildConfigError):
        cfg.for_language("ru")  # on disk but not part of this invocation


def test_translated_languages_have_distinct_derived_paths(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    build_root = cfg.build_root
    seen: dict[str, set[Path]] = {}
    for lang in _translated_codes(cfg):
        lc = cfg.for_language(lang)
        assert lc.is_translated is True
        assert lc.domain == DOMAIN
        expected = {
            "output_dir": build_root / lang,
            "doctree_dir": build_root / ".doctrees" / lang,
            "locale_dir": project / "locale" / lang,
            "po_path": _po_path(project, lang),
            "translation_cache_dir": build_root / ".translation_cache",
            "translation_shard_root": build_root / ".i18n_shards" / "locale",
            "cache_path": build_root / ".translation_cache" / f"{lang}.pkl",
            "lock_path": build_root / ".translation_cache" / f"{lang}.lock",
            "shard_lc_dir": build_root / ".i18n_shards" / "locale" / lang / "LC_MESSAGES",
            "legacy_mo_path": _po_path(project, lang).with_suffix(".mo"),
        }
        for attr, want in expected.items():
            got = getattr(lc, attr)
            assert got == want, f"{lang}.{attr}: {got} != {want}"
            assert Path(got).is_absolute(), f"{lang}.{attr} must be an absolute Path"
            seen.setdefault(attr, set()).add(got)
    per_language_attrs = ("output_dir", "doctree_dir", "locale_dir", "po_path", "cache_path",
                          "lock_path", "shard_lc_dir", "legacy_mo_path")
    for attr in per_language_attrs:
        assert len(seen[attr]) == len(_translated_codes(cfg)), f"{attr} is not distinct per language: {seen[attr]}"


def test_english_language_config_has_no_translation_paths(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    en = cfg.for_language("en")
    assert en.language == "en"
    assert en.locale_dir is None
    assert en.po_path is None
    assert en.is_translated is False
    assert en.output_dir == cfg.build_root / "en"
    assert en.doctree_dir == cfg.build_root / ".doctrees" / "en"
    for attr in ("cache_path", "lock_path", "shard_lc_dir", "legacy_mo_path"):
        with pytest.raises(BuildConfigError):
            getattr(en, attr)


def test_override_dirs_lists_only_existing_per_language_asset_overrides(project: Path) -> None:
    (project / "locale" / "vi" / "_images").mkdir()
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    vi_dirs = cfg.for_language("vi").override_dirs(("_images", "_static"))
    assert isinstance(vi_dirs, tuple)
    assert vi_dirs == (project / "locale" / "vi" / "_images",)
    assert cfg.for_language("ru").override_dirs(("_images", "_static")) == ()
    assert cfg.for_language("en").override_dirs(("_images", "_static")) == ()


# ---------------------------------------------------------------------------
# Frozen / immutable
# ---------------------------------------------------------------------------


def test_multi_language_build_config_is_frozen(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    for field in dataclasses.fields(cfg):
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(cfg, field.name, getattr(cfg, field.name))
    # slots=True: no __dict__, so an unknown name cannot be attached either.
    # (CPython's generated frozen+slots __setattr__ raises TypeError here.)
    with pytest.raises((dataclasses.FrozenInstanceError, AttributeError, TypeError)):
        cfg.not_a_field = 1  # type: ignore[attr-defined]


def test_language_build_config_is_frozen(project: Path) -> None:
    lc = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED).for_language("vi")
    for field in dataclasses.fields(lc):
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(lc, field.name, getattr(lc, field.name))


def test_option_groups_are_frozen() -> None:
    for instance in (SharedAssetsConfig(), TranslationOptions(), ServerConfig()):
        for field in dataclasses.fields(instance):
            with pytest.raises(dataclasses.FrozenInstanceError):
                setattr(instance, field.name, getattr(instance, field.name))


def test_all_collections_are_tuples(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    assert type(cfg.languages) is tuple
    assert all(isinstance(lc, LanguageBuildConfig) for lc in cfg.languages)
    assert type(cfg.available_languages) is tuple
    assert type(cfg.shared_assets.subdirs) is tuple
    assert type(cfg.server.extra_serve_opts) is tuple


# ---------------------------------------------------------------------------
# 4 / 5  BF_CHECK_REPEATABLE is post-build only
# ---------------------------------------------------------------------------


def test_check_repeatable_toggle_changes_only_the_post_build_projection(project: Path) -> None:
    on = _from_env(project, BF_CHECK_REPEATABLE="1")
    off = _from_env(project, BF_CHECK_REPEATABLE="0")
    assert on.check_repeatable is True and off.check_repeatable is False
    assert on.post_build_projection() != off.post_build_projection()
    _assert_only_these_changed(_all_fingerprints(on), _all_fingerprints(off), {"post_build"})
    for lang in _codes(on):
        assert on.sphinx_env_projection(lang) == off.sphinx_env_projection(lang), lang
        assert on.sphinx_html_projection(lang) == off.sphinx_html_projection(lang), lang
    assert on.sphinx_values("vi")["is_check_repeatable"] is True
    assert off.sphinx_values("vi")["is_check_repeatable"] is False


# ---------------------------------------------------------------------------
# IS_PILLING_REPEATABLE changes only the client projection (C4p)
# ---------------------------------------------------------------------------


def test_pilling_repeatable_toggle_changes_only_the_client_fingerprint(project: Path) -> None:
    """A toggle changes the client fingerprint and nothing Sphinx or the build sees."""
    off = _from_env(project, IS_PILLING_REPEATABLE="0")
    on = _from_env(project, IS_PILLING_REPEATABLE="1")
    assert off.pilling_repeatable is False and on.pilling_repeatable is True
    _assert_only_these_changed(_all_fingerprints(on), _all_fingerprints(off), {"client"})
    for lang in _codes(off):
        assert off.sphinx_values(lang) == on.sphinx_values(lang), lang
        assert "is_pilling_repeatable" not in on.sphinx_values(lang)


# ---------------------------------------------------------------------------
# NO_INTERSPHINX is a runtime policy (contract sections 5 and 6.3)
# ---------------------------------------------------------------------------


def test_no_intersphinx_toggle_changes_runtime_fingerprint_but_no_sphinx_identity(project: Path) -> None:
    online = _from_env(project, NO_INTERSPHINX="")
    local = _from_env(project, NO_INTERSPHINX="1")
    assert online.runtime_fingerprint() != local.runtime_fingerprint()
    for lang in _codes(online):
        assert online.sphinx_env_fingerprint(lang) == local.sphinx_env_fingerprint(lang), f"env must not change for {lang}"
        assert online.sphinx_html_fingerprint(lang) == local.sphinx_html_fingerprint(lang), f"html must not change for {lang}"


def test_sphinx_values_express_intersphinx_policy_as_cache_limit_never_as_extension_membership(project: Path) -> None:
    online = _from_env(project, NO_INTERSPHINX="")
    local = _from_env(project, NO_INTERSPHINX="1")
    for cfg in (online, local):
        for lang in _codes(cfg):
            values = cfg.sphinx_values(lang)
            assert "extensions" not in values, "extension membership must never depend on the config"
            limit = values["intersphinx_cache_limit"]
            assert isinstance(limit, int) and not isinstance(limit, bool)
            if cfg.no_intersphinx:
                assert limit == -1, f"{lang}: local builds never expire the inventory cache"
            else:
                assert limit >= 0, f"{lang}: online builds use a non-negative cache limit"


# ---------------------------------------------------------------------------
# 6  ServerConfig is runtime only
# ---------------------------------------------------------------------------


def test_server_config_changes_alter_only_the_runtime_fingerprint(project: Path) -> None:
    base = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    variants = (
        ServerConfig(port=9000),
        ServerConfig(host="0.0.0.0"),
        ServerConfig(delay=5),
        ServerConfig(autobuild_base_port=9081),
        ServerConfig(open_browser=False),
    )
    for server in variants:
        changed = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED, server=server)
        assert changed.server == server
        _assert_only_these_changed(_all_fingerprints(base), _all_fingerprints(changed), {"runtime"})


# ---------------------------------------------------------------------------
# 7  build_root and locale_dirs
# ---------------------------------------------------------------------------


def test_build_root_change_alters_invocation_and_every_language_path_projection(project: Path) -> None:
    default = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED, build_root="build")
    testing = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED, build_root="build_test")
    assert testing.build_root == project / "build_test"
    assert testing.for_language("vi").output_dir == project / "build_test" / "vi"
    assert default.invocation_fingerprint() != testing.invocation_fingerprint()
    for lang in _codes(default):
        assert default.sphinx_env_projection(lang) != testing.sphinx_env_projection(lang), f"env paths must change for {lang}"
        assert "build_test" in json.dumps(testing.sphinx_env_projection(lang)), lang
    for lang in _translated_codes(default):
        assert default.translation_projection(lang) != testing.translation_projection(lang), lang
        assert "build_test" in json.dumps(testing.translation_projection(lang)), lang


def test_locale_dirs_derive_from_build_root_and_are_byte_identical_to_today_for_build(project: Path) -> None:
    default = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED, build_root="build")
    testing = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED, build_root="build_test")
    # Today's manual/conf.py:171 value, which existing build/ caches were made with.
    assert default.sphinx_values("vi")["locale_dirs"] == ["../build/.i18n_shards/locale", "../locale/"]
    assert testing.sphinx_values("vi")["locale_dirs"] == ["../build_test/.i18n_shards/locale", "../locale/"]
    for cfg, name in ((default, "build"), (testing, "build_test")):
        for lang in _codes(cfg):
            locale_dirs = cfg.sphinx_values(lang)["locale_dirs"]
            assert isinstance(locale_dirs, list) and all(isinstance(d, str) for d in locale_dirs), lang
            assert any(f"{name}/" in d for d in locale_dirs), f"{lang}: build root name {name!r} missing in {locale_dirs}"
            assert not any(d.startswith("/") for d in locale_dirs), f"{lang}: absolute path in {locale_dirs}"
            assert not any(str(project) in d for d in locale_dirs), f"{lang}: project root leaked into {locale_dirs}"
        # conf.py sets one locale_dirs for every language; the resolver must be consistent too.
        assert cfg.sphinx_values("en")["locale_dirs"] == cfg.sphinx_values("vi")["locale_dirs"]


# ---------------------------------------------------------------------------
# PO state and language-list changes are local to the language they concern
# ---------------------------------------------------------------------------


def test_touching_vi_po_changes_only_the_vi_translation_fingerprint(project: Path) -> None:
    before = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    before_fps = _all_fingerprints(before)
    before_vi = before.translation_projection("vi")
    before_ru = before.translation_projection("ru")
    po = _po_path(project, "vi")
    stat = po.stat()
    po.write_text("# touched\n", encoding="utf-8")  # size changes
    bump = stat.st_mtime_ns + 2_000_000_000
    os.utime(po, ns=(bump, bump))  # mtime changes
    after = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    _assert_only_these_changed(before_fps, _all_fingerprints(after), {"translation:vi"})
    assert before_ru == after.translation_projection("ru")
    assert before_vi != after.translation_projection("vi")


def test_adding_a_language_leaves_existing_language_fingerprints_unchanged(project: Path) -> None:
    two = MultiLanguageBuildConfig.from_inputs(project, languages=("en", "vi"))
    three = MultiLanguageBuildConfig.from_inputs(project, languages=("en", "vi", "ru"))
    assert _codes(three) == ("en", "vi", "ru")
    before = _all_fingerprints(two)
    after = {key: value for key, value in _all_fingerprints(three).items() if not key.endswith(":ru")}
    # The client projection lists the built language codes (the language switcher).
    _assert_only_these_changed(before, after, {"invocation", "client"})


def test_removing_a_language_leaves_remaining_language_fingerprints_unchanged(project: Path) -> None:
    four = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    three = MultiLanguageBuildConfig.from_inputs(project, languages=("en", "vi", "zh-hans"))
    before = {key: value for key, value in _all_fingerprints(four).items() if not key.endswith(":ru")}
    _assert_only_these_changed(before, _all_fingerprints(three), {"invocation", "client"})


# ---------------------------------------------------------------------------
# Projection hygiene: JSON-able, sorted, relative, timestamp-free, immutable
# ---------------------------------------------------------------------------


def test_projections_are_json_serialisable_sorted_relative_and_free_of_mutable_containers(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    for name, projection in _all_projections(cfg).items():
        assert isinstance(projection, dict), f"{name}: projection must be a plain dict"
        text = json.dumps(projection)  # raises for sets, Paths, dataclasses...
        assert json.loads(text) == projection, f"{name}: JSON round trip differs (tuples or non-JSON values present)"
        _assert_keys_sorted(projection, name)
        _assert_no_absolute_paths(projection, project, name)


def test_only_translation_projection_carries_file_state(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    for name, projection in _all_projections(cfg).items():
        key_names = {
            key.lower()
            for path, node in _walk(projection)
            if isinstance(node, dict)
            for key in node.keys()
        }
        stat_like = {k for k in key_names if "mtime" in k or "timestamp" in k or k.endswith("_ns")}
        if name.startswith("translation:"):
            text = json.dumps(projection)
            assert "mtime_ns" in text and "size" in text, f"{name}: must carry the PO stat (mtime_ns, size): {text}"
        else:
            assert not stat_like, f"{name}: timestamps are not allowed in this projection: {sorted(stat_like)}"


def test_translation_projection_carries_the_po_path_and_options(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(
        project, languages=REQUESTED, translation=TranslationOptions(force_rebuild=True)
    )
    text = json.dumps(cfg.translation_projection("vi"))
    assert "locale/vi/LC_MESSAGES/blender_manual.po" in text
    assert ".i18n_shards/locale" in text and ".translation_cache" in text
    assert "force_rebuild" in text
    plain = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    assert plain.translation_fingerprint("vi") != cfg.translation_fingerprint("vi")
    assert plain.sphinx_env_fingerprint("vi") == cfg.sphinx_env_fingerprint("vi"), "TranslationOptions are not Sphinx identity"


# ---------------------------------------------------------------------------
# 8  Round trips
# ---------------------------------------------------------------------------


def test_pickle_round_trip_preserves_equality_and_fingerprints(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(
        project, languages=REQUESTED, build_root="build_test", no_intersphinx=True, server=ServerConfig(port=9000)
    )
    clone = pickle.loads(pickle.dumps(cfg))
    assert clone == cfg
    assert _all_fingerprints(clone) == _all_fingerprints(cfg)
    assert clone.for_language("vi") == cfg.for_language("vi")


def test_json_round_trip_preserves_equality_and_fingerprints(project: Path, tmp_path: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(
        project, languages=REQUESTED, build_root="build_test", check_repeatable=False, pilling_repeatable=True
    )
    path = tmp_path / CONTRACT_SNAPSHOT_FILENAME
    cfg.to_json(path)
    assert path.is_file()
    json.loads(path.read_text(encoding="utf-8"))  # the file is JSON
    clone = MultiLanguageBuildConfig.from_json(path)
    assert clone == cfg
    assert _all_fingerprints(clone) == _all_fingerprints(cfg)
    assert _all_projections(clone) == _all_projections(cfg)


def test_to_json_leaves_a_concurrent_writers_temporary_alone(project: Path, tmp_path: Path) -> None:
    """Review of C2c B2: invocations write the snapshot unlocked, so another writer's temporary must survive."""
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED, build_root="build_test")
    path = tmp_path / CONTRACT_SNAPSHOT_FILENAME
    in_flight = tmp_path / f"{path.name}.0123456789abcdef"    # another invocation, between create and rename
    in_flight.write_text("partial", encoding="utf-8")
    cfg.to_json(path)
    assert in_flight.read_text(encoding="utf-8") == "partial" and path.is_file()


def test_a_snapshot_written_before_the_catalogue_copy_was_retired_is_still_read(
        project: Path, tmp_path: Path) -> None:
    """CP8 C5 L4: snapshots from earlier builds carry ``translation.snapshot_path``; reading them needs no shim.

    ``from_json`` rebuilds from the stored inputs, and the launcher's diff reports the field once as removed.
    """
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED, build_root="build_test")
    old = cfg.snapshot()
    old_vi = old["projections"]["languages"]["vi"]["translation"]
    assert "snapshot_path" not in old_vi
    old_vi["snapshot_path"] = "build_test/.translation_cache/vi.po.snapshot"
    path = tmp_path / CONTRACT_SNAPSHOT_FILENAME
    path.write_text(json.dumps(old), encoding="utf-8")
    assert MultiLanguageBuildConfig.from_json(path) == cfg
    diff = diff_snapshots(json.loads(path.read_text(encoding="utf-8")), cfg.snapshot())
    assert set(diff.changed) == {"vi.translation"}, diff.changed
    assert set(diff.changed["vi.translation"]) == {"snapshot_path"}
    assert format_diff(diff)   # the launcher prints it without error


def test_from_json_rejects_a_bad_snapshot(tmp_path: Path) -> None:
    bad = tmp_path / CONTRACT_SNAPSHOT_FILENAME
    bad.write_text('{"not": "a snapshot"}', encoding="utf-8")
    with pytest.raises(BuildConfigError):
        MultiLanguageBuildConfig.from_json(bad)


# ---------------------------------------------------------------------------
# Snapshot, diff and human output (contract section 8)
# ---------------------------------------------------------------------------


def test_snapshot_contains_every_fingerprint(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    snapshot = cfg.snapshot()
    assert isinstance(snapshot, dict)
    text = json.dumps(snapshot)
    for name, digest in _all_fingerprints(cfg).items():
        assert digest in text, f"snapshot is missing the {name} fingerprint {digest}"
    # The snapshot is what to_json() writes and diff_snapshots() compares, so it
    # must be shape-stable through JSON (tuples/sets would diff against lists).
    tuple_paths = [path for path, node in _walk(snapshot) if isinstance(node, (tuple, set, frozenset))]
    assert json.loads(text) == snapshot, (
        f"snapshot() is not JSON-normalised; non-list containers at: {tuple_paths}"
    )


def test_diff_snapshots_reports_only_check_repeatable_under_post_build(project: Path) -> None:
    old = _from_env(project, BF_CHECK_REPEATABLE="1").snapshot()
    new = _from_env(project, BF_CHECK_REPEATABLE="0").snapshot()
    diff = diff_snapshots(old, new)
    text = format_diff(diff)
    change_lines = [line for line in text.splitlines() if " -> " in line]
    assert len(change_lines) == 1, f"exactly one changed field expected, got:\n{text}"
    assert "check_repeatable: True -> False" in change_lines[0], text
    # The change must be reported under the post-build projection header.
    lines = text.splitlines()
    index = next(i for i, line in enumerate(lines) if "check_repeatable: True -> False" in line)
    headers_before = [line for line in lines[:index] if line and not line[0].isspace()]
    assert headers_before, f"no projection header precedes the change:\n{text}"
    assert "post" in headers_before[-1].lower(), f"change is not under POST-BUILD:\n{text}"
    # Identical snapshots diff to nothing.
    same = format_diff(diff_snapshots(old, old))
    assert " -> " not in same and "CHANGED" not in same, same


def test_format_diff_marks_env_unchanged_and_names_the_post_build_change(project: Path) -> None:
    old = _from_env(project, BF_CHECK_REPEATABLE="1").snapshot()
    new = _from_env(project, BF_CHECK_REPEATABLE="0").snapshot()
    text = format_diff(diff_snapshots(old, new))
    assert "ENV" in text, text
    env_lines = [line for line in text.splitlines() if "ENV" in line or " env" in line.lower()]
    assert env_lines and all("unchanged" in line for line in env_lines), text
    assert "unchanged" in text, text
    assert "check_repeatable: True -> False" in text, text


def test_describe_lists_languages_and_per_language_paths(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    text = cfg.describe()
    assert "languages: en, vi, ru, zh-hans" in text, text
    for lang in REQUESTED:
        assert f"build/{lang}" in text, f"output dir for {lang} missing:\n{text}"
        assert f"build/.doctrees/{lang}" in text, f"doctree dir for {lang} missing:\n{text}"
    assert "translations: none" in text, text
    assert "locale/vi/LC_MESSAGES/blender_manual.po" in text, text
    assert str(project) not in text, "describe() prints paths relative to the project root"


# ---------------------------------------------------------------------------
# sphinx_values / sphinx_config_for_this_process (contract section 7)
# ---------------------------------------------------------------------------


def test_sphinx_values_expose_exact_conf_py_names_for_a_translated_language(project: Path) -> None:
    cfg = MultiLanguageBuildConfig.from_inputs(project, languages=REQUESTED)
    values = cfg.sphinx_values("vi")
    required = {
        "language", "locale_dirs", "gettext_compact", "html_use_opensearch",
        "is_check_repeatable", "intersphinx_cache_limit",
        "shared_assets_enabled", "shared_assets_subdirs", "shared_assets_link_mode",
        "shared_assets_copy_new", "shared_assets_root", "shared_assets_override_root",
    }
    missing = required - values.keys()
    assert not missing, f"sphinx_values('vi') lacks {sorted(missing)}"
    assert values["language"] == "vi"
    assert values["gettext_compact"] is False
    assert "html_context" not in values, "no html_context: see design section 5"
    assert values["html_use_opensearch"] == "https://docs.blender.org/manual/vi/latest"
    assert values["shared_assets_subdirs"] == ["_images", "_static"]
    assert values["shared_assets_enabled"] is True and values["shared_assets_copy_new"] is True
    assert values["shared_assets_link_mode"] == "auto"
    assert values["shared_assets_root"] == "" and values["shared_assets_override_root"] == ""
    english = cfg.sphinx_values("en")
    assert english["language"] == "en"
    assert "html_context" not in english
    assert english["html_use_opensearch"] == "https://docs.blender.org/manual/en/latest"


def test_sphinx_config_for_this_process_falls_back_to_the_environment(project: Path) -> None:
    environ = {"BF_LANGS": "en vi", "BF_LANG": "vi", "BF_CHECK_REPEATABLE": "0"}
    build_cfg, lang_cfg, values = sphinx_config_for_this_process(environ, project)
    assert build_cfg == MultiLanguageBuildConfig.from_environment(environ, project)
    assert lang_cfg == build_cfg.for_language("vi")
    assert values == build_cfg.sphinx_values("vi")
    assert values["is_check_repeatable"] is False
    _, default_lang, _ = sphinx_config_for_this_process({"BF_LANGS": "en vi"}, project)
    assert default_lang.language == "en", "no BF_LANG -> the source language"


def test_sphinx_config_for_this_process_prefers_the_snapshot(project: Path, tmp_path: Path) -> None:
    launcher_cfg = MultiLanguageBuildConfig.from_inputs(
        project, languages=("en", "ru"), build_root="build_test", no_intersphinx=True
    )
    snapshot = tmp_path / CONTRACT_SNAPSHOT_FILENAME
    launcher_cfg.to_json(snapshot)
    # A child process sees the snapshot + BF_LANG only; stray variables must not win.
    environ = {
        CONTRACT_ENV_BUILD_CONFIG: str(snapshot),
        CONTRACT_ENV_LANGUAGE: "ru",
        "BF_LANGS": "en vi",
        "BUILDDIR": "elsewhere",
    }
    build_cfg, lang_cfg, values = sphinx_config_for_this_process(environ, project)
    assert build_cfg == launcher_cfg
    assert lang_cfg.language == "ru"
    assert values == launcher_cfg.sphinx_values("ru")
    assert values["intersphinx_cache_limit"] == -1
    with pytest.raises(BuildConfigError):
        sphinx_config_for_this_process(
            {CONTRACT_ENV_BUILD_CONFIG: str(snapshot), CONTRACT_ENV_LANGUAGE: "vi"}, project
        )


# ---------------------------------------------------------------------------
# Guard: the resolver is the ONLY reader of the build environment variables
# ---------------------------------------------------------------------------

_DIRECT_BF_READ = re.compile(r"""os\.(?:environ\.get\(|environ\[|getenv\()\s*["']BF_""")
_BARE_ENV_NAMES = re.compile(r"""["'](?:NO_INTERSPHINX|IS_PILLING_REPEATABLE)["']""")
_CONF_PY_FORBIDDEN = re.compile(r"""["'](?:BF_SHARED[A-Z_]*|BF_CHECK_REPEATABLE|BF_LANGS)["']""")
#: Owns the *names* of the variables (design section 2: constants.py is the
#: single source of string constants the resolver imports).  It may spell
#: "NO_INTERSPHINX" as a constant; it may still not read os.environ.
_NAME_OWNER: Path = REPO_ROOT / "tools" / "common" / "constants.py"


def _guarded_files() -> list[Path]:
    files = [REPO_ROOT / "manual" / "conf.py"]
    files += sorted((REPO_ROOT / "build_files" / "extensions").glob("*.py"))
    files += sorted(
        path
        for path in (REPO_ROOT / "tools").rglob("*.py")
        if "__pycache__" not in path.parts and path.resolve() != RESOLVER_MODULE.resolve()
    )
    return files


def test_no_module_outside_the_resolver_reads_the_build_environment_variables() -> None:
    """Single-resolver rule (design sections 3, 4, 7).

    ``MultiLanguageBuildConfig.from_environment`` is the only place that may
    interpret ``BF_*``, ``NO_INTERSPHINX`` and ``IS_PILLING_REPEATABLE``.
    ``manual/conf.py`` may name only ``BF_BUILD_CONFIG`` and ``BF_LANG`` and
    reads them through ``sphinx_config_for_this_process`` rather than
    ``os.environ`` directly.  ``tools/common/constants.py`` may *name* the
    variables (it owns the string constants) but not read them.  Comment
    lines are ignored.
    """
    offenders: list[str] = []
    conf_py = REPO_ROOT / "manual" / "conf.py"
    for path in _guarded_files():
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            hit = _DIRECT_BF_READ.search(line)
            if not hit and path != _NAME_OWNER:
                hit = _BARE_ENV_NAMES.search(line)
            if not hit and path == conf_py:
                hit = _CONF_PY_FORBIDDEN.search(line)
            if hit:
                offenders.append(f"{path.relative_to(REPO_ROOT)}:{number}: {line.strip()}")
    assert not offenders, (
        "only tools/common/build_config.py may read the build environment variables; offenders:\n  "
        + "\n  ".join(offenders)
    )


# ---------------------------------------------------------------------------
# BF_VERBOSE: its two readings (CP8 C5 logging L2, verified before the log level reused the compiler one)
# ---------------------------------------------------------------------------

#: BF_VERBOSE value (None: unset) -> (compiler reading, Sphinx reading).
_BF_VERBOSE_READINGS = {None: (False, True), "": (False, True), "1": (True, True), "yes": (True, True),
                        "0": (False, False), "off": (False, False)}


@pytest.mark.parametrize("value", list(_BF_VERBOSE_READINGS))
def test_bf_verbose_has_a_compiler_reading_and_a_sphinx_reading(project: Path, value: "str | None") -> None:
    """Unset, the compiler is quiet and Sphinx is verbose; a false word turns both off; a true word, both on."""
    from common import build_commands

    cfg = _from_env(project) if value is None else _from_env(project, BF_VERBOSE=value)
    compiler, sphinx = _BF_VERBOSE_READINGS[value]
    assert (cfg.translation.verbose, cfg.verbose) == (compiler, sphinx)
    assert (build_commands.ToolOption.VERBOSE in build_commands.smart_mo_argv(cfg, "vi")) is compiler
    assert (build_commands.SphinxOption.VERBOSE in build_commands.sphinx_build_argv(cfg, "vi")) is sphinx
    assert build_commands.SphinxOption.VERBOSE not in build_commands.sphinx_build_argv(cfg, "vi", quiet=True)
