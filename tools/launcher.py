#!/usr/bin/env python3
"""Launch the multi-language manual build from one resolved configuration.

This is what every `make` build target runs (tools/launcher.py). It turns the raw inputs Make
forwards (``--lang``, ``--langs``, ``--build-root`` and any ``BF_*`` switch on
the make command line, which make exports to the environment) into one
immutable :class:`MultiLanguageBuildConfig`, writes it to a snapshot, prints
what changed since the previous invocation, and then runs the requested
stages. Every child process -- translation compilation, ``sphinx-build``,
``sphinx-autobuild``, the search indexer, the unified server -- receives its
arguments from that record via :mod:`common.build_commands`, and its
environment carries only the snapshot path and the language it builds.

Commands (mirroring the Makefile targets):

    html          one-shot build of --lang                    (make html)
    build         one-shot build of every configured language (make build)
    livehtml      live rebuild of --lang with its own server   (make livehtml)
    liveall       live rebuild of every language + one server (make liveall)
    serve         unified server over existing output         (make serve)
    restart-server  reload only liveall's HTTP server          (make restart-server)
    stop          stop servers and live rebuilders            (make stop)
    search-index  PO-driven search indexes                    (make search-index)
    ensure        build any configured language with no output yet
    snapshot      print the resolved configuration and the diff, build nothing
"""

from __future__ import annotations

import argparse
import copy
import dataclasses
import json
import os
import shlex
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Sequence
from enum import StrEnum
from pathlib import Path

_TOOLS = Path(__file__).resolve().parent
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

from common import build_commands as commands  # noqa: E402
from common.build_commands import ServeAction, ToolOption  # noqa: E402
from common.build_config import (  # noqa: E402
    OUTPUT_INDEX_PAGE,
    BuildConfigError,
    BuildSwitchEnv,
    ConfigInput,
    ManagedBuildOptions,
    MultiLanguageBuildConfig,
    ServerConfig,
    diff_snapshots,
    format_diff,
    requested_languages,
    split_codes,
)
from common.constants import DEFAULT_BUILD_ROOT, DEFAULT_LANGUAGE, ENV_BUILD_ROOT, FILE_ENCODING  # noqa: E402
from common.launcher_command import PREPARING_COMMANDS, LauncherCommand, LauncherExit  # noqa: E402
from common.process_logging import configure_process_logging  # noqa: E402
from translations.render_acknowledgement import RENDER_PROOF_ENV, run_sphinx  # noqa: E402

PROJECT_ROOT = _TOOLS.parent

SINGLE_LANGUAGE_COMMANDS = frozenset({LauncherCommand.HTML, LauncherCommand.LIVEHTML, LauncherCommand.RESOURCES})
LIVE_COMMANDS = frozenset({LauncherCommand.LIVEHTML, LauncherCommand.LIVEALL})
NO_SNAPSHOT_COMMANDS = frozenset({LauncherCommand.STOP})

_DESCRIPTION_PARAGRAPH = 1          # the module docstring paragraph used as --help text
_LONG_OPTION_PREFIX = "--"
_OPTION_VALUE_SEPARATOR = "="
_SIGNAL_PROBE = 0                   # os.killpg signal 0: does the group still exist?
_GROUP_EXIT_WAIT_SECONDS = 0.5      # per signal, before escalating
_GROUP_EXIT_POLL_SECONDS = 0.02
_CHILD_TERMINATE_GRACE_SECONDS = 5
_MIN_CHILD_WAIT_SECONDS = 0.1
_CHILD_STOP_POLL_SECONDS = 0.1   # how often a child wait checks its caller's stop request
_REBUILDER_STOP_GRACE_SECONDS = 1   # between pkill TERM and KILL


class PkillSignal(StrEnum):
    """Signal names passed to ``pkill -<name>``."""

    TERM = "TERM"
    KILL = "KILL"


