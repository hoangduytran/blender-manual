#!/usr/bin/env python3
"""Actual-config static generation without Sphinx.build(), RST reads or HTML writes.

Only the marked independent preview is published to. A subprocess uses the real
Manual configuration in a disposable output directory, and never runs the build
lifecycle. English produces physical assets before any language consumes them.
"""
from __future__ import annotations
import argparse
import hashlib
import importlib.metadata as metadata
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

from resources.generated_assets import language_codes, validate_language
from resources.images import atomic_copy, signature
from resources.prepared_tree import (ACTUAL_MANIFEST, ACTUAL_GENERATED,
    generated_names, native_stemmers, owned_generated, prepare, managed_root)
from resources.static_assets import package_roots
from resources.legacy_preparation import load_manifest, save_manifest
from common.build_config import project_layout

REQUIRED = {'basic.css','copybutton.js','documentation_options.js','language_data.js','pygments.css'}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def configure(repo, root, codes):
    import launcher
    if launcher.PROJECT_ROOT.resolve() != repo:
        raise ValueError('Wrong launcher repository')
    args = launcher._parse(['build','--langs',','.join(codes),'--build-root',str(root),'--local'])
    config = launcher.resolve(args)
    if config.build_root.resolve() != root or config.builder != 'html' or list(config.language_codes) != codes:
        raise ValueError('Unexpected build configuration')
    return config


def input_key(repo, values, roots):
    # No RST or PO content is opened while checking the preparation key. Stat template and configuration inputs,
    # and include installed distribution versions. A package modified in place
    # outside these roots requires --refresh-generated.
    layout = project_layout(repo)
    inputs = [Path(__file__), layout.source_dir/'conf.py', repo/'tools/translations/sphinx_ui.py',
              layout.locale_root/values['language']/'LC_MESSAGES/sphinx.po', *native_stemmers()]
    for base in [repo/'build_files/extensions', repo/'build_files/templates',
                 layout.source_dir/'_templates', repo/'build_files/theme',
                 repo/'tools/common', *roots, *(p.parent for p in roots if p.parent != repo)]:
        if not base.is_dir():
            continue
        inputs.extend(p for p in base.rglob('*') if p.is_file() and
                      (p.suffix in {'.py','.jinja','.html','.xml'} or p.name.endswith('_t')))
    spec = importlib.util.find_spec('sphinx')
    if spec is not None and spec.origin:
        locale=Path(spec.origin).resolve().parent/'locale'/values['language']
        if locale.is_dir():
            inputs.extend(p for p in locale.rglob('*') if p.is_file() and p.suffix in {'.js','.mo'})
    packages = {}
    for name in ('Sphinx','furo','sphinx-basic-ng','sphinx-copybutton','Pygments','Babel','Jinja2','docutils'):
        try:
            packages[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            packages[name] = None
    key = dict(values=values, packages=packages, python=sys.version,
               inputs={str(p):signature(p) for p in sorted(set(inputs)) if p.is_file()})
    return hashlib.sha256(json.dumps(key,sort_keys=True).encode()).hexdigest()


def cache_valid(out, record, key, required):
    owned = owned_generated(out)
    files = record.get('files', {})
    if record.get('key') != key or not isinstance(files,dict) or set(files)!=owned or not required <= owned:
        return False
    return all((out/'_static'/name).is_file() and signature(out/'_static'/name)==sig
               for name,sig in files.items())


def required_names(code, values):
    result = set(REQUIRED)
    if values.get('html_use_opensearch'):
        result.add('opensearch.xml')
    spec = importlib.util.find_spec('sphinx')
    packaged = (Path(spec.origin).parent/'locale'/code/'LC_MESSAGES'/'sphinx.js'
                if spec and spec.origin else None)
    installed = Path(sys.prefix)/'share'/'sphinx'/'locale'/code/'sphinx.js'
    if (packaged and packaged.is_file()) or installed.is_file():
        result.add('translations.js')
    return result


def generated_inventory(static, physical, required, code):
    result = {}
    allowed = generated_names()
    for p in static.rglob('*'):
        if p.is_symlink():
            raise ValueError(f'Native static symlink: {p}')
        if not p.is_file():
            continue
        name = p.relative_to(static).as_posix()
        if name in physical:
            raise RuntimeError(f'Unexpected native physical copy: {name}')
        if name not in allowed:
            raise RuntimeError(f'Unclassified native static resource: {name}')
        result[name] = p
    if not required <= result.keys():
        raise RuntimeError(f'{code}: missing generated files {sorted(required-result.keys())}')
    validate_language(result['documentation_options.js'],code)
    return result


def check_reference(repo, code, generated):
    # Native baseline already exists for EN. Comparison is diagnostic and does
    # not silently adopt old bytes; configuration may have changed since then.
    root=repo/'build-resource-stage5-native'
    static=root/code/'_static'
    marker=root/'.stage5-manual-v1'
    if root.is_symlink() or not marker.is_file() or marker.is_symlink() or not static.is_dir() or static.is_symlink() or static.parent.is_symlink():
        return {'available':False}
    actual={n:sha(p) for n,p in generated.items()}
    prior={n:sha(static/n) for n in sorted(ACTUAL_GENERATED)
           if (static/n).is_file() and not (static/n).is_symlink()}
    return dict(available=True, equal=actual==prior,
                different=sorted(n for n in actual.keys()|prior.keys() if actual.get(n)!=prior.get(n)))


def publish(out, generated, key, previous, comparison):
    owned=owned_generated(out)
    dst=out/'_static'
    if dst.is_symlink() or not dst.is_dir():
        raise ValueError('Generated destination must be a real directory')
    for name in generated:
        p=dst/name
        if p.is_symlink() or (p.exists() and name not in owned):
            raise ValueError(f'Unowned generated destination: {p}')
    manifest=out/ACTUAL_MANIFEST
    # Journal ownership first, so an interrupted publish can safely repair only
    # files belonging to this component. A missing key always forces retry.
    journal=dict(names=sorted(owned|generated.keys()),key=None,files={})
    save_manifest(manifest,previous,journal)
    writes=0
    for name,source in generated.items():
        p=dst/name
        if not p.is_file() or sha(p)!=sha(source):
            atomic_copy(source,p);writes+=1
    for name in owned-generated.keys():
        p=dst/name
        if p.exists():
            p.unlink();writes+=1
    record=dict(names=sorted(generated),key=key,files={n:signature(dst/n) for n in generated},
                reference=comparison)
    save_manifest(manifest,journal,record)
    return writes


def install_audit(scratch):
    """Fail before any document read or HTML write; reject external file writes."""
    def hook(event,args):
        if event!='open' or not args or isinstance(args[0],int) or args[0] is None:
            return
        raw,mode,flags=args
        path=Path(os.fsdecode(raw)).resolve()
        writing=bool(flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND))
        if path.suffix.lower() in {'.rst', '.doctree'} or path.name == 'environment.pickle':
            raise RuntimeError(f'Document/cache open forbidden in resource generation: {path}')
        if writing and (path.suffix.lower()=='.html' or not path.is_relative_to(scratch)):
            raise RuntimeError(f'Forbidden write in resource generation: {path}')
    sys.addaudithook(hook)


