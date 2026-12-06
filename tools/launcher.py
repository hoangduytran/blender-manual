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

Find (PO search) is optional. Its search-index stage runs after ``build`` and
before ``liveall`` starts, and the server shows its overlay, only when Find is
installed (``tools/search``) and not switched off with ``--no-find``
(``make <target> NO_FIND=1``). Every other stage runs the same either way.

Incremental LiveHTML is optional too. When installed (``tools/incremental``) its
shard compiler runs before every translated Sphinx build (the runtime
catalogues are its per-document shards). ``--no-incremental``
(``make <target> NO_INCREMENTAL=1``) switches off its live part: the server
rebuilds no pages after a PO change and the live rebuilders stop watching the
PO; builds are unchanged. Without ``tools/incremental`` no shard stage runs
and manual/conf.py lets Sphinx compile the monolithic catalogue itself.
    ensure        build any configured language with no output yet
    snapshot      print the resolved configuration and the diff, build nothing
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import os
import shlex
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path

_TOOLS = Path(__file__).resolve().parent
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))

from common import build_commands as commands  # noqa: E402
from common import shared_resources  # noqa: E402
from common.build_config import (  # noqa: E402
    BuildConfigError,
    MultiLanguageBuildConfig,
    ServerConfig,
    diff_snapshots,
    format_diff,
)
from common.constants import (  # noqa: E402
    FILE_ENCODING,
    SHARED_ASSETS_OWNER_LANGUAGE,
    SHARED_ASSETS_READY_TIMEOUT_S,
)

PROJECT_ROOT = _TOOLS.parent

SINGLE_LANGUAGE_COMMANDS = frozenset({"html", "livehtml"})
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
                 "search-index", "ensure", "snapshot"],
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
    ap.add_argument("--no-find", action="store_true",
                    help="without Find: no search-index stage, server without the search overlay")
    ap.add_argument("--no-incremental", action="store_true",
                    help="without Incremental LiveHTML's live part: no page rebuild on PO changes")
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


def find_enabled(args: argparse.Namespace, config: MultiLanguageBuildConfig) -> bool:
    """Whether the optional Find stages run: installed and not switched off."""
    if args.no_find:
        return False
    if not commands.index_builder_available(config):
        print("Find is not installed (tools/search); search-index stage skipped.")
        return False
    return True


def incremental_enabled(args: argparse.Namespace, config: MultiLanguageBuildConfig) -> bool:
    """Whether Incremental LiveHTML's live part runs: installed and not switched off."""
    if args.no_incremental:
        return False
    if not commands.incremental_available(config):
        print("Incremental LiveHTML is not installed (tools/incremental); "
              "no live page rebuild on PO changes.")
        return False
    return True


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

def run(argv: Sequence[str], env: dict[str, str], *, check: bool = True) -> int:
    print("+", commands.describe_argv(argv), flush=True)
    result = subprocess.run(list(argv), cwd=PROJECT_ROOT, env=env)
    if check and result.returncode != 0:
        raise SystemExit(result.returncode)
    return result.returncode


def spawn(argv: Sequence[str], env: dict[str, str]) -> subprocess.Popen:
    print("+", commands.describe_argv(argv), "&", flush=True)
    return subprocess.Popen(list(argv), cwd=PROJECT_ROOT, env=env)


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
    if record.is_translated and commands.incremental_available(config):
        run(commands.smart_mo_argv(config, code), env)
    run(commands.sphinx_build_argv(config, code, quiet=quiet), env)


