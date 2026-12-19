"""The single spelling of every child command the build launches.

Before this module the ``smart_mo_compile`` invocation existed in five
places (four in the Makefile, one in ``po_watcher``) and the ``sphinx-build``
invocation in three, each with slightly different flags. Every command line is
now derived here from the resolved :class:`MultiLanguageBuildConfig`, so the
launcher, the live server's PO watcher and anything else that spawns a build
step cannot disagree about a path or a flag.

Executables are located here too (project ``.venv`` first, then ``PATH``),
which is a launch-time concern and therefore never part of the configuration
record or its fingerprints.
"""

from __future__ import annotations

import shlex
import json
import shutil
import sys
from collections.abc import Mapping, Sequence
from enum import StrEnum
from pathlib import Path

from common.build_config import (  # type: ignore[import-not-found]
    MultiLanguageBuildConfig,
    RuntimeField,
    SphinxSetting,
)
from common.constants import (  # type: ignore[import-not-found]
    ENV_BUILD_CONFIG,
    ENV_LANGUAGE,
    SEARCH_INDEX_FILENAME,
)

SMART_MO_SCRIPT = Path("tools") / "translations" / "smart_mo_compile.py"
INDEX_BUILDER_SCRIPT = Path("tools") / "search" / "index_builder.py"
SERVE_DOCS_SCRIPT = Path("tools") / "serve_docs.py"

SPHINX_BUILD = "sphinx-build"
SPHINX_AUTOBUILD = "sphinx-autobuild"
ENV_SOURCE_EVENTS = "BF_SPHINX_SOURCE_EVENTS"
ENV_TRACKED_DOCUMENTS = "BF_SPHINX_TRACKED_DOCUMENTS"
ENV_RECONCILE_SHARD_SOURCES = "BF_RECONCILE_SHARD_SOURCES"

# A larger source-event list is not passed: a bulk switch falls back to Sphinx discovery.
SOURCE_EVENTS_PAYLOAD_LIMIT = 32_768
VENV_DIRNAME = ".venv"
_VENV_POSIX_BIN = "bin"
_VENV_WINDOWS_BIN = "Scripts"
_WINDOWS_EXECUTABLE_SUFFIX = ".exe"


class SphinxOption(StrEnum):
    """``sphinx-build`` / ``sphinx-autobuild`` command-line options used here."""

    BUILDER = "-b"
    JOBS = "-j"
    DEFINE = "-D"
    DOCTREES = "-d"
    QUIET = "-q"
    VERBOSE = "-v"
    TAG = "-t"


class AutobuildOption(StrEnum):
    """``sphinx-autobuild``'s own options."""

    PRE_BUILD = "--pre-build"
    WATCH = "--watch"
    IGNORE = "--ignore"
    HOST = "--host"
    PORT = "--port"
    DELAY = "--delay"
    OPEN_BROWSER = "--open-browser"


class ToolOption(StrEnum):
    """Options of this project's own scripts (smart_mo_compile, index_builder, serve_docs).

    ``serve_docs`` also writes BUILD_DIR, LANGS, PORT and HOST as the keys of its
    ``--resume`` state file, so their spellings are persisted.
    """

    BUILD_CONFIG = "--build-config"
    LANGUAGE = "--language"
    VERBOSE = "--verbose"
    QUIET = "--quiet"
    PO = "--po"
    RST = "--rst"
    BUILD = "--build"
    LANG = "--lang"
    INDEX_FILENAME = "--index-filename"
    COMPILED = "--compiled"
    RECONCILE_HEADINGS = "--reconcile-headings"
    PORT = "--port"
    OPEN = "--open"
    NO_SEARCH_HTML_REBUILD = "--no-search-html-rebuild"
    RELOAD = "--reload"
    BUILD_DIR = "--build-dir"
    LANGS = "--langs"
    HOST = "--host"


class ServeAction(StrEnum):
    """What ``serve_docs.py`` is asked to do (the option ``--<action>``; serving has none)."""

    SERVE = ""
    RESTART = "restart"
    KILL = "kill"


def option_value(option: str, value: object) -> str:
    """``<option>=<value>`` as one argument."""
    return f"{option}={value}"