def physical_filter(static, physical, skipped):
    """Skip a known physical file only if Sphinx names the exact source."""
    def skip(source,dest):
        src=Path(source).resolve(); target=Path(dest)
        if target.is_dir():
            target=target/src.name
        target=target.resolve()
        if not target.is_relative_to(static):
            raise RuntimeError(f'Unexpected static-copy destination: {target}')
        rel=target.relative_to(static).as_posix()
        if rel not in physical:
            return False
        if src != Path(physical[rel]).resolve():
            raise RuntimeError(f'Static producer conflict: {rel}: {src} != {physical[rel]}')
        skipped.add(rel)
        return True
    return skip


def render_opensearch(builder, static, relative_uri, is_url):
    """Render the native XML template without HTML page-context listeners.

    Match Sphinx 9.1's root-page URL setup (including the native baseline's
    favicon URL); production URL migration is a separate concern.
    """
    context = builder.globalcontext.copy()
    base = builder.get_target_uri('opensearch').rsplit('#', 1)[0]
    def pathto(otheruri, resource=False, baseuri=base):
        if resource and '://' in otheruri:
            return otheruri
        if not resource:
            otheruri = builder.get_target_uri(otheruri)
        uri = relative_uri(baseuri, otheruri) or '#'
        if uri == '#' and not builder.allow_sharp_as_current_path:
            uri = baseuri
        return uri
    context.update(pathto=pathto, pagename='opensearch',
                   current_page_name='opensearch',
                   encoding=builder.config.html_output_encoding,
                   content_root='./')
    for name in ('logo_url', 'favicon_url'):
        value = context.get(name)
        if value and not is_url(value):
            context[name] = pathto('_static/' + value, resource=True)
    output = builder.templates.render('opensearch.xml', context)
    (static/'opensearch.xml').write_text(output, encoding=context['encoding'],
                                       errors='xmlcharrefreplace')