def ensure_shared_ready(config: MultiLanguageBuildConfig, quiet: bool, *, owner_built: bool = False) -> None:
    """Gate before a non-English build: English must have published build/shared.

    English is the only producer of build/shared (common/shared_resources.py). When it has not
    published, or a published file is missing, the dependency is reported and English is built
    first, unless it was already built in this run. Nothing is started if English then still has
    not published.
    """
    if not shared_resources.shared_settings(config).enabled:
        return

    def build_owner(problems: list[str]) -> bool:
        if owner_built:
            return False                     # built in this run and still not published
        print(f"  [shared] {'; '.join(problems)}: building {SHARED_ASSETS_OWNER_LANGUAGE} first "
              "(the only writer of build/shared).", flush=True)
        build_language(config, SHARED_ASSETS_OWNER_LANGUAGE, quiet=quiet)   # SystemExit on failure
        return True

    problems = shared_resources.ensure_published(shared_resources.shared_dir_for(config), build_owner)
    if problems:
        print(f"launcher: shared resources not ready after the {SHARED_ASSETS_OWNER_LANGUAGE} build: "
              f"{'; '.join(problems)}; no other language started.", file=sys.stderr)
        raise SystemExit(1)


def build_languages(config: MultiLanguageBuildConfig, codes: Sequence[str], quiet: bool) -> None:
    """Build *codes* English first, whatever order they were requested in; each other language
    starts only once English has published build/shared. A failed English build raises
    SystemExit from :func:`run`, so no dependent language starts."""
    owner_built = False
    for code in shared_resources.owner_first(codes):
        if code == SHARED_ASSETS_OWNER_LANGUAGE:
            build_language(config, code, quiet=quiet)
            owner_built = True
            continue
        ensure_shared_ready(config, quiet, owner_built=owner_built)
        build_language(config, code, quiet=quiet)


def cmd_html(config: MultiLanguageBuildConfig, code: str, quiet: bool) -> None:
    if code != SHARED_ASSETS_OWNER_LANGUAGE:
        ensure_shared_ready(config, quiet)
    build_language(config, code, quiet=quiet)
    print("To view, open:", config.for_language(code).output_dir / "index.html")


def cmd_search_index(config: MultiLanguageBuildConfig) -> None:
    for record in config.languages:
        if not record.is_translated:
            print(f"  [search-index] {record.language}: built by Sphinx (search_index_builder), skipping.")
            continue
        if not record.output_dir.is_dir():
            print(f"  [search-index] {record.language}: no {record.output_dir.name}/ yet, skipping.")
            continue
        print(f"  [search-index] Building search index: {record.language} …")
        run(commands.index_builder_argv(config, record.language),
            commands.child_environment(config, record.language))


def cmd_build(config: MultiLanguageBuildConfig, quiet: bool, find: bool) -> None:
    print("Building languages:", ", ".join(shared_resources.owner_first(config.language_codes)))
    build_languages(config, config.language_codes, quiet)
    if find:
        cmd_search_index(config)
    print("\nDone. Serve with: make serve")
    for record in config.languages:
        print("  open", record.output_dir / "index.html")


def cmd_ensure(config: MultiLanguageBuildConfig, quiet: bool) -> None:
    missing = [record.language for record in config.languages
               if not (record.output_dir / "index.html").is_file()]
    if missing:
        print(f"\n=== Initial build for missing language(s): {', '.join(shared_resources.owner_first(missing))} ===")
        build_languages(config, missing, quiet)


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


def cmd_livehtml(config: MultiLanguageBuildConfig, code: str, quiet: bool, incremental: bool) -> None:
    if code != SHARED_ASSETS_OWNER_LANGUAGE:
        ensure_shared_ready(config, quiet)
    env = commands.child_environment(config, code)
    argv = commands.autobuild_argv(
        config, code, port=config.server.port, open_browser=config.server.open_browser,
        incremental=incremental,
    )
    raise SystemExit(run(argv, env, check=False))


