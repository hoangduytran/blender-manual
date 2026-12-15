"""Opt-in normal one-shot launcher integration, reusing Stage 5C resources."""
import json
from common.build_commands import ENV_RECONCILE_SHARD_SOURCES
from shared_resource_only_preview import MARKER, managed_root
from shared_generated_preview import language_codes
from shared_actual_static_preview import prepare_actual
from translations.render_acknowledgement import run_sphinx

COMMANDS = {'resources','html','build','ensure','serve','restart-server','search-index','snapshot'}

def select(args, repo, enabled):
    if args.command != 'resources' and not enabled:
        return False
    if args.command not in COMMANDS:
        raise ValueError('Stage 5D supports one-shot targets only; live watcher is a separate checkpoint')
    args.build_root = str(managed_root(repo, args.build_root))
    return True


def run_stage(args, config, launcher, *, prepare_fn=prepare_actual):
    repo = launcher.PROJECT_ROOT.resolve()
    root = managed_root(repo, config.build_root)
    if config.builder != 'html':
        raise ValueError('Managed resources require the HTML builder')
    requested = launcher.single_language(args, config) if args.command == 'html' else None
    codes = language_codes([requested] if requested else config.language_codes)
    source = None
    if args.command in {'html', 'build'} and getattr(config, 'no_intersphinx', False):
        import shared_warm_start as warm
        from shared_static_preview import package_roots

        roots = package_roots()
        source = warm.inputs(config, codes, roots)
        if warm.matches(config, codes, source):
            print('Managed build verified; build stages skipped', flush=True)
            return 0
    # Preparation is completely separate from build invocations; English is the
    # sole producer, and all preparation succeeds before any document processing.
    if args.command in {'resources','html','build','ensure','serve'}:
        report=prepare_fn(repo,codes,values={c:config.sphinx_values(c) for c in codes},
                          shared_readonly=requested not in (None, 'en'), build_root=root)
        if report['producer']!='en' or report['languages']!=codes or report['sphinx_build_calls']!=0:
            raise RuntimeError('Unexpected resource preparation receipt')
        print(json.dumps(report,indent=2),flush=True)
    if args.command=='resources':
        return 0
    launcher.announce(config,write=args.command!='snapshot')
    if args.command=='snapshot': return 0
    if args.command=='search-index':
        launcher.cmd_search_index(config); return 0
    from contextlib import nullcontext
    from shared_stage6_watch_preview import GEOMETRY, lock, startup_geometry
    from shared_unified_preview import save_manifest

    geometry = None
    image_docs = {}
    documents = [requested] if requested else codes
    if args.command in {'html', 'build'} and (root / MARKER).is_file():
        with lock(root / '.lock', shared=True):
            _, image_docs, geometry = startup_geometry(repo, root, documents)
    for code in documents:
        record=config.for_language(code)
        if args.command in {'ensure','serve'} and (record.output_dir/'index.html').is_file() and (record.output_dir/'.buildinfo').is_file():
            continue
        sources = sorted(doc + '.rst' for doc in image_docs.get(code, ()))
        env = (launcher.commands.child_environment(config, code, source_events=sources)
               if sources else launcher.commands.child_environment(config, code))
        env[ENV_RECONCILE_SHARD_SOURCES] = '1'
        with lock(root/'.lock',shared=True) if root.is_dir() else nullcontext():
            if record.is_translated:
                launcher.run(launcher.commands.smart_mo_argv(config,code),env)
            argv=launcher.commands.sphinx_build_argv(config,code,quiet=args.quiet,tags=('shared_stage5d','shared_stage6'))
            status = run_sphinx(config, code, [*argv, '-D', 'shared_assets_enabled=0'], env, launcher.run)
            if status:
                raise SystemExit(status)
    if geometry is not None:
        old, new = geometry
        if requested is not None:
            # A single-language build cannot acknowledge shared changes for
            # other languages whose HTML may still use the previous geometry.
            new = {key: value for key, value in new.items() if not key.startswith('/')}
            new.update({key: value for key, value in old.items() if key.startswith('/')})
        save_manifest(root / GEOMETRY, old, new)
    if args.command=='build':
        launcher.cmd_search_index(config, compiled=True)
        if source is not None and warm.inputs(config, codes, roots) == source:
            warm.store(config, codes, source)
    if args.command=='serve':
        import os
        return launcher.run(launcher.commands.serve_argv(config),dict(os.environ),check=False)
    return 0
