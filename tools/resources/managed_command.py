"""One-shot commands using English-first managed resources."""
import json
import os
from common.build_commands import ENV_RECONCILE_SHARD_SOURCES, SphinxOption, option_value
from common.build_config import OUTPUT_INDEX_PAGE, SphinxSetting
from common.constants import DEFAULT_LANGUAGE, ENV_FLAG_ON, ENV_SESSION_LOCK_FD, HTML_BUILDER_NAME
from common.launcher_command import PREPARING_COMMANDS, LauncherCommand
from resources.image_geometry import publish_geometry, startup_geometry
from resources.prepared_tree import MARKER, is_english_preparation, lock, managed_root
from resources.generated_assets import language_codes
from common.constants import BUILDINFO_FILENAME
from resources.resource_names import JSON_INDENT, LOCK_FILENAME
from resources.sphinx_static_assets import prepare_actual
from translations.render_acknowledgement import run_sphinx
from translations.sphinx_ui import RENDER_TAGS

COMMANDS = {
    LauncherCommand.RESOURCES, LauncherCommand.HTML, LauncherCommand.BUILD, LauncherCommand.ENSURE,
    LauncherCommand.SERVE, LauncherCommand.RESTART_SERVER, LauncherCommand.SEARCH_INDEX, LauncherCommand.SNAPSHOT,
}
# Commands whose one-shot build may be skipped when the warm-start receipt matches.
BUILDING_COMMANDS = frozenset({LauncherCommand.HTML, LauncherCommand.BUILD})
# Commands that build only languages without existing output.
ENSURING_COMMANDS = frozenset({LauncherCommand.ENSURE, LauncherCommand.SERVE})
# The legacy shared-assets extension stays off in managed renders.
_LEGACY_SHARING_OFF = option_value(SphinxSetting.SHARED_ASSETS_ENABLED, 0)


def _has_built_output(output_dir):
    """A language output Sphinx has completed before (its entry page and build info exist)."""
    return (output_dir/OUTPUT_INDEX_PAGE).is_file() and (output_dir/BUILDINFO_FILENAME).is_file()


def select(args, repo, enabled):
    if args.command != LauncherCommand.RESOURCES and not enabled:
        return False
    if args.command not in COMMANDS:
        raise ValueError('This managed command supports one-shot targets only')
    args.build_root = str(managed_root(repo, args.build_root))
    return True


def run_managed(args, config, launcher, *, prepare_fn=prepare_actual, pass_fds=()):
    """Run a managed one-shot *args.command*.

    *pass_fds*: the session lock's descriptor, under a session (launcher.main). Every child that writes the
    root inherits it (M11-F2): a child that outlives a killed launcher still holds the lock until it exits.
    That includes the HTTP server of ``serve``: its PO watcher (serve_docs, ``rebuild_html``) rebuilds the
    index, the MO files and the HTML into the root on a PO change and at start, through children of its own;
    ``ENV_SESSION_LOCK_FD`` names the descriptor so that the server passes it on to them. The root stays in use as long
    as the server runs, an orphaned one included; the next session's refusal names it (prepared_tree.lock).
    """
    def run_writer(argv, env, **kwargs):
        return launcher.run(argv, env, pass_fds=pass_fds, **kwargs)

    repo = launcher.PROJECT_ROOT.resolve()
    root = managed_root(repo, config.build_root)
    if config.builder != HTML_BUILDER_NAME:
        raise ValueError('Managed resources require the HTML builder')
    # Every managed one-shot command publishes the browser configuration first, the
    # verified early return and ``snapshot`` included; it is no build output, so the
    # warm-start check below is unaffected (review-c4p2b B1/B2). Existing outputs
    # only: a fresh root is not created here (V1).
    config.publish_client_documents()
    requested = launcher.single_language(args, config) if args.command == LauncherCommand.HTML else None
    codes = language_codes([requested] if requested else config.language_codes)
    source = None
    is_building = args.command in BUILDING_COMMANDS
    if is_building and getattr(config, 'no_intersphinx', False):
        import incremental_build.warm_start as warm
        from resources.static_assets import package_roots

        roots = package_roots()
        source = warm.inputs(config, codes, roots)
        if warm.matches(config, codes, source):
            print('Managed build verified; build stages skipped', flush=True)
            return 0
    # Preparation is completely separate from build invocations; English is the
    # sole producer, and all preparation succeeds before any document processing.
    if args.command in PREPARING_COMMANDS:
        report=prepare_fn(repo,codes,config,shared_readonly=requested not in (None, DEFAULT_LANGUAGE),
                          build_root=root)
        if not is_english_preparation(report, codes):
            raise RuntimeError('Unexpected resource preparation receipt')
        print(json.dumps(report,indent=JSON_INDENT),flush=True)
    if args.command==LauncherCommand.RESOURCES:
        return 0
    # Snapshots go only into an existing root, which managed_root has proven marked: a
    # command that builds nothing (search-index before any build) creates no root, since
    # an unmarked one would be refused by every later managed command (C5k, as V1 above).
    # Every root is created by prepared_tree (session, marked_root); the commands that
    # create one have already done so under session(). The write itself creates no
    # directory, so a root removed meanwhile is not recreated either (review-c5k N1).
    launcher.announce(config, write=args.command != LauncherCommand.SNAPSHOT, create_root=False)
    if args.command==LauncherCommand.SNAPSHOT: return 0
    if args.command==LauncherCommand.SEARCH_INDEX:
        launcher.cmd_search_index(config, pass_fds=pass_fds); return 0
    from contextlib import nullcontext
    geometry = None
    image_docs = {}
    documents = [requested] if requested else codes
    if is_building and (root / MARKER).is_file():
        with lock(root / LOCK_FILENAME, shared=True):
            _, image_docs, geometry = startup_geometry(repo, root, documents)
    for code in documents:
        record=config.for_language(code)
        if args.command in ENSURING_COMMANDS and _has_built_output(record.output_dir):
            continue
        sources = sorted(doc + '.rst' for doc in image_docs.get(code, ()))
        env = (launcher.commands.child_environment(config, code, source_events=sources)
               if sources else launcher.commands.child_environment(config, code))
        env[ENV_RECONCILE_SHARD_SOURCES] = ENV_FLAG_ON
        with lock(root/LOCK_FILENAME,shared=True) if root.is_dir() else nullcontext():
            if record.is_translated:
                run_writer(launcher.commands.smart_mo_argv(config,code),env)
            argv=launcher.commands.sphinx_build_argv(config,code,quiet=args.quiet,tags=RENDER_TAGS)
            status = run_sphinx(config, code, [*argv, SphinxOption.DEFINE, _LEGACY_SHARING_OFF], env, run_writer)
            if status:
                raise SystemExit(status)
    if geometry is not None:
        publish_geometry(root, *geometry, keep_shared=requested is not None)
    config.publish_client_documents()   # into the outputs this build may have just created
    if args.command==LauncherCommand.BUILD:
        launcher.cmd_search_index(config, compiled=True, pass_fds=pass_fds)
        if source is not None and warm.inputs(config, codes, roots) == source:
            warm.store(config, codes, source)
    if args.command==LauncherCommand.SERVE:
        env = dict(os.environ)
        if pass_fds:
            env[ENV_SESSION_LOCK_FD] = str(pass_fds[0])   # serve_docs passes it on to its writers (M11-F2)
        return run_writer(launcher.commands.serve_argv(config), env, check=False)
    return 0
