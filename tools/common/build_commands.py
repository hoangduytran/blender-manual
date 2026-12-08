"""The single spelling of every child command the build launches.

Before this module the ``smart_mo_compile`` invocation existed in five
places (four in the Makefile, one in the PO watcher) and the ``sphinx-build``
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
import shutil
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from common.build_config import MultiLanguageBuildConfig  # type: ignore[import-not-found]
from common.constants import (  # type: ignore[import-not-found]
    ENV_BUILD_CONFIG,
    ENV_LANGUAGE,
    SEARCH_INDEX_FILENAME,
)

SMART_MO_SCRIPT = Path("tools") / "incremental" / "smart_mo_compile.py"
INDEX_BUILDER_SCRIPT = Path("tools") / "search" / "index_builder.py"
SERVE_DOCS_SCRIPT = Path("tools") / "serve_docs.py"

SPHINX_BUILD = "sphinx-build"
SPHINX_AUTOBUILD = "sphinx-autobuild"
PO_WRITE_TEMP_PATTERN = "*/LC_MESSAGES/.*.po.*.tmp"


def find_executable(name: str, project_root: Path) -> str:
    """``<project_root>/.venv/bin/<name>`` if present, else *name* on PATH."""
    for candidate in (
        project_root / ".venv" / "bin" / name,
        project_root / ".venv" / "Scripts" / f"{name}.exe",
    ):
        if candidate.exists():
            return str(candidate)
    return shutil.which(name) or name


def child_environment(config: MultiLanguageBuildConfig, code: str,
                      base: Mapping[str, str] | None = None) -> dict[str, str]:
    """Environment for a child that builds *code*: only the two boundary
    variables are added (snapshot path + language)."""
    return config.child_environment(code, base)


# ---------------------------------------------------------------------------
# Translation compilation (Incremental LiveHTML's shard compiler)
# ---------------------------------------------------------------------------

def incremental_available(config: MultiLanguageBuildConfig) -> bool:
    """Whether Incremental LiveHTML's shard compiler is installed in this checkout."""
    return (config.project_root / SMART_MO_SCRIPT).is_file()


def smart_mo_argv(config: MultiLanguageBuildConfig, code: str) -> list[str]:
    """``smart_mo_compile`` for one language, driven by the snapshot."""
    argv = [
        sys.executable,
        str(config.project_root / SMART_MO_SCRIPT),
        f"--build-config={config.invocation_snapshot_path}",
        f"--language={code}",
    ]
    if config.translation.verbose:
        argv.append("--verbose")
    if config.translation.quiet:
        argv.append("--quiet")
    return argv


# ---------------------------------------------------------------------------
# Sphinx
# ---------------------------------------------------------------------------

def _sphinx_common_tail(config: MultiLanguageBuildConfig, code: str) -> list[str]:
    record = config.for_language(code)
    return [
        "-j", config.jobs,
        "-D", f"language={record.language}",
        "-d", str(record.doctree_dir),
    ]


def sphinx_build_argv(
    config: MultiLanguageBuildConfig,
    code: str,
    *,
    quiet: bool = False,
    filenames: Sequence[str] = (),
    tags: Sequence[str] = (),
) -> list[str]:
    """One-shot ``sphinx-build`` for one language."""
    record = config.for_language(code)
    argv = [
        find_executable(SPHINX_BUILD, config.project_root),
        "-b", config.builder,
        str(config.source_dir),
        str(record.output_dir),
        *_sphinx_common_tail(config, code),
    ]
    if quiet:
        argv.append("-q")
    elif config.verbose:
        argv.append("-v")
    for tag in tags:
        argv += ["-t", tag]
    argv.extend(filenames)
    return argv