def cmd_liveall(config: MultiLanguageBuildConfig, quiet: bool, find: bool, incremental: bool) -> None:
    cmd_ensure(config, quiet)
    if find:
        print("Building search indexes (so search is live from the start)...")
        cmd_search_index(config)
    print("Stopping existing liveall listeners...")
    stop_listeners(config)
    children: list[subprocess.Popen] = []
    try:
        start_live_rebuilders(config, children, incremental=incremental)
        print()
        print(f"Rebuilders running. Starting unified server at "
              f"http://{config.server.host}:{config.server.port} ...")
        print("Live-reload is on: edited pages refresh automatically once a rebuild finishes.")
        print("Press Ctrl-C to stop.")
        run(commands.serve_argv(config, action="restart", live=True,
                                no_search_html_rebuild=True, find=find, incremental=incremental),
            dict(os.environ), check=False)
    except KeyboardInterrupt:
        pass
    finally:
        terminate_all(children)
        print("Stopped.")


def start_live_rebuilders(config: MultiLanguageBuildConfig, children: list[subprocess.Popen], *,
                          incremental: bool = True) -> None:
    """One sphinx-autobuild per language, English first. The others start only after English's
    initial build has published build/shared; if English ends or times out first, none start."""
    codes = shared_resources.owner_first(config.language_codes)
    print("Starting live rebuilders for:", ", ".join(codes))
    shared = shared_resources.shared_dir_for(config)
    for code in codes:
        port = commands.autobuild_port(config, code)
        since_ns = time.time_ns()
        print(f"  [{code}] → {config.for_language(code).output_dir} (autobuild on port {port})")
        child = spawn(
            commands.autobuild_argv(config, code, port=port, open_browser=False, incremental=incremental),
            commands.child_environment(config, code),
        )
        children.append(child)
        if code != SHARED_ASSETS_OWNER_LANGUAGE or not shared_resources.shared_settings(config).enabled:
            continue
        print(f"  [{code}] waiting for build/shared to be published before starting other languages ...",
              flush=True)
        if not shared_resources.wait_for_publication(
                shared, since_ns, lambda: child.poll() is None, timeout_s=SHARED_ASSETS_READY_TIMEOUT_S):
            raise SystemExit(f"launcher: the {code} live rebuilder did not publish {shared}; "
                             "no other language started.")


def cmd_serve(config: MultiLanguageBuildConfig, quiet: bool, find: bool, incremental: bool) -> None:
    cmd_ensure(config, quiet)
    raise SystemExit(run(commands.serve_argv(config, find=find, incremental=incremental),
                         dict(os.environ), check=False))


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main(argv: Sequence[str] | None = None) -> int:
    args = _parse(argv)
    try:
        config = resolve(args)
    except BuildConfigError as exc:
        print(f"launcher: {exc}", file=sys.stderr)
        return 2

    if args.command == "restart-server":
        return run([
            sys.executable, str(PROJECT_ROOT / "tools/serve_docs.py"),
            "--reload", "--build-dir", str(config.build_root),
            "--port", str(config.server.port),
            *config.server.extra_serve_opts,
        ], dict(os.environ), check=False)

    # `stop` needs the snapshot too (serve_docs --kill is driven by it) but has
    # nothing to announce.
    announce(config, write=True, verbose=args.command not in NO_SNAPSHOT_COMMANDS)

    if args.command == "snapshot":
        return 0
    if args.command == "html":
        cmd_html(config, single_language(args, config), args.quiet)
    elif args.command == "build":
        cmd_build(config, args.quiet, find_enabled(args, config))
    elif args.command == "ensure":
        cmd_ensure(config, args.quiet)
    elif args.command == "search-index":
        if not find_enabled(args, config):
            print("launcher: search-index needs Find (installed, without --no-find)", file=sys.stderr)
            return 2
        cmd_search_index(config)
    elif args.command == "livehtml":
        cmd_livehtml(config, single_language(args, config), args.quiet, incremental_enabled(args, config))
    elif args.command == "liveall":
        cmd_liveall(config, args.quiet, find_enabled(args, config), incremental_enabled(args, config))
    elif args.command == "serve":
        cmd_serve(config, args.quiet, find_enabled(args, config), incremental_enabled(args, config))
    elif args.command == "stop":
        cmd_stop(config)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except BuildConfigError as exc:
        print(f"launcher: {exc}", file=sys.stderr)
        sys.exit(2)
