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
import dataclasses
import json
import os
import shlex
import signal
import subprocess
import sys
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
    ConfigInput,
    ManagedBuildOptions,
    MultiLanguageBuildConfig,
    ServerConfig,
    diff_snapshots,
    format_diff,
)
from common.constants import DEFAULT_BUILD_ROOT, ENV_BUILD_ROOT, FILE_ENCODING  # noqa: E402
from common.launcher_command import PREPARING_COMMANDS, LauncherCommand, LauncherExit  # noqa: E402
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
_REBUILDER_STOP_GRACE_SECONDS = 1   # between pkill TERM and KILL


class PkillSignal(StrEnum):
    """Signal names passed to ``pkill -<name>``."""

    TERM = "TERM"
    KILL = "KILL"


# ---------------------------------------------------------------------------
# Argument parsing and resolution (the only place Make inputs are interpreted)
# ---------------------------------------------------------------------------

def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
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
    """Environment first, explicit command-line options on top."""
    environ = dict(os.environ)
    overrides: dict[str, object] = {ConfigInput.LIVE: args.command in LIVE_COMMANDS}
    is_single_language_request = bool(args.lang) and args.command in SINGLE_LANGUAGE_COMMANDS
    if args.langs:
        overrides[ConfigInput.LANGUAGES] = args.langs.replace(",", " ").split()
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


def single_language(args: argparse.Namespace, config: MultiLanguageBuildConfig) -> str:
    code = (args.lang or "").strip() or config.language_codes[0]
    config.for_language(code)  # raises BuildConfigError if not configured
    return code


# ---------------------------------------------------------------------------
# Snapshot + diagnostics
# ---------------------------------------------------------------------------

def announce(config: MultiLanguageBuildConfig, *, write: bool, verbose: bool = True) -> None:
    """Write the snapshots and, when *verbose*, print the resolved
    configuration and what changed since the previous invocation."""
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
        config.write_snapshots()


# ---------------------------------------------------------------------------
# Process helpers
# ---------------------------------------------------------------------------

def _run_render_process(argv: Sequence[str], env: dict[str, str], *, pass_fds=()) -> int:
    # Parallel Sphinx workers share the parent's write-proof directory and
    # environment pickle. They must stop before the caller discards its proof.
    with subprocess.Popen(list(argv), cwd=PROJECT_ROOT, env=env, start_new_session=True,
                          pass_fds=pass_fds) as process:
        try:
            return process.wait()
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


def run(argv: Sequence[str], env: dict[str, str], *, check: bool = True, pass_fds=()) -> int:
    print("+", commands.describe_argv(argv), flush=True)
    if env.get(RENDER_PROOF_ENV):
        status = _run_render_process(argv, env, pass_fds=pass_fds)
    else:
        status = subprocess.run(list(argv), cwd=PROJECT_ROOT, env=env, pass_fds=pass_fds).returncode
    if check and status != 0:
        raise SystemExit(status)
    return status


def spawn(argv: Sequence[str], env: dict[str, str], *, pass_fds=()) -> subprocess.Popen:
    print("+", commands.describe_argv(argv), "&", flush=True)
    return subprocess.Popen(list(argv), cwd=PROJECT_ROOT, env=env, pass_fds=pass_fds)


def terminate_all(children: Sequence[subprocess.Popen]) -> None:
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
    subprocess.run(["pkill", f"-{signal_name}", "-f", pattern],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)


# ---------------------------------------------------------------------------
# Stages
# ---------------------------------------------------------------------------

def build_language(config: MultiLanguageBuildConfig, code: str, *, quiet: bool = False) -> None:
    record = config.for_language(code)
    env = commands.child_environment(config, code)
    print(f"=== Building: {code} ===", flush=True)
    if record.is_translated:
        run(commands.smart_mo_argv(config, code), env)
    status = run_sphinx(config, code, commands.sphinx_build_argv(config, code, quiet=quiet), env, run)
    if status:
        raise SystemExit(status)