def finalize_theme_stylesheet(app, static):
    """Run only the theme's stylesheet generator, not build-finished listeners."""
    if app.config.html_theme != 'furo':
        return False
    from furo import get_pygments_stylesheet, update_known_styles_state
    update_known_styles_state(app)
    css = get_pygments_stylesheet()
    if not css or 'prefers-color-scheme: dark' not in css or 'body[data-theme="dark"]' not in css:
        raise RuntimeError('Incomplete Furo light/dark stylesheet')
    (static/'pygments.css').write_text(css, encoding='utf-8')
    return True


def worker(repo, scratch, code, physical_file):
    """One actual-configuration Sphinx initialization, in a new process."""
    from sphinx.application import Sphinx
    from sphinx.builders import html as html_module
    from sphinx.util import fileutil
    from sphinx import __version__
    if __version__ != '9.1.0':
        raise RuntimeError(f'Native static API verified against Sphinx 9.1.0, found {__version__}')
    if (scratch.parent!=repo or not scratch.name.startswith('.actual-static-')
            or scratch.is_symlink() or not (scratch/'.actual-static-worker-v1').is_file()
            or (scratch/'.actual-static-worker-v1').is_symlink()
            or physical_file.resolve()!=scratch/'physical.json'
            or language_codes([code])[-1]!=code):
        raise RuntimeError('Unexpected actual-static scratch scope')
    physical=json.loads(physical_file.read_text())
    out=scratch/code; static=out/'_static'; doctrees=scratch/'.doctrees'/code
    install_audit(scratch)
    app=Sphinx(srcdir=str(project_layout(repo).source_dir),confdir=str(project_layout(repo).source_dir),outdir=str(out),
               doctreedir=str(doctrees),buildername='html',
               confoverrides={'language':code,'shared_assets_enabled':False,'intersphinx_mapping':{}},
               status=sys.stderr,warning=sys.stderr,freshenv=True,warningiserror=True,
               tags=['shared_stage5_native'],parallel=1)
    if Path(app.outdir).resolve()!=out or app.config.shared_assets_enabled or app.config.language!=code:
        raise RuntimeError('Unexpected native resource configuration')
    def forbidden(*args,**kwargs):
        raise RuntimeError('Document build forbidden in resource-only worker')
    app.build=forbidden
    app.builder.read=forbidden
    app.builder.write=forbidden
    app.connect('source-read',forbidden)
    builder=app.builder
    builder.prepare_writing(set())
    skipped=set(); skip=physical_filter(static,physical,skipped)
    original_asset=fileutil.copy_asset_file
    original_copy=html_module.copyfile
    def asset(source,destination,*args,**kwargs):
        if not skip(source,destination):
            return original_asset(source,destination,*args,**kwargs)
    def copy(source,dest,*args,**kwargs):
        if not skip(source,dest):
            return original_copy(source,dest,*args,**kwargs)
    # Sphinx 9.1 static dirs use copytree. Keep its original recursion and
    # metadata behaviour but supply a copy function for registered raw files.
    import shutil
    def guarded_raw(src,dst):
        if skip(src,dst):
            return str(dst)
        return shutil.copy2(src,dst)
    def guarded_dirs():
        for source in builder._registry.static_dirs:
            if not source.is_dir():
                raise RuntimeError(f'Missing registered static directory: {source}')
            shutil.copytree(source,static,dirs_exist_ok=True,copy_function=guarded_raw)
    with patch.object(fileutil,'copy_asset_file',asset), patch.object(html_module,'copyfile',copy), patch.object(builder,'copy_static_dirs',guarded_dirs):
        builder.copy_static_files()
    finalize_theme_stylesheet(app, static)
    if app.config.html_use_opensearch and builder.search:
        render_opensearch(builder, static, html_module.relative_uri, html_module.is_url)
    if getattr(app,'statuscode',0):
        raise RuntimeError(f'Sphinx reported status {app.statuscode}')
    if any(out.rglob('*.html')) or any(doctrees.rglob('*.doctree')):
        raise RuntimeError('Unexpected document output')
    print(json.dumps({'physical_paths_skipped':sorted(skipped),'manual_rst_read':0,
                      'manual_html_written':0,'sphinx_build_calls':0,
                      'sphinx_version':__version__,'theme':app.config.html_theme,
                      'configuration':str(Path(app.confdir)/'conf.py'),
                      'html_use_opensearch':app.config.html_use_opensearch}))