def find_executable(name: str, project_root: Path) -> str:
    """``<project_root>/.venv/bin/<name>`` if present, else *name* on PATH."""
    venv = project_root / VENV_DIRNAME
    for candidate in (
        venv / _VENV_POSIX_BIN / name,
        venv / _VENV_WINDOWS_BIN / f"{name}{_WINDOWS_EXECUTABLE_SUFFIX}",
    ):
        if candidate.exists():
            return str(candidate)
    return shutil.which(name) or name


def child_environment(config: MultiLanguageBuildConfig, code: str,
                      base: Mapping[str, str] | None = None, *,
                      source_events: Sequence[str] = ()) -> dict[str, str]:
    """Carry exact watcher paths alongside the resolved build snapshot."""
    env = config.child_environment(code, base)
    env.pop(ENV_SOURCE_EVENTS, None)
    env.pop(ENV_TRACKED_DOCUMENTS, None)
    if source_events:
        payload = json.dumps(sorted(set(source_events)))
        if len(payload) < SOURCE_EVENTS_PAYLOAD_LIMIT:
            env[ENV_SOURCE_EVENTS] = payload
    return env


# ---------------------------------------------------------------------------
# Translation compilation
# ---------------------------------------------------------------------------

def smart_mo_argv(config: MultiLanguageBuildConfig, code: str) -> list[str]:
    """``smart_mo_compile`` for one language, driven by the snapshot."""
    argv = [
        sys.executable,
        str(config.project_root / SMART_MO_SCRIPT),
        option_value(ToolOption.BUILD_CONFIG, config.invocation_snapshot_path),
        option_value(ToolOption.LANGUAGE, code),
    ]
    if config.translation.verbose:
        argv.append(ToolOption.VERBOSE)
    if config.translation.quiet:
        argv.append(ToolOption.QUIET)
    return argv


# ---------------------------------------------------------------------------
# Sphinx
# ---------------------------------------------------------------------------

def _sphinx_common_tail(config: MultiLanguageBuildConfig, code: str, jobs: str | None = None) -> list[str]:
    """The options every Sphinx command of *code* ends with: jobs, ``language`` and the doctree folder."""
    record = config.for_language(code)
    return [
        SphinxOption.JOBS, config.jobs if jobs is None else jobs,
        SphinxOption.DEFINE, option_value(SphinxSetting.LANGUAGE, record.language),
        SphinxOption.DOCTREES, str(record.doctree_dir),
    ]


def sphinx_build_argv(
    config: MultiLanguageBuildConfig,
    code: str,
    *,
    quiet: bool = False,
    filenames: Sequence[str] = (),
    tags: Sequence[str] = (),
    jobs: str | None = None,
) -> list[str]:
    """One-shot ``sphinx-build`` for one language.

    Builds *code*'s output folder from the source folder with the configured
    builder, then the common tail (jobs, language, doctrees). *quiet* adds
    ``-q``; otherwise the configured verbosity adds ``-v``. Each of *tags*
    becomes ``-t <tag>``, and *filenames* (when given) restrict the build to
    those sources. *jobs* overrides the configured job count. The
    executable is the project's ``.venv`` one when present
    (:func:`find_executable`). Nothing is run.
    """
    record = config.for_language(code)
    argv = [
        find_executable(SPHINX_BUILD, config.project_root),
        SphinxOption.BUILDER, config.builder,
        str(config.source_dir),
        str(record.output_dir),
        *_sphinx_common_tail(config, code, jobs),
    ]
    if quiet:
        argv.append(SphinxOption.QUIET)
    elif config.verbose:
        argv.append(SphinxOption.VERBOSE)
    for tag in tags:
        argv += [SphinxOption.TAG, tag]
    argv.extend(filenames)
    return argv