def cmd_html(config: MultiLanguageBuildConfig, code: str, quiet: bool) -> None:
    build_language(config, code, quiet=quiet)
    print("To view, open:", config.for_language(code).output_dir / OUTPUT_INDEX_PAGE)


def cmd_search_index(config: MultiLanguageBuildConfig, *, compiled: bool = False) -> None:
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
        run(argv,
            commands.child_environment(config, record.language))


def cmd_build(config: MultiLanguageBuildConfig, quiet: bool) -> None:
    print("Building languages:", ", ".join(config.language_codes))
    for code in config.language_codes:
        build_language(config, code, quiet=quiet)
    cmd_search_index(config)
    print("\nDone. Serve with: make serve")
    for record in config.languages:
        print("  open", record.output_dir / OUTPUT_INDEX_PAGE)


def cmd_ensure(config: MultiLanguageBuildConfig, quiet: bool) -> None:
    for record in config.languages:
        if (record.output_dir / OUTPUT_INDEX_PAGE).is_file():
            continue
        print(f"\n=== Initial build for missing language: {record.language} ===")
        build_language(config, record.language, quiet=quiet)


def stop_listeners(config: MultiLanguageBuildConfig) -> None:
    env = dict(os.environ)
    run(commands.serve_argv(config, action=ServeAction.KILL, quiet=True), env, check=False)
    for code in config.language_codes:
        run(commands.serve_argv(config, action=ServeAction.KILL, quiet=True,
                                port=commands.autobuild_port(config, code)),
            env, check=False)


def cmd_stop(config: MultiLanguageBuildConfig) -> None:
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
    env = commands.child_environment(config, code)
    argv = commands.autobuild_argv(
        config, code, port=config.server.port, open_browser=config.server.open_browser
    )
    raise SystemExit(run(argv, env, check=False))


def cmd_liveall(config: MultiLanguageBuildConfig, quiet: bool) -> None:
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
    cmd_ensure(config, quiet)
    raise SystemExit(run(commands.serve_argv(config), dict(os.environ), check=False))


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def _overrides_managed_root(extra_serve_opts: Sequence[str]) -> bool:
    """True when an extra serve option names the build directory or snapshot itself."""
    protected = (ToolOption.BUILD_DIR, ToolOption.BUILD_CONFIG)
    option_names = [opt.split(_OPTION_VALUE_SEPARATOR, 1)[0]
                    for opt in extra_serve_opts if opt.startswith(_LONG_OPTION_PREFIX)]
    return any(option.startswith(name) for name in option_names for option in protected)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse(argv)
    from resources.managed_command import select, run_managed
    from livehtml.watcher import LIVE, select_live, run_live, session
    try:
        managed_options = ManagedBuildOptions.from_environment(os.environ)
        if managed_options.one_shot or args.command == LauncherCommand.RESOURCES:
            requested = args.build_root or os.environ.get(ENV_BUILD_ROOT)
            is_default_root = requested in (DEFAULT_BUILD_ROOT, str(PROJECT_ROOT / DEFAULT_BUILD_ROOT))
            if not managed_options.managed and is_default_root:
                requested = None
            args.build_root = requested
        managed_live = managed_options.live and args.command in LIVE
        managed_one_shot = not managed_live and select(args, PROJECT_ROOT, managed_options.one_shot)
        if managed_live:
            select_live(args, PROJECT_ROOT)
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
            if args.command in PREPARING_COMMANDS:
                with session(PROJECT_ROOT.resolve(), config.build_root):
                    return run_managed(args, config, sys.modules[__name__])
            return run_managed(args, config, sys.modules[__name__])
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"managed build: {exc}", file=sys.stderr)
            return LauncherExit.FAILED

    if args.command == LauncherCommand.RESOURCES_PREVIEW:
        from resources.legacy_command import run_preview
        try:
            print(json.dumps(run_preview(config, PROJECT_ROOT), indent=2))
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"resources-preview: {exc}", file=sys.stderr)
            return LauncherExit.FAILED
        return LauncherExit.OK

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