def run_native(repo, code, codes, physical, scratch):
    (scratch/'.actual-static-worker-v1').touch()
    config=configure(repo,scratch,codes)
    config.write_snapshots()
    path=scratch/'physical.json';path.write_text(json.dumps({n:str(p) for n,p in physical.items()}))
    argv=[sys.executable,'-m','resources.sphinx_static_assets','--worker',str(scratch),code,str(path)]
    env=config.child_environment(code);env['PYTHONDONTWRITEBYTECODE']='1'
    env['PYTHONPATH'] = os.pathsep.join(filter(None, (str(repo / 'tools'), env.get('PYTHONPATH'))))
    proc=subprocess.run(argv,cwd=repo,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    if proc.returncode:
        raise RuntimeError(f'Actual static worker failed for {code}:\n{proc.stdout}\n{proc.stderr}')
    if any(s in proc.stderr.lower() for s in ('failed to copy','cannot copy static','error writing file','no space left')):
        raise RuntimeError(f'Native resource generation warned of I/O failure:\n{proc.stderr}')
    result=json.loads(proc.stdout.strip().splitlines()[-1])
    if any(result.get(k)!=0 for k in ('manual_rst_read','manual_html_written','sphinx_build_calls')):
        raise RuntimeError(f'Unexpected native worker receipt: {result}')
    return result


def cleanup(scratch):
    scratch.cleanup()


def prepare_actual(repo,languages,*,roots=None,values=None,runner=run_native,refresh=False,
                   shared_readonly=False, build_root=None):
    repo=Path(repo).resolve();codes=language_codes(languages)
    root = managed_root(repo, build_root)
    roots=package_roots() if roots is None else roots
    if values is None:
        config=configure(repo,root,codes)
        values={c:config.sphinx_values(c) for c in codes}
    keys={c:input_key(repo,{k:v for k,v in values[c].items() if k!='locale_dirs'},roots) for c in codes}
    def after(repo,root,code,physical):
        out=root/code;previous=load_manifest(out/ACTUAL_MANIFEST)
        required=required_names(code,values[code]);key=keys[code]
        if not refresh and cache_valid(out,previous,key,required):
            return dict(initializations=0,generated_writes=0,files=len(previous['files']),
                        physical_paths_skipped=0,reference=previous.get('reference',{}))
        scratch=tempfile.TemporaryDirectory(prefix='.actual-static-',dir=repo)
        try:
            work=Path(scratch.name).resolve()
            result=runner(repo,code,codes,physical,work)
            generated=generated_inventory(work/code/'_static',physical,required,code)
            comparison=check_reference(repo,code,generated)
            writes=publish(out,generated,key,previous,comparison)
            return dict(initializations=1,generated_writes=writes,files=len(generated),
                        physical_paths_skipped=len(result['physical_paths_skipped']),reference=comparison,
                        worker={k:v for k,v in result.items() if k!='physical_paths_skipped'})
        finally:
            cleanup(scratch)
    report=prepare(repo,codes,roots=roots,after_language=after,stable_layout=True,
                   shared_readonly=shared_readonly, build_root=root)
    report['sphinx_build_calls']=0
    return report


def main():
    repo=Path(__file__).resolve().parents[2]
    if len(sys.argv)>1 and sys.argv[1]=='--worker':
        _,_,scratch,code,physical=sys.argv
        worker(repo,Path(scratch).resolve(),code,Path(physical));return
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--languages',default='vi,en')
    parser.add_argument('--refresh-generated',action='store_true')
    args=parser.parse_args()
    from livehtml.watcher import session
    with session(repo):
        print(json.dumps(prepare_actual(repo,args.languages.replace(',',' ').split(),refresh=args.refresh_generated),indent=2))

if __name__=='__main__': main()