def autobuild_argv(
    config: MultiLanguageBuildConfig,
    code: str,
    *,
    port: int,
    open_browser: bool,
) -> list[str]:
    """``sphinx-autobuild`` for one language (live rebuild + its own server).

    The pre-build step is this language's ``smart_mo_compile`` command
    (:func:`smart_mo_argv`), shell-quoted. Watched folders are the
    language's own plus the configured extra ones (relative to the project
    root); ignore patterns, host, *port* and delay come from the
    configuration. *open_browser* adds ``--open-browser``. The Sphinx
    arguments follow, with the common tail and ``-v`` when verbose. Nothing
    is run.
    """
    record = config.for_language(code)
    runtime = config.runtime_projection()
    argv = [
        find_executable(SPHINX_AUTOBUILD, config.project_root),
        AutobuildOption.PRE_BUILD, shlex.join(smart_mo_argv(config, code)),
    ]
    for watch in config.watch_dirs(code):
        argv += [AutobuildOption.WATCH, str(watch)]
    for extra in runtime[RuntimeField.EXTRA_WATCH_DIRS]:
        argv += [AutobuildOption.WATCH, str(config.project_root / extra)]
    for pattern in runtime[RuntimeField.IGNORE_PATTERNS]:
        argv += [AutobuildOption.IGNORE, pattern]
    argv += [
        AutobuildOption.HOST, config.server.host,
        AutobuildOption.PORT, str(port),
        AutobuildOption.DELAY, str(config.server.delay),
    ]
    if open_browser:
        argv.append(AutobuildOption.OPEN_BROWSER)
    argv += [
        str(config.source_dir),
        str(record.output_dir),
        *_sphinx_common_tail(config, code),
    ]
    if config.verbose:
        argv.append(SphinxOption.VERBOSE)
    return argv


def autobuild_port(config: MultiLanguageBuildConfig, code: str) -> int:
    """Port for one language's autobuild server: base port + position in the
    normalised language order (English first), so it is stable per invocation."""
    return config.server.autobuild_base_port + config.language_codes.index(code)


# ---------------------------------------------------------------------------
# Search index and unified server
# ---------------------------------------------------------------------------

def index_builder_argv(config: MultiLanguageBuildConfig, code: str) -> list[str]:
    """PO-driven search index for one translated language.

    Raises ``ValueError`` for a language without a PO catalogue (English,
    whose index Sphinx builds).
    """
    record = config.for_language(code)
    if not record.is_translated:
        raise ValueError(f"{code!r} has no PO catalogue; the English index is built by Sphinx")
    return [
        sys.executable,
        str(config.project_root / INDEX_BUILDER_SCRIPT),
        ToolOption.PO, str(record.po_path),
        ToolOption.RST, str(config.source_dir),
        ToolOption.BUILD, str(record.output_dir),
        ToolOption.LANG, record.language,
        option_value(ToolOption.INDEX_FILENAME, SEARCH_INDEX_FILENAME),
    ]


def serve_argv(
    config: MultiLanguageBuildConfig,
    *,
    action: str = ServeAction.SERVE,
    open_browser: bool | None = None,
    no_search_html_rebuild: bool = False,
    port: int | None = None,
    quiet: bool = False,
) -> list[str]:
    """``serve_docs.py`` driven by the snapshot. *action* is one of
    ``""`` (serve), ``"restart"``, ``"kill"``."""
    argv = [
        sys.executable,
        str(config.project_root / SERVE_DOCS_SCRIPT),
        option_value(ToolOption.BUILD_CONFIG, config.invocation_snapshot_path),
    ]
    if port is not None:
        argv += [ToolOption.PORT, str(port)]
    if action:
        argv.append(f"--{action}")
    wants_browser = open_browser if open_browser is not None else config.server.open_browser
    if wants_browser and action != ServeAction.KILL:
        argv.append(ToolOption.OPEN)
    if no_search_html_rebuild:
        argv.append(ToolOption.NO_SEARCH_HTML_REBUILD)
    if quiet:
        argv.append(ToolOption.QUIET)
    argv.extend(config.server.extra_serve_opts)
    return argv


def describe_argv(argv: Sequence[str]) -> str:
    """Shell-quoted one-liner for logs."""
    return shlex.join(str(a) for a in argv)


__all__ = [
    "ENV_BUILD_CONFIG",
    "ENV_LANGUAGE",
    "autobuild_argv",
    "autobuild_port",
    "child_environment",
    "describe_argv",
    "find_executable",
    "index_builder_argv",
    "serve_argv",
    "smart_mo_argv",
    "sphinx_build_argv",
]