def autobuild_argv(
    config: MultiLanguageBuildConfig,
    code: str,
    *,
    port: int,
    open_browser: bool,
    incremental: bool = True,
) -> list[str]:
    """``sphinx-autobuild`` for one language (live rebuild + its own server).

    The shard compiler runs as ``--pre-build`` whenever Incremental LiveHTML is
    installed (the runtime catalogues are its shards). *incremental* False
    (``--no-incremental``) stops watching the language's PO, so a PO edit no
    longer rebuilds pages; an RST edit still does, and picks the PO up.
    """
    record = config.for_language(code)
    runtime = config.runtime_projection()
    argv = [find_executable(SPHINX_AUTOBUILD, config.project_root)]
    if incremental_available(config):
        argv += ["--pre-build", shlex.join(smart_mo_argv(config, code))]
    for watch in config.watch_dirs(code):
        if not incremental and record.is_translated and watch == record.po_dir:
            continue
        argv += ["--watch", str(watch)]
    for extra in runtime["extra_watch_dirs"]:
        argv += ["--watch", str(config.project_root / extra)]
    for pattern in runtime["ignore_patterns"]:
        argv += ["--ignore", pattern]
    # Only the final PO rename is input; keep this live-only rule out of snapshots.
    argv += ["--ignore", PO_WRITE_TEMP_PATTERN]
    argv += [
        "--host", config.server.host,
        "--port", str(port),
        "--delay", str(config.server.delay),
    ]
    if open_browser:
        argv.append("--open-browser")
    argv += [
        str(config.source_dir),
        str(record.output_dir),
        *_sphinx_common_tail(config, code),
    ]
    if config.verbose:
        argv.append("-v")
    return argv


def autobuild_port(config: MultiLanguageBuildConfig, code: str) -> int:
    """Port for one language's autobuild server: base port + position in the
    normalised language order (English first), so it is stable per invocation."""
    return config.server.autobuild_base_port + config.language_codes.index(code)


# ---------------------------------------------------------------------------
# Search index and unified server
# ---------------------------------------------------------------------------

def index_builder_available(config: MultiLanguageBuildConfig) -> bool:
    """Whether Find's PO index builder is installed in this checkout."""
    return (config.project_root / INDEX_BUILDER_SCRIPT).is_file()


def index_builder_argv(config: MultiLanguageBuildConfig, code: str) -> list[str]:
    """PO-driven search index for one translated language."""
    record = config.for_language(code)
    if not record.is_translated:
        raise ValueError(f"{code!r} has no PO catalogue; the English index is built by Sphinx")
    return [
        sys.executable,
        str(config.project_root / INDEX_BUILDER_SCRIPT),
        "--po", str(record.po_path),
        "--rst", str(config.source_dir),
        "--build", str(record.output_dir),
        "--lang", record.language,
        f"--index-filename={SEARCH_INDEX_FILENAME}",
    ]


def serve_argv(
    config: MultiLanguageBuildConfig,
    *,
    action: str = "",
    open_browser: bool | None = None,
    no_search_html_rebuild: bool = False,
    live: bool = False,
    find: bool = True,
    incremental: bool = True,
    port: int | None = None,
    quiet: bool = False,
) -> list[str]:
    """``serve_docs.py`` driven by the snapshot. *action* is one of
    ``""`` (serve), ``"restart"``, ``"kill"``. *live* enables in-place server
    reload (``--live``); *find* False serves without Find (``--no-find``);
    *incremental* False without Incremental LiveHTML (``--no-incremental``)."""
    argv = [
        sys.executable,
        str(config.project_root / SERVE_DOCS_SCRIPT),
        f"--build-config={config.invocation_snapshot_path}",
    ]
    if port is not None:
        argv += ["--port", str(port)]
    if action:
        argv.append(f"--{action}")
    if open_browser if open_browser is not None else config.server.open_browser:
        if action != "kill":
            argv.append("--open")
    if live:
        argv.append("--live")
    if no_search_html_rebuild:
        argv.append("--no-search-html-rebuild")
    if not find and action != "kill":
        argv.append("--no-find")
    if not incremental and action != "kill":
        argv.append("--no-incremental")
    if quiet:
        argv.append("--quiet")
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
    "incremental_available",
    "index_builder_available",
    "serve_argv",
    "smart_mo_argv",
    "sphinx_build_argv",
]
