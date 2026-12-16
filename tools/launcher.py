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
from pathlib import Path

_TOOLS = Path(__file__).resolve().parent
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

from common import build_commands as commands  # noqa: E402
from common.build_config import (  # noqa: E402
    BuildConfigError,
    MultiLanguageBuildConfig,
    ServerConfig,
    diff_snapshots,
    format_diff,
)
from common.constants import FILE_ENCODING  # noqa: E402
from translations.render_acknowledgement import RENDER_PROOF_ENV, run_sphinx  # noqa: E402

PROJECT_ROOT = _TOOLS.parent

SINGLE_LANGUAGE_COMMANDS = frozenset({"html", "livehtml", "resources"})
LIVE_COMMANDS = frozenset({"livehtml", "liveall"})
NO_SNAPSHOT_COMMANDS = frozenset({"stop"})


# ---------------------------------------------------------------------------
# Argument parsing and resolution (the only place Make inputs are interpreted)
# ---------------------------------------------------------------------------

def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    ap = argparse.ArgumentParser(prog="launcher", description=__doc__.split("\n\n")[1])
    ap.add_argument(
        "command",
        choices=["html", "build", "livehtml", "liveall", "serve", "restart-server", "stop",
                 "search-index", "ensure", "snapshot", "resources-preview", "resources"],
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
    overrides: dict[str, object] = {"live": args.command in LIVE_COMMANDS}
    if args.langs:
        overrides["languages"] = args.langs.replace(",", " ").split()
    elif args.lang and args.command in SINGLE_LANGUAGE_COMMANDS:
        overrides["languages"] = [args.lang]
    if args.build_root:
        overrides["build_root"] = args.build_root
    if args.local:
        overrides["no_intersphinx"] = True
    if args.online:
        overrides["no_intersphinx"] = False
    if args.jobs:
        overrides["jobs"] = args.jobs

    server = ServerConfig.from_environment(environ)
    changes: dict[str, object] = {}
    if args.port is not None:
        changes["port"] = args.port
    if args.no_open:
        changes["open_browser"] = False
    if args.serve_opts.strip():
        changes["extra_serve_opts"] = tuple(shlex.split(args.serve_opts))
    if changes:
        server = dataclasses.replace(server, **changes)
    overrides["server"] = server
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
                    deadline = time.monotonic() + 0.5
                    while time.monotonic() < deadline:
                        process.poll()
                        try:
                            os.killpg(process.pid, 0)
                        except (ProcessLookupError, PermissionError):
                            break
                        time.sleep(0.02)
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
    deadline = time.time() + 5
    for child in children:
        try:
            child.wait(timeout=max(0.1, deadline - time.time()))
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
    print("To view, open:", config.for_language(code).output_dir / "index.html")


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
            argv += ["--compiled", "--reconcile-headings"]
        run(argv,
            commands.child_environment(config, record.language))


def cmd_build(config: MultiLanguageBuildConfig, quiet: bool) -> None:
    print("Building languages:", ", ".join(config.language_codes))
    for code in config.language_codes:
        build_language(config, code, quiet=quiet)
    cmd_search_index(config)
    print("\nDone. Serve with: make serve")
    for record in config.languages:
        print("  open", record.output_dir / "index.html")


def cmd_ensure(config: MultiLanguageBuildConfig, quiet: bool) -> None:
    for record in config.languages:
        if (record.output_dir / "index.html").is_file():
            continue
        print(f"\n=== Initial build for missing language: {record.language} ===")
        build_language(config, record.language, quiet=quiet)


def stop_listeners(config: MultiLanguageBuildConfig) -> None:
    env = dict(os.environ)
    run(commands.serve_argv(config, action="kill", quiet=True), env, check=False)
    for code in config.language_codes:
        run(commands.serve_argv(config, action="kill", quiet=True,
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
        pkill(pattern, "TERM")
    time.sleep(1)
    for pattern in patterns:
        pkill(pattern, "KILL")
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
        run(commands.serve_argv(config, action="restart", no_search_html_rebuild=True),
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

def main(argv: Sequence[str] | None = None) -> int:
    args = _parse(argv)
    from launcher_stage5d_preview import select, run_stage
    from shared_stage6_watch_preview import LIVE, select_live, run_live, session
    try:
        managed = os.environ.get("BF_MANAGED_BUILD") == "1"
        stage6_enabled = managed or os.environ.get("BF_SHARED_STAGE6") == "1"
        if (stage6_enabled or args.command == "resources" or os.environ.get("BF_SHARED_STAGE5D") == "1"):
            requested = args.build_root or os.environ.get("BUILDDIR")
            if not managed and requested in ("build", str(PROJECT_ROOT / "build")):
                requested = None
            args.build_root = requested
        stage6 = stage6_enabled and args.command in LIVE
        stage5d = False if stage6 else select(args, PROJECT_ROOT, stage6_enabled or os.environ.get("BF_SHARED_STAGE5D") == "1")
        if stage6:
            select_live(args, PROJECT_ROOT)
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"stage5d: {exc}", file=sys.stderr)
        return 2
    try:
        config = resolve(args)
    except BuildConfigError as exc:
        print(f"launcher: {exc}", file=sys.stderr)
        return 2

    if not (stage5d or stage6):
        from shared_resource_only_preview import MARKER
        marker = config.build_root / MARKER
        if marker.exists() or marker.is_symlink():
            print("launcher: managed build root requires BF_MANAGED_BUILD=1", file=sys.stderr)
            return 2

    if stage6:
        try:
            return run_live(args, config, sys.modules[__name__])
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"stage6: {exc}", file=sys.stderr)
            return 1

    if args.command == "restart-server":
        if stage5d and any(protected.startswith(opt.split("=", 1)[0])
                           for opt in config.server.extra_serve_opts if opt.startswith("--")
                           for protected in ("--build-dir", "--build-config")):
            print("launcher: select the managed restart root with --build-root", file=sys.stderr)
            return 2
        return run([
            sys.executable, str(PROJECT_ROOT / "tools/serve_docs.py"),
            "--reload", "--build-dir", str(config.build_root),
            "--port", str(config.server.port),
            *config.server.extra_serve_opts,
        ], dict(os.environ), check=False)

    if stage5d:
        try:
            if args.command in {"resources", "html", "build", "ensure", "serve"}:
                with session(PROJECT_ROOT.resolve(), config.build_root):
                    return run_stage(args, config, sys.modules[__name__])
            return run_stage(args, config, sys.modules[__name__])
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"stage5d: {exc}", file=sys.stderr)
            return 1

    if args.command == "resources-preview":
        from launcher_resources_preview import run_preview
        try:
            print(json.dumps(run_preview(config, PROJECT_ROOT), indent=2))
        except (OSError, ValueError, RuntimeError) as exc:
            print(f"resources-preview: {exc}", file=sys.stderr)
            return 1
        return 0

    # `stop` needs the snapshot too (serve_docs --kill is driven by it) but has
    # nothing to announce.
    announce(config, write=True, verbose=args.command not in NO_SNAPSHOT_COMMANDS)

    if args.command == "snapshot":
        return 0
    if args.command == "html":
        cmd_html(config, single_language(args, config), args.quiet)
    elif args.command == "build":
        cmd_build(config, args.quiet)
    elif args.command == "ensure":
        cmd_ensure(config, args.quiet)
    elif args.command == "search-index":
        cmd_search_index(config)
    elif args.command == "livehtml":
        cmd_livehtml(config, single_language(args, config))
    elif args.command == "liveall":
        cmd_liveall(config, args.quiet)
    elif args.command == "serve":
        cmd_serve(config, args.quiet)
    elif args.command == "stop":
        cmd_stop(config)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BuildConfigError as exc:
        print(f"launcher: {exc}", file=sys.stderr)
        sys.exit(2)