# ---------------------------------------------------------------------------
# Argument parsing and resolution (the only place Make inputs are interpreted)
# ---------------------------------------------------------------------------

def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    """Parse the launcher command line.

    The ``--help`` description is the second paragraph of the module docstring.
    Only syntax is checked here; :func:`resolve` interprets the values.

    :param argv: Arguments without the program name, or ``None`` for ``sys.argv[1:]``.
    :returns: The parsed namespace (``command`` is a :class:`LauncherCommand` value string).
    :raises SystemExit: From :mod:`argparse` on an unknown command or bad option.
    """
    ap = argparse.ArgumentParser(prog="launcher", description=__doc__.split("\n\n")[_DESCRIPTION_PARAGRAPH])
    ap.add_argument(
        "command",
        choices=[command.value for command in LauncherCommand],
    )
    ap.add_argument("--lang", help="single language for html/livehtml (default: en)")
    ap.add_argument("--langs", help="space/comma separated languages (default: all with a PO)")
    ap.add_argument("--build-root", help="build directory (default: build)")
    ap.add_argument("--local", action="store_true",
                    help="offline: never refresh intersphinx inventories over the network")
    ap.add_argument("--online", action="store_true", help="force intersphinx refresh policy")
    ap.add_argument("--jobs", help="sphinx -j value (default: auto)")
    ap.add_argument("--port", type=int, help="unified server / livehtml port")
    ap.add_argument("--no-open", action="store_true", help="do not open a browser")
    ap.add_argument("--serve-opts", default="", help="extra options for serve_docs.py")
    ap.add_argument("--quiet", action="store_true", help="less child output")
    return ap.parse_args(argv)


def resolve(args: argparse.Namespace) -> MultiLanguageBuildConfig:
    """Resolve the build configuration: environment first, explicit command-line options on top.

    ``--langs`` (comma or space separated) wins over ``--lang``; ``--lang`` only
    narrows the language list for the single-language commands (html, livehtml,
    resources). ``livehtml`` without ``--lang`` serves the one language of
    ``--langs`` or the environment (:func:`livehtml_language`), recorded on
    *args* as its ``--lang``; several are refused. ``--local``/``--online`` set
    the intersphinx policy, ``--online`` winning when both are given. The
    server record from the environment is
    overridden by ``--port``, ``--no-open`` and a non-blank ``--serve-opts``
    (split with :func:`shlex.split`). Nothing is written.

    :param args: The namespace from :func:`_parse`; ``args.command`` decides whether
        the configuration is live.
    :returns: The immutable configuration for :data:`PROJECT_ROOT`.
    :raises BuildConfigError: When the inputs do not form a valid configuration.
    """
    environ = dict(os.environ)
    overrides: dict[str, object] = {ConfigInput.LIVE: args.command in LIVE_COMMANDS}
    langs_option = list(split_codes(args.langs))
    is_unselected_livehtml = args.command == LauncherCommand.LIVEHTML and not (args.lang or "").strip()
    if is_unselected_livehtml:
        # The effective --lang of livehtml, fixed here once: single_language() reads it.
        args.lang = livehtml_language(langs_option or requested_languages(environ))
    is_single_language_request = bool(args.lang) and args.command in SINGLE_LANGUAGE_COMMANDS
    if langs_option:
        overrides[ConfigInput.LANGUAGES] = langs_option
    elif is_single_language_request:
        overrides[ConfigInput.LANGUAGES] = [args.lang]
    if args.build_root:
        overrides[ConfigInput.BUILD_ROOT] = args.build_root
    if args.local:
        overrides[ConfigInput.NO_INTERSPHINX] = True
    if args.online:
        overrides[ConfigInput.NO_INTERSPHINX] = False
    if args.jobs:
        overrides[ConfigInput.JOBS] = args.jobs

    server = ServerConfig.from_environment(environ)
    has_serve_opts = bool(args.serve_opts.strip())
    server = dataclasses.replace(
        server,
        port=server.port if args.port is None else args.port,
        open_browser=False if args.no_open else server.open_browser,
        extra_serve_opts=tuple(shlex.split(args.serve_opts)) if has_serve_opts else server.extra_serve_opts,
    )
    overrides[ConfigInput.SERVER] = server
    return MultiLanguageBuildConfig.from_environment(environ, PROJECT_ROOT, **overrides)


