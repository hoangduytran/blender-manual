"""Opt-in normal one-shot launcher integration, reusing Stage 5C resources."""
from pathlib import Path
import json
import subprocess
from shared_resource_only_preview import ROOT, MARKER
from shared_resources_preview import BRANCH
from shared_generated_preview import language_codes
from shared_actual_static_preview import prepare_actual
from translations.render_acknowledgement import run_sphinx

COMMANDS = {'resources','html','build','ensure','serve','search-index','snapshot'}

def select(args, repo, enabled):
    if args.command != 'resources' and not enabled:
        return False
    if args.command not in COMMANDS:
        raise ValueError('Stage 5D supports one-shot targets only; live watcher is a separate checkpoint')
    repo=Path(repo).resolve(); root=repo/ROOT
    requested=Path(args.build_root or 'build')
    if not requested.is_absolute(): requested=repo/requested
    if requested not in (repo/'build',root) and requested.resolve() not in (repo/'build',root):
        raise ValueError('Stage 5D refuses custom build roots')
    if root.is_symlink() or (root.exists() and (not root.is_dir() or not (root/MARKER).is_file() or (root/MARKER).is_symlink())):
        raise ValueError('Stage 5D refuses unmarked resource root')
    args.build_root=str(root)
    return True


def run_stage(args, config, launcher, *, prepare_fn=prepare_actual, branch_reader=None):
    repo=launcher.PROJECT_ROOT.resolve(); root=repo/ROOT
    if branch_reader is None:
        branch_reader=lambda: subprocess.check_output(['git','-C',str(repo),'branch','--show-current'],text=True).strip()
    if branch_reader()!=BRANCH or config.build_root!=root or config.builder!='html':
        raise ValueError('Unexpected Stage 5D branch, output root or builder')
    codes=language_codes([launcher.single_language(args,config)] if args.command=='html' else config.language_codes)
    # Preparation is completely separate from build invocations; English is the
    # sole producer, and all preparation succeeds before any document processing.
    if args.command in {'resources','html','build','ensure','serve'}:
        report=prepare_fn(repo,codes,values={c:config.sphinx_values(c) for c in codes})
        if report['producer']!='en' or report['languages']!=codes or report['sphinx_build_calls']!=0:
            raise RuntimeError('Unexpected resource preparation receipt')
        print(json.dumps(report,indent=2),flush=True)
    if args.command=='resources':
        return 0
    launcher.announce(config,write=args.command!='snapshot')
    if args.command=='snapshot': return 0
    if args.command=='search-index':
        launcher.cmd_search_index(config); return 0
    for code in codes:
        record=config.for_language(code)
        if args.command in {'ensure','serve'} and (record.output_dir/'index.html').is_file() and (record.output_dir/'.buildinfo').is_file():
            continue
        env=launcher.commands.child_environment(config,code)
        # Stage 6 adds the shared publication lock to one-shot document builds.
        from contextlib import nullcontext
        from shared_stage6_watch_preview import lock
        with lock(root/'.lock',shared=True) if root.is_dir() else nullcontext():
            if record.is_translated:
                launcher.run(launcher.commands.smart_mo_argv(config,code),env)
            argv=launcher.commands.sphinx_build_argv(config,code,quiet=args.quiet,tags=('shared_stage5d','shared_stage6'))
            status = run_sphinx(config, code, [*argv, '-D', 'shared_assets_enabled=0'], env, launcher.run)
            if status:
                raise SystemExit(status)
    if args.command=='build': launcher.cmd_search_index(config, compiled=True)
    if args.command=='serve':
        import os
        return launcher.run(launcher.commands.serve_argv(config),dict(os.environ),check=False)
    return 0