def livehtml_language(requested: Sequence[str]) -> str:
    """The one language ``livehtml`` serves when no ``--lang`` selects it.

    Command policy of ``livehtml``, so it lives with the commands; reading the
    request from the environment stays with :func:`common.build_config.requested_languages`.

    ``livehtml`` serves exactly one language; ``liveall`` serves every selected one
    (owner decision 2026-12-24 §1). A requested list naming one language selects
    it; naming none selects English; naming several is refused rather than
    silently serving only one of them.

    :param requested: The codes of ``--langs`` or the environment (``BF_LANGS``, else
        ``BF_LANG``), as given.
    :returns: The language code.
    :raises BuildConfigError: When *requested* names more than one language.
    """
    distinct = tuple(dict.fromkeys(requested))
    if len(distinct) > 1:
        raise BuildConfigError(
            f"livehtml serves one language, but {' '.join(distinct)} were selected. "
            f"Use `make liveall` to serve all of them, or choose one with "
            f"BF_LANG=<code> (launcher: --lang <code>)."
        )
    return distinct[0] if distinct else DEFAULT_LANGUAGE


def single_language(args: argparse.Namespace, config: MultiLanguageBuildConfig) -> str:
    """Return the language a single-language command builds.

    :param args: Parsed arguments; a blank or missing ``--lang`` selects the first
        configured language.
    :param config: The resolved configuration.
    :returns: The language code.
    :raises BuildConfigError: When the code is not one of the configured languages.
    """
    code = (args.lang or "").strip() or config.language_codes[0]
    config.for_language(code)  # raises BuildConfigError if not configured
    return code


# ---------------------------------------------------------------------------
# Snapshot + diagnostics
# ---------------------------------------------------------------------------

def announce(config: MultiLanguageBuildConfig, *, write: bool, verbose: bool = True,
             create_root: bool = True) -> None:
    """Write the snapshots and, when *verbose*, print the resolved
    configuration and what changed since the previous invocation.
    *create_root*: passed to :meth:`MultiLanguageBuildConfig.write_snapshots`."""
    previous: dict | None = None
    if config.snapshot_path.is_file():
        try:
            previous = json.loads(config.snapshot_path.read_text(encoding=FILE_ENCODING))
        except (OSError, ValueError):
            previous = None
    if verbose:
        print(config.describe())
        print()
        if previous is None:
            print("Configuration: no previous snapshot (first run in this build root).")
        else:
            diff = diff_snapshots(previous, config.snapshot())
            if diff.is_empty:
                print("Configuration: unchanged since the previous invocation "
                      "(all fingerprints identical).")
            else:
                print("Configuration changes since the previous invocation:")
                print("  " + format_diff(diff).replace("\n", "\n  "))
        print()
    if write:
        config.write_snapshots(create_root=create_root)


# ---------------------------------------------------------------------------
# Process helpers
# ---------------------------------------------------------------------------

def _wait_for_child(process: subprocess.Popen, stop: threading.Event | None) -> int | None:
    """Wait for *process* to exit; with *stop*, give up once it is set.

    *stop* is read with ``is_set()`` only, every :data:`_CHILD_STOP_POLL_SECONDS`
    (it may be set by a signal handler on the main thread, so no lock is taken).

    :returns: The exit status, or None when *stop* was set first (the child still runs).
    """
    if stop is None:
        return process.wait()
    while not stop.is_set():
        try:
            return process.wait(timeout=_CHILD_STOP_POLL_SECONDS)
        except subprocess.TimeoutExpired:
            continue
    return None


def _run_render_process(argv: Sequence[str], env: dict[str, str], *, pass_fds=(),
                        stop: threading.Event | None = None) -> int:
    """Run a rendering child in its own process group and clean the group up on failure.

    Used when the environment carries :data:`RENDER_PROOF_ENV`: parallel Sphinx
    workers share the parent's write-proof directory and environment pickle, so
    they must have exited before the caller discards its proof. When the child
    ends with a non-zero status, or the wait is interrupted or stopped by *stop*,
    the whole group is sent SIGTERM, then SIGKILL, waiting up to
    :data:`_GROUP_EXIT_WAIT_SECONDS` after each signal and stopping as soon as
    the group no longer exists.

    :param argv: Command to run, in :data:`PROJECT_ROOT`.
    :param env: Complete child environment.
    :param pass_fds: File descriptors the child inherits.
    :param stop: The caller's stop request (see :func:`run`).
    :returns: The child's exit status; negative (the signal) when *stop* stopped it.
    """
    # Parallel Sphinx workers share the parent's write-proof directory and
    # environment pickle. They must stop before the caller discards its proof.
    with subprocess.Popen(list(argv), cwd=PROJECT_ROOT, env=env, start_new_session=True,
                          pass_fds=pass_fds) as process:
        try:
            _wait_for_child(process, stop)
        finally:
            if process.returncode != 0:
                for sig in (signal.SIGTERM, signal.SIGKILL):
                    try:
                        os.killpg(process.pid, sig)
                    except (ProcessLookupError, PermissionError):
                        break
                    deadline = time.monotonic() + _GROUP_EXIT_WAIT_SECONDS
                    while time.monotonic() < deadline:
                        process.poll()
                        try:
                            os.killpg(process.pid, _SIGNAL_PROBE)
                        except (ProcessLookupError, PermissionError):
                            break
                        time.sleep(_GROUP_EXIT_POLL_SECONDS)
                    else:
                        continue
                    break
    return process.returncode


def run(argv: Sequence[str], env: dict[str, str], *, check: bool = True, pass_fds=(),
        stop: threading.Event | None = None) -> int:
    """Echo and run a child command in :data:`PROJECT_ROOT`, waiting for it.

    A rendering child (environment carries :data:`RENDER_PROOF_ENV`) runs through
    :func:`_run_render_process`, so its worker group is reaped on failure; any
    other command runs with :func:`subprocess.run`, or, with *stop*, is stopped
    by :func:`terminate_all` once *stop* is set.

    :param argv: Command to run; echoed first with a ``+`` prefix.
    :param env: Complete child environment.
    :param check: When true, a non-zero status raises.
    :param pass_fds: File descriptors the child inherits.
    :param stop: The caller's stop request (LiveHTML's shutdown signals, F1): once
        set, the child is stopped and its non-zero status returned, so the caller
        treats the step as failed and never acknowledges it. None waits for the child.
    :returns: The exit status.
    :raises SystemExit: With the child's status when *check* is true and it failed.
    """
    print("+", commands.describe_argv(argv), flush=True)
    if env.get(RENDER_PROOF_ENV):
        status = _run_render_process(argv, env, pass_fds=pass_fds, stop=stop)
    elif stop is None:
        status = subprocess.run(list(argv), cwd=PROJECT_ROOT, env=env, pass_fds=pass_fds).returncode
    else:
        with subprocess.Popen(list(argv), cwd=PROJECT_ROOT, env=env, pass_fds=pass_fds) as process:
            if _wait_for_child(process, stop) is None:
                terminate_all([process])
        status = process.returncode
    if check and status != 0:
        raise SystemExit(status)
    return status


def spawn(argv: Sequence[str], env: dict[str, str], *, pass_fds=()) -> subprocess.Popen:
    """Echo and start a child command in :data:`PROJECT_ROOT` without waiting.

    :returns: The running process; the caller stops it (see :func:`terminate_all`).
    """
    print("+", commands.describe_argv(argv), "&", flush=True)
    return subprocess.Popen(list(argv), cwd=PROJECT_ROOT, env=env, pass_fds=pass_fds)


def terminate_all(children: Sequence[subprocess.Popen]) -> None:
    """Stop the given children: SIGTERM to those still running, then SIGKILL after the grace period.

    All children share one deadline of :data:`_CHILD_TERMINATE_GRACE_SECONDS`;
    each wait is at least :data:`_MIN_CHILD_WAIT_SECONDS`.
    """
    for child in children:
        if child.poll() is None:
            child.terminate()
    deadline = time.time() + _CHILD_TERMINATE_GRACE_SECONDS
    for child in children:
        try:
            child.wait(timeout=max(_MIN_CHILD_WAIT_SECONDS, deadline - time.time()))
        except subprocess.TimeoutExpired:
            child.kill()


def pkill(pattern: str, signal_name: str) -> None:
    """Send *signal_name* to every process whose full command line matches *pattern*.

    Runs ``pkill -<signal_name> -f <pattern>`` with its output discarded; no match
    is not an error.
    """
    subprocess.run(["pkill", f"-{signal_name}", "-f", pattern],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


# ---------------------------------------------------------------------------
# Stages
# ---------------------------------------------------------------------------

def build_language(config: MultiLanguageBuildConfig, code: str, *, quiet: bool = False) -> None:
    """Build one language once: compile its catalogue if translated, then run sphinx-build.

    The Sphinx run goes through :func:`run_sphinx`, which handles the render
    proof and acknowledgement for translated HTML.

    :param config: The resolved configuration.
    :param code: A configured language code.
    :param quiet: Passed to the sphinx-build arguments.
    :raises SystemExit: When the catalogue compilation or the render fails.
    """
    record = config.for_language(code)
    env = commands.child_environment(config, code)
    print(f"=== Building: {code} ===", flush=True)
    if record.is_translated:
        run(commands.smart_mo_argv(config, code), env)
    status = run_sphinx(config, code, commands.sphinx_build_argv(config, code, quiet=quiet), env, run)
    if status:
        raise SystemExit(status)


def cmd_html(config: MultiLanguageBuildConfig, code: str, quiet: bool) -> None:
    """``html``: build one language and print the path of its index page."""
    build_language(config, code, quiet=quiet)
    print("To view, open:", config.for_language(code).output_dir / OUTPUT_INDEX_PAGE)


def cmd_search_index(config: MultiLanguageBuildConfig, *, compiled: bool = False, pass_fds=()) -> None:
    """``search-index``: build the PO-driven search index of every translated language.

    English is skipped (Sphinx's ``search_index_builder`` extension builds it), as is
    any language with no output directory yet.

    :param compiled: Add the ``--compiled`` and ``--reconcile-headings`` options of the index builder.
    :param pass_fds: File descriptors each index builder inherits (a managed session's lock).
    :raises SystemExit: When an index build fails.
    """
    for record in config.languages:
        if not record.is_translated:
            print(f"  [search-index] {record.language}: built by Sphinx (search_index_builder), skipping.")
            continue
        if not record.output_dir.is_dir():
            print(f"  [search-index] {record.language}: no {record.output_dir.name}/ yet, skipping.")
            continue
        print(f"  [search-index] Building search index: {record.language} …")
        argv = commands.index_builder_argv(config, record.language)
        if compiled:
            argv += [ToolOption.COMPILED, ToolOption.RECONCILE_HEADINGS]
        run(argv, commands.child_environment(config, record.language), pass_fds=pass_fds)


def cmd_build(config: MultiLanguageBuildConfig, quiet: bool) -> None:
    """``build``: build every configured language, then the search indexes, and print the index pages."""
    print("Building languages:", ", ".join(config.language_codes))
    for code in config.language_codes:
        build_language(config, code, quiet=quiet)
    cmd_search_index(config)
    print("\nDone. Serve with: make serve")
    for record in config.languages:
        print("  open", record.output_dir / OUTPUT_INDEX_PAGE)


def cmd_ensure(config: MultiLanguageBuildConfig, quiet: bool) -> None:
    """``ensure``: build every configured language whose output index page does not exist yet."""
    for record in config.languages:
        if (record.output_dir / OUTPUT_INDEX_PAGE).is_file():
            continue
        print(f"\n=== Initial build for missing language: {record.language} ===")
        build_language(config, record.language, quiet=quiet)


def stop_listeners(config: MultiLanguageBuildConfig) -> None:
    """Stop the unified server and every per-language autobuild listener.

    Runs ``serve_docs --kill`` on the server port and on each language's autobuild
    port; failures are ignored.
    """
    env = dict(os.environ)
    run(commands.serve_argv(config, action=ServeAction.KILL, quiet=True), env, check=False)
    for code in config.language_codes:
        run(commands.serve_argv(config, action=ServeAction.KILL, quiet=True,
                                port=commands.autobuild_port(config, code)),
            env, check=False)


def cmd_stop(config: MultiLanguageBuildConfig) -> None:
    """``stop``: stop the listeners, then the live rebuilders and their Sphinx workers.

    The rebuilders are matched by command line (``pkill -f``) against this build's
    source directory and build root, sent SIGTERM, then SIGKILL after
    :data:`_REBUILDER_STOP_GRACE_SECONDS`. Worker pools of ``-j auto`` reparent to
    PID 1 when sphinx-autobuild dies, so they are matched separately.
    """
    print("Stopping liveall/serve listeners...")
    stop_listeners(config)
    # Live rebuilders and their `-j auto` worker pools, which reparent to
    # PID 1 when sphinx-autobuild dies. The [s] keeps pkill from matching
    # its own command line.
    print("Stopping live rebuilders (sphinx-autobuild) and sphinx workers...")
    source = str(config.source_dir)
    patterns = (
        f"[s]phinx-autobuild.*{source}",
        f"[s]phinx build {source} {config.build_root}/",
        f"[s]phinx-build .*{config.build_root}/",
    )
    for pattern in patterns:
        pkill(pattern, PkillSignal.TERM)
    time.sleep(_REBUILDER_STOP_GRACE_SECONDS)
    for pattern in patterns:
        pkill(pattern, PkillSignal.KILL)
    print("Stopped.")


def cmd_livehtml(config: MultiLanguageBuildConfig, code: str) -> None:
    """``livehtml``: run sphinx-autobuild for one language with its own server.

    :raises SystemExit: Always, with the autobuild exit status.
    """
    env = commands.child_environment(config, code)
    argv = commands.autobuild_argv(
        config, code, port=config.server.port, open_browser=config.server.open_browser
    )
    raise SystemExit(run(argv, env, check=False))


def cmd_liveall(config: MultiLanguageBuildConfig, quiet: bool) -> None:
    """``liveall``: live rebuilders for every language behind one unified server.

    Builds missing languages, builds the search indexes, stops existing
    listeners, spawns one sphinx-autobuild per language on its own port, then
    runs the unified server in the foreground. When the server returns or on
    Ctrl-C the rebuilders are terminated (:func:`terminate_all`).
    """
    cmd_ensure(config, quiet)
    print("Building search indexes (so search is live from the start)...")
    cmd_search_index(config)
    print("Stopping existing liveall listeners...")
    stop_listeners(config)
    print("Starting live rebuilders for:", ", ".join(config.language_codes))
    children: list[subprocess.Popen] = []
    try:
        for code in config.language_codes:
            port = commands.autobuild_port(config, code)
            print(f"  [{code}] → {config.for_language(code).output_dir} (autobuild on port {port})")
            children.append(spawn(
                commands.autobuild_argv(config, code, port=port, open_browser=False),
                commands.child_environment(config, code),
            ))
        print()
        print(f"Rebuilders running. Starting unified server at "
              f"http://{config.server.host}:{config.server.port} ...")
        print("Live-reload is on: edited pages refresh automatically once a rebuild finishes.")
        print("Press Ctrl-C to stop.")
        run(commands.serve_argv(config, action=ServeAction.RESTART, no_search_html_rebuild=True),
            dict(os.environ), check=False)
    except KeyboardInterrupt:
        pass
    finally:
        terminate_all(children)
        print("Stopped.")


def cmd_serve(config: MultiLanguageBuildConfig, quiet: bool) -> None:
    """``serve``: build any missing language, then run the unified server over the existing output.

    :raises SystemExit: Always, with the server's exit status.
    """
    cmd_ensure(config, quiet)
    raise SystemExit(run(commands.serve_argv(config), dict(os.environ), check=False))


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def _overrides_managed_root(extra_serve_opts: Sequence[str]) -> bool:
    """True when an extra serve option names the build directory or snapshot itself.

    Each ``--name[=value]`` option is compared as a prefix of ``--build-dir`` and
    ``--build-config``, so the abbreviations :mod:`argparse` accepts are caught too.
    """
    protected = (ToolOption.BUILD_DIR, ToolOption.BUILD_CONFIG)
    option_names = [opt.split(_OPTION_VALUE_SEPARATOR, 1)[0]
                    for opt in extra_serve_opts if opt.startswith(_LONG_OPTION_PREFIX)]
    return any(option.startswith(name) for name in option_names for option in protected)


def main(argv: Sequence[str] | None = None) -> int:
    """Run one launcher command; return the process exit status.

    Order of decisions:

    1. Managed build selection (:class:`ManagedBuildOptions` from the environment).
       For managed one-shot or ``resources`` runs the build root comes from
       ``--build-root`` or ``BF_BUILD_ROOT``; the default root is ignored unless the
       build is managed. A managed live command selects its root as ``resources`` does.
    2. :func:`resolve` builds the configuration.
    3. An unmanaged run refuses a build root that carries the managed marker.
    4. Managed live commands run in :func:`livehtml.watcher.run_live`;
       ``restart-server`` reloads the server; managed one-shot commands run in
       :func:`resources.managed_command.run_managed`, inside the prepared-tree
       session for the preparing commands.
    5. Otherwise the snapshot is written (announced except for ``stop``) and the
       plain command runs.

    :param argv: Arguments without the program name, or ``None`` for ``sys.argv[1:]``.
    :returns: A :class:`LauncherExit` value or a child's exit status.
    :raises SystemExit: From a stage whose child failed.
    """
    configure_process_logging()
    args = _parse(argv)
    from resources.managed_command import select, run_managed
    from livehtml.watcher import LIVE, run_live, unapplied_switches
    from resources.prepared_tree import session
    try:
        managed_options = ManagedBuildOptions.from_environment(os.environ)
        if managed_options.managed or args.command == LauncherCommand.RESOURCES:
            requested = args.build_root or os.environ.get(ENV_BUILD_ROOT)
            is_default_root = requested in (DEFAULT_BUILD_ROOT, str(PROJECT_ROOT / DEFAULT_BUILD_ROOT))
            if not managed_options.managed and is_default_root:
                requested = None
            args.build_root = requested
        managed_live = managed_options.managed and args.command in LIVE
        managed_one_shot = not managed_live and select(args, PROJECT_ROOT, managed_options.managed)
        if managed_live:
            # A live session prepares its own resources: its build root is selected as for
            # ``resources`` (always managed), and only the resolved root is kept.
            probe = copy.copy(args)
            probe.command = LauncherCommand.RESOURCES
            select(probe, PROJECT_ROOT, True)
            args.build_root = probe.build_root
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"managed build: {exc}", file=sys.stderr)
        return LauncherExit.USAGE
    try:
        config = resolve(args)
    except BuildConfigError as exc:
        print(f"launcher: {exc}", file=sys.stderr)
        return LauncherExit.USAGE

    if not (managed_one_shot or managed_live):
        from resources.prepared_tree import MARKER
        marker = config.build_root / MARKER
        if marker.exists() or marker.is_symlink():
            print("launcher: managed build root requires BF_MANAGED_BUILD=1", file=sys.stderr)
            return LauncherExit.USAGE

    starts_unmanaged_session = not managed_live and args.command in LIVE and args.command != LauncherCommand.STOP
    if starts_unmanaged_session:
        # The legacy live path would ignore these switches; refuse them, as a managed session does (M11-F1).
        try:
            managed_options.validate_environment_git(config)
        except ValueError as exc:
            print(f"launcher: {exc}", file=sys.stderr)
            return LauncherExit.USAGE
        unapplied = unapplied_switches(args.command, os.environ)
        if unapplied:
            print(f"launcher: WARNING: without {BuildSwitchEnv.MANAGED_BUILD}=1, {'; '.join(unapplied)}",
                  file=sys.stderr)

    if managed_live:
        try:
            return run_live(args, config, sys.modules[__name__])
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"managed live: {exc}", file=sys.stderr)
            return LauncherExit.FAILED

    if args.command == LauncherCommand.RESTART_SERVER:
        if managed_one_shot and _overrides_managed_root(config.server.extra_serve_opts):
            print("launcher: select the managed restart root with --build-root", file=sys.stderr)
            return LauncherExit.USAGE
        return run([
            sys.executable, str(PROJECT_ROOT / commands.SERVE_DOCS_SCRIPT),
            ToolOption.RELOAD, ToolOption.BUILD_DIR, str(config.build_root),
            ToolOption.PORT, str(config.server.port),
            *config.server.extra_serve_opts,
        ], dict(os.environ), check=False)

    if managed_one_shot:
        try:
            # The root a one-shot writes holds its session lock (M11-F2), as in run_live: every child that
            # writes it inherits the lock, so a child that outlives a killed launcher keeps the next session out
            # until it exits. A preparing command creates and marks the root; search-index writes the indexes of
            # an existing root only and creates none (C5k).
            writes_root = args.command in PREPARING_COMMANDS or args.command == LauncherCommand.SEARCH_INDEX
            if writes_root:
                with session(PROJECT_ROOT.resolve(), config.build_root,
                             create=args.command in PREPARING_COMMANDS) as (_, descriptor):
                    held = () if descriptor is None else (descriptor,)
                    return run_managed(args, config, sys.modules[__name__], pass_fds=held)
            return run_managed(args, config, sys.modules[__name__])
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"managed build: {exc}", file=sys.stderr)
            return LauncherExit.FAILED

    # `stop` needs the snapshot too (serve_docs --kill is driven by it) but has
    # nothing to announce.
    announce(config, write=True, verbose=args.command not in NO_SNAPSHOT_COMMANDS)

    if args.command == LauncherCommand.SNAPSHOT:
        return LauncherExit.OK
    if args.command == LauncherCommand.HTML:
        cmd_html(config, single_language(args, config), args.quiet)
    elif args.command == LauncherCommand.BUILD:
        cmd_build(config, args.quiet)
    elif args.command == LauncherCommand.ENSURE:
        cmd_ensure(config, args.quiet)
    elif args.command == LauncherCommand.SEARCH_INDEX:
        cmd_search_index(config)
    elif args.command == LauncherCommand.LIVEHTML:
        cmd_livehtml(config, single_language(args, config))
    elif args.command == LauncherCommand.LIVEALL:
        cmd_liveall(config, args.quiet)
    elif args.command == LauncherCommand.SERVE:
        cmd_serve(config, args.quiet)
    elif args.command == LauncherCommand.STOP:
        cmd_stop(config)
    return LauncherExit.OK


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BuildConfigError as exc:
        print(f"launcher: {exc}", file=sys.stderr)
        sys.exit(LauncherExit.USAGE)
