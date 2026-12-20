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
from types import MappingProxyType
from unittest.mock import patch

from enum import StrEnum

from common.process_logging import configure_process_logging
from resources.generated_assets import language_codes, validate_language
from resources.images import atomic_copy, repository_of_tools, signature
from resources.prepared_tree import (ACTUAL_MANIFEST, ACTUAL_GENERATED, ActualManifestKey,
    GeneratedStaticReport, PreparationReport, generated_names, native_stemmers, owned_generated, prepare,
    managed_root, load_manifest, publication_scratch, save_manifest, session)
from resources.static_assets import THEME_STATIC_SOURCE, package_roots
from resources.resource_names import (
    DOCUMENTATION_OPTIONS_JS, JSON_INDENT, OPENSEARCH_PAGENAME, OPENSEARCH_XML, PYGMENTS_CSS, STATIC_DIR,
    TEMPLATE_NAME_SUFFIX, TRANSLATIONS_JS, split_languages,
)
from common.scratch import OwnedScratch, discard_abandoned_scratch
from common.build_config import ConfigInput, MultiLanguageBuildConfig, SphinxSetting, project_layout
from common.constants import (
    ENVIRONMENT_PICKLE,
    DOCTREES_DIRNAME, ENV_FLAG_ON, FILE_ENCODING, HTML_BUILDER_NAME, HTML_SUFFIX, LC_MESSAGES, SphinxEvent,
)
from translations.sphinx_ui import STATIC_WORKER_MARKER as WORKER_MARKER, SharedStageTag

REQUIRED = {'basic.css','copybutton.js',DOCUMENTATION_OPTIONS_JS,'language_data.js',PYGMENTS_CSS}
WORKER_FLAG = '--worker'
WORKER_MODULE = 'resources.sphinx_static_assets'
INTERSPHINX_MAPPING = 'intersphinx_mapping'
SCRATCH_PREFIX = '.actual-static-'
PHYSICAL_FILENAME = 'physical.json'
STAGE5_NATIVE_ROOT = 'build-resource-stage5-native'
STAGE5_NATIVE_MARKER = '.stage5-manual-v1'
VERIFIED_SPHINX_VERSION = '9.1.0'
NATIVE_TAG = SharedStageTag.STAGE5_NATIVE.value
DEFAULT_ACTUAL_LANGUAGES = 'vi,en'
SPHINX_CATALOGUE_JS = 'sphinx.js'
SPHINX_CATALOGUE_PO = 'sphinx.po'
# Inputs of the preparation key: suffixes of template and configuration files.
KEY_INPUT_SUFFIXES = frozenset({'.py', '.jinja', '.html', '.xml'})
SPHINX_LOCALE_SUFFIXES = frozenset({'.js', '.mo'})
KEY_PACKAGES = ('Sphinx', 'furo', 'sphinx-basic-ng', 'sphinx-copybutton', 'Pygments', 'Babel', 'Jinja2', 'docutils')
# Words in the worker's error output that mean a copy failed although Sphinx exited cleanly.
IO_FAILURE_MARKERS = ('failed to copy', 'cannot copy static', 'error writing file', 'no space left')
# Opened by Sphinx only when it reads documents or its environment cache.
DOCUMENT_SUFFIXES = frozenset({'.rst', '.doctree'})
_FURO_DARK_MARKERS = ('prefers-color-scheme: dark', 'body[data-theme="dark"]')
_URL_SCHEME_SEPARATOR = '://'
_CURRENT_PAGE = '#'
_PYTHONPATH = 'PYTHONPATH'
_NO_BYTECODE_ENV = 'PYTHONDONTWRITEBYTECODE'
# prepare_actual's refusal of a configuration resolved for another checkout than its repository.
WRONG_REPOSITORY = 'Wrong launcher repository'
# The worker's configuration policy, as ``launcher build --local`` resolved it: never live, offline
# intersphinx (run_native for the scratch root, main for the default managed root).
BUILD_LOCAL = MappingProxyType({ConfigInput.LIVE: False, ConfigInput.NO_INTERSPHINX: True})


class WorkerReceipt(StrEnum):
    """Keys of the worker's JSON receipt that the parent checks; its skipped
    physical paths use ``GeneratedStaticReport.PHYSICAL_PATHS_SKIPPED``, the key they are reported under."""

    MANUAL_RST_READ = 'manual_rst_read'
    MANUAL_HTML_WRITTEN = 'manual_html_written'
    SPHINX_BUILD_CALLS = 'sphinx_build_calls'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def input_key(repo, values, roots):
    # No RST or PO content is opened while checking the preparation key. Stat template and configuration inputs,
    # and include installed distribution versions. A package modified in place
    # outside these roots requires --refresh-generated.
    layout = project_layout(repo)
    language = values[SphinxSetting.LANGUAGE]
    inputs = [Path(__file__), layout.source_dir/'conf.py', repo/'tools/translations/sphinx_ui.py',
              layout.locale_root/language/LC_MESSAGES/SPHINX_CATALOGUE_PO, *native_stemmers()]
    for base in [repo/'build_files/extensions', repo/'build_files/templates',
                 layout.source_dir/'_templates', repo.joinpath(*THEME_STATIC_SOURCE),
                 repo/'tools/common', *roots, *(p.parent for p in roots if p.parent != repo)]:
        if not base.is_dir():
            continue
        inputs.extend(p for p in base.rglob('*') if p.is_file() and _is_key_input(p))
    spec = importlib.util.find_spec('sphinx')
    if spec is not None and spec.origin:
        locale=Path(spec.origin).resolve().parent/'locale'/language
        if locale.is_dir():
            inputs.extend(p for p in locale.rglob('*') if p.is_file() and p.suffix in SPHINX_LOCALE_SUFFIXES)
    packages = {}
    for name in KEY_PACKAGES:
        try:
            packages[name] = metadata.version(name)
        except metadata.PackageNotFoundError:
            packages[name] = None
    key = dict(values=values, packages=packages, python=sys.version,
               inputs={str(p):signature(p) for p in sorted(set(inputs)) if p.is_file()})
    return hashlib.sha256(json.dumps(key,sort_keys=True).encode()).hexdigest()


def _is_key_input(path):
    """A template or configuration file whose state is part of the preparation key."""
    return path.suffix in KEY_INPUT_SUFFIXES or path.name.endswith(TEMPLATE_NAME_SUFFIX)


def cache_valid(out, record, key, required):
    owned = owned_generated(out)
    files = record.get(ActualManifestKey.FILES, {})
    is_same_key = record.get(ActualManifestKey.KEY) == key
    is_owned_record = isinstance(files, dict) and set(files) == owned and required <= owned
    if not (is_same_key and is_owned_record):
        return False
    static = out/STATIC_DIR
    return all((static/name).is_file() and signature(static/name)==sig
               for name,sig in files.items())


def required_names(code, values):
    result = set(REQUIRED)
    if values.get(SphinxSetting.HTML_USE_OPENSEARCH):
        result.add(OPENSEARCH_XML)
    spec = importlib.util.find_spec('sphinx')
    packaged = (Path(spec.origin).parent/'locale'/code/LC_MESSAGES/SPHINX_CATALOGUE_JS
                if spec and spec.origin else None)
    installed = Path(sys.prefix)/'share'/'sphinx'/'locale'/code/SPHINX_CATALOGUE_JS
    has_sphinx_catalogue = (packaged is not None and packaged.is_file()) or installed.is_file()
    if has_sphinx_catalogue:
        result.add(TRANSLATIONS_JS)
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
    validate_language(result[DOCUMENTATION_OPTIONS_JS],code)
    return result


def check_reference(repo, code, generated):
    # Native baseline already exists for EN. Comparison is diagnostic and does
    # not silently adopt old bytes; configuration may have changed since then.
    root=repo/STAGE5_NATIVE_ROOT
    static=root/code/STATIC_DIR
    marker=root/STAGE5_NATIVE_MARKER
    is_marked_root = not root.is_symlink() and marker.is_file() and not marker.is_symlink()
    is_real_static = static.is_dir() and not static.is_symlink() and not static.parent.is_symlink()
    if not (is_marked_root and is_real_static):
        return {'available':False}
    actual={n:sha(p) for n,p in generated.items()}
    prior={n:sha(static/n) for n in sorted(ACTUAL_GENERATED)
           if (static/n).is_file() and not (static/n).is_symlink()}
    return dict(available=True, equal=actual==prior,
                different=sorted(n for n in actual.keys()|prior.keys() if actual.get(n)!=prior.get(n)))


def publish(out, generated, key, previous, comparison):
    owned=owned_generated(out)
    dst=out/STATIC_DIR
    if dst.is_symlink() or not dst.is_dir():
        raise ValueError('Generated destination must be a real directory')
    for name in generated:
        p=dst/name
        is_unowned_entry = p.exists() and name not in owned
        if p.is_symlink() or is_unowned_entry:
            raise ValueError(f'Unowned generated destination: {p}')
    manifest=out/ACTUAL_MANIFEST
    # Journal ownership first, so an interrupted publish can safely repair only
    # files belonging to this component. A missing key always forces retry.
    journal={ActualManifestKey.NAMES: sorted(owned|generated.keys()), ActualManifestKey.KEY: None,
             ActualManifestKey.FILES: {}}
    save_manifest(manifest,previous,journal)
    writes=0
    # Staged outside _static: a killed copy must not leave an unowned file there.
    with publication_scratch(out.parent) as staging:
        for name,source in generated.items():
            p=dst/name
            if not p.is_file() or sha(p)!=sha(source):
                atomic_copy(source,p,scratch=Path(staging));writes+=1
    for name in owned-generated.keys():
        p=dst/name
        if p.exists():
            p.unlink();writes+=1
    record={ActualManifestKey.NAMES: sorted(generated), ActualManifestKey.KEY: key,
            ActualManifestKey.FILES: {n:signature(dst/n) for n in generated},
            ActualManifestKey.REFERENCE: comparison}
    save_manifest(manifest,journal,record)
    return writes


_OPEN_AUDIT_EVENT = 'open'
_WRITE_FLAGS = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND


def install_audit(scratch):
    """Fail before any document read or HTML write; reject external file writes."""
    def hook(event,args):
        is_path_open = event == _OPEN_AUDIT_EVENT and args and not isinstance(args[0], int) and args[0] is not None
        if not is_path_open:
            return
        raw,mode,flags=args
        path=Path(os.fsdecode(raw)).resolve()
        writing=bool(flags & _WRITE_FLAGS)
        suffix = path.suffix.lower()
        if suffix in DOCUMENT_SUFFIXES or path.name == ENVIRONMENT_PICKLE:
            raise RuntimeError(f'Document/cache open forbidden in resource generation: {path}')
        is_forbidden_target = suffix == HTML_SUFFIX or not path.is_relative_to(scratch)
        if writing and is_forbidden_target:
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
    base = builder.get_target_uri(OPENSEARCH_PAGENAME).rsplit(_CURRENT_PAGE, 1)[0]
    def pathto(otheruri, resource=False, baseuri=base):
        if resource and _URL_SCHEME_SEPARATOR in otheruri:
            return otheruri
        if not resource:
            otheruri = builder.get_target_uri(otheruri)
        uri = relative_uri(baseuri, otheruri) or _CURRENT_PAGE
        if uri == _CURRENT_PAGE and not builder.allow_sharp_as_current_path:
            uri = baseuri
        return uri
    context.update(pathto=pathto, pagename=OPENSEARCH_PAGENAME,
                   current_page_name=OPENSEARCH_PAGENAME,
                   encoding=builder.config.html_output_encoding,
                   content_root='./')
    for name in ('logo_url', 'favicon_url'):
        value = context.get(name)
        if value and not is_url(value):
            context[name] = pathto(STATIC_DIR + '/' + value, resource=True)
    output = builder.templates.render(OPENSEARCH_XML, context)
    (static/OPENSEARCH_XML).write_text(output, encoding=context['encoding'],
                                       errors='xmlcharrefreplace')


def finalize_theme_stylesheet(app, static):
    """Run only the theme's stylesheet generator, not build-finished listeners."""
    if app.config.html_theme != 'furo':
        return False
    from furo import get_pygments_stylesheet, update_known_styles_state
    update_known_styles_state(app)
    css = get_pygments_stylesheet()
    has_dark_styles = bool(css) and all(marker in css for marker in _FURO_DARK_MARKERS)
    if not has_dark_styles:
        raise RuntimeError('Incomplete Furo light/dark stylesheet')
    (static/PYGMENTS_CSS).write_text(css, encoding=FILE_ENCODING)
    return True


def worker(repo, scratch, code, physical_file):
    """Run one actual-configuration Sphinx initialization in this (new) process.

    Prints the JSON receipt on stdout: the skipped physical paths under
    ``GeneratedStaticReport.PHYSICAL_PATHS_SKIPPED``, the ``WorkerReceipt``
    counts (all zero) and the Sphinx version, theme and configuration.

    :param repo: the repository root.
    :param scratch: the worker's owned scratch directory (inside *repo*).
    :param code: the language code to initialize.
    :param physical_file: the JSON list of physical paths, inside *scratch*.
    :raises RuntimeError: on an unverified Sphinx version, a scratch or input
        outside the expected scope, a Sphinx error status, or any document output.
    """
    from sphinx.application import Sphinx
    from sphinx.builders import html as html_module
    from sphinx.util import fileutil
    from sphinx import __version__
    if __version__ != VERIFIED_SPHINX_VERSION:
        raise RuntimeError(f'Native static API verified against Sphinx {VERIFIED_SPHINX_VERSION}, found {__version__}')
    worker_marker = scratch/WORKER_MARKER
    is_owned_scratch = (scratch.parent == repo and scratch.name.startswith(SCRATCH_PREFIX)
                        and not scratch.is_symlink() and worker_marker.is_file() and not worker_marker.is_symlink())
    if not is_owned_scratch:
        raise RuntimeError('Unexpected actual-static scratch scope')
    is_expected_input = physical_file.resolve() == scratch/PHYSICAL_FILENAME and language_codes([code])[-1] == code
    if not is_expected_input:
        raise RuntimeError('Unexpected actual-static scratch scope')
    physical=json.loads(physical_file.read_text())
    out=scratch/code; static=out/STATIC_DIR; doctrees=scratch/DOCTREES_DIRNAME/code
    install_audit(scratch)
    app=Sphinx(srcdir=str(project_layout(repo).source_dir),confdir=str(project_layout(repo).source_dir),outdir=str(out),
               doctreedir=str(doctrees),buildername=HTML_BUILDER_NAME,
               confoverrides={SphinxSetting.LANGUAGE.value:code,SphinxSetting.SHARED_ASSETS_ENABLED.value:False,
                              INTERSPHINX_MAPPING:{}},
               status=sys.stderr,warning=sys.stderr,freshenv=True,warningiserror=True,
               tags=[NATIVE_TAG],parallel=1)
    is_native_configuration = (Path(app.outdir).resolve() == out and not app.config.shared_assets_enabled
                               and app.config.language == code)
    if not is_native_configuration:
        raise RuntimeError('Unexpected native resource configuration')
    def forbidden(*args,**kwargs):
        raise RuntimeError('Document build forbidden in resource-only worker')
    app.build=forbidden
    app.builder.read=forbidden
    app.builder.write=forbidden
    app.connect(SphinxEvent.SOURCE_READ,forbidden)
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
    if any(out.rglob('*'+HTML_SUFFIX)) or any(doctrees.rglob('*.doctree')):
        raise RuntimeError('Unexpected document output')
    print(json.dumps({GeneratedStaticReport.PHYSICAL_PATHS_SKIPPED:sorted(skipped),WorkerReceipt.MANUAL_RST_READ:0,
                      WorkerReceipt.MANUAL_HTML_WRITTEN:0,WorkerReceipt.SPHINX_BUILD_CALLS:0,
                      'sphinx_version':__version__,'theme':app.config.html_theme,
                      'configuration':str(Path(app.confdir)/'conf.py'),
                      'html_use_opensearch':app.config.html_use_opensearch}))


def run_native(repo, code, codes, physical, scratch, config, *, owner):
    """Run the native worker for *code* in *scratch*; return its receipt.

    The worker inherits *owner*, the descriptor holding *scratch*'s owner
    lock (``common.scratch.OwnedScratch``): a worker orphaned by a killed
    caller keeps the folder until it exits, so no sweep removes it while the
    worker still writes there.

    The worker's configuration is *config* (resolved once by the caller)
    derived for the scratch root and *codes* with :data:`BUILD_LOCAL`: what
    ``launcher build --local`` resolves for that root.

    :raises ValueError: when the configuration is not an HTML build.
    :raises RuntimeError: when the worker fails or its receipt is unexpected.
    """
    (scratch/WORKER_MARKER).touch()
    config=config.derive(build_root=scratch,languages=codes,**BUILD_LOCAL)
    # derive sets the root, languages and policies; the builder is the caller's.
    if config.builder != HTML_BUILDER_NAME:
        raise ValueError('Unexpected build configuration')
    config.write_snapshots()
    path=scratch/PHYSICAL_FILENAME;path.write_text(json.dumps({n:str(p) for n,p in physical.items()}))
    argv=[sys.executable,'-m',WORKER_MODULE,WORKER_FLAG,str(scratch),code,str(path)]
    env=config.child_environment(code);env[_NO_BYTECODE_ENV]=ENV_FLAG_ON
    env[_PYTHONPATH] = os.pathsep.join(filter(None, (str(repo / 'tools'), env.get(_PYTHONPATH))))
    proc=subprocess.run(argv,cwd=repo,env=env,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                        pass_fds=(owner,))
    if proc.returncode:
        raise RuntimeError(f'Actual static worker failed for {code}:\n{proc.stdout}\n{proc.stderr}')
    if any(s in proc.stderr.lower() for s in IO_FAILURE_MARKERS):
        raise RuntimeError(f'Native resource generation warned of I/O failure:\n{proc.stderr}')
    result=json.loads(proc.stdout.strip().splitlines()[-1])
    counted = (WorkerReceipt.MANUAL_RST_READ, WorkerReceipt.MANUAL_HTML_WRITTEN, WorkerReceipt.SPHINX_BUILD_CALLS)
    if any(result.get(k)!=0 for k in counted):
        raise RuntimeError(f'Unexpected native worker receipt: {result}')
    return result


def cleanup(scratch):
    scratch.cleanup()


def prepare_actual(repo,languages,config,*,roots=None,runner=run_native,refresh=False,
                   shared_readonly=False, build_root=None):
    """Prepare resources for *languages* with each language's actual-configuration static files.

    :param repo: the repository root; *config* must be resolved for it.
    :param languages: the language codes to prepare (English first).
    :param config: the build configuration the caller resolved; gives each
        language's Sphinx values and, derived for the scratch root, the worker's.
    :param roots: package static roots; ``package_roots()`` when None.
    :param runner: runs the native worker (``run_native``'s arguments, with the scratch's owner
        descriptor as ``owner``, which every process writing the scratch must hold) and returns its receipt.
    :param refresh: regenerate even when the recorded cache key is still valid.
    :param shared_readonly: verify, never write, the shared resources.
    :param build_root: the managed build root; the default root when None.
    :returns: the ``prepare`` report, with ``generated_static`` keyed by language
        (``GeneratedStaticReport`` keys) and ``sphinx_build_calls`` 0.
    :raises RuntimeError: when the native worker fails or its receipt is unexpected.
    :raises ValueError: when *config* was resolved for another checkout (``WRONG_REPOSITORY``,
        before anything is read or written), on an invalid language code or an unsafe manifest.
    """
    repo=Path(repo).resolve()
    if config.project_root != repo:
        raise ValueError(f'{WRONG_REPOSITORY}: {config.project_root} is not {repo}')
    codes=language_codes(languages)
    root = managed_root(repo, build_root)
    roots=package_roots() if roots is None else roots
    values={c:config.sphinx_values(c) for c in codes}
    keys={c:input_key(repo,{k:v for k,v in values[c].items() if k!=SphinxSetting.LOCALE_DIRS},roots) for c in codes}
    def after(repo,root,code,physical):
        """Generate (or reuse) one language's static files; return its ``generated_static`` entry.

        :param repo: the repository root.
        :param root: the managed root.
        :param code: the language code.
        :param physical: the physical paths the worker must skip.
        :returns: a dict keyed by ``GeneratedStaticReport``; the worker receipt
            goes under ``WORKER`` without its skipped paths, whose count is
            ``PHYSICAL_PATHS_SKIPPED``.
        """
        out=root/code;previous=load_manifest(out/ACTUAL_MANIFEST)
        required=required_names(code,values[code]);key=keys[code]
        if not refresh and cache_valid(out,previous,key,required):
            return {GeneratedStaticReport.INITIALIZATIONS: 0, GeneratedStaticReport.GENERATED_WRITES: 0,
                    GeneratedStaticReport.FILES: len(previous[ActualManifestKey.FILES]),
                    GeneratedStaticReport.PHYSICAL_PATHS_SKIPPED: 0,
                    GeneratedStaticReport.REFERENCE: previous.get(ActualManifestKey.REFERENCE, {})}
        scratch=OwnedScratch(repo,SCRATCH_PREFIX)
        try:
            work=scratch.path.resolve()
            result=runner(repo,code,codes,physical,work,config,owner=scratch.owner)
            generated=generated_inventory(work/code/STATIC_DIR,physical,required,code)
            comparison=check_reference(repo,code,generated)
            writes=publish(out,generated,key,previous,comparison)
            skipped = result[GeneratedStaticReport.PHYSICAL_PATHS_SKIPPED]
            return {GeneratedStaticReport.INITIALIZATIONS: 1, GeneratedStaticReport.GENERATED_WRITES: writes,
                    GeneratedStaticReport.FILES: len(generated),
                    GeneratedStaticReport.PHYSICAL_PATHS_SKIPPED: len(skipped),
                    GeneratedStaticReport.REFERENCE: comparison,
                    GeneratedStaticReport.WORKER: {k: v for k, v in result.items()
                                                   if k != GeneratedStaticReport.PHYSICAL_PATHS_SKIPPED}}
        finally:
            cleanup(scratch)
    # The checkout is shared by every build root: a scratch is abandoned only when its owner lock is free.
    discard_abandoned_scratch(repo,SCRATCH_PREFIX)
    report=prepare(repo,codes,roots=roots,after_language=after,stable_layout=True,
                   shared_readonly=shared_readonly, build_root=root)
    report[PreparationReport.SPHINX_BUILD_CALLS]=0
    return report


def main():
    configure_process_logging()  # both modes; the --worker process before any Sphinx object
    repo=repository_of_tools()
    is_worker = len(sys.argv)>1 and sys.argv[1]==WORKER_FLAG
    if is_worker:
        _,_,scratch,code,physical=sys.argv
        worker(repo,Path(scratch).resolve(),code,Path(physical));return
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--languages',default=DEFAULT_ACTUAL_LANGUAGES)
    parser.add_argument('--refresh-generated',action='store_true')
    args=parser.parse_args()
    codes=language_codes(split_languages(args.languages))
    # Resolved once, as ``launcher build --local`` resolves the default managed root.
    config=MultiLanguageBuildConfig.from_environment(os.environ,repo,languages=codes,build_root=managed_root(repo),
                                                     **BUILD_LOCAL)
    with session(repo):
        print(json.dumps(prepare_actual(repo,codes,config,refresh=args.refresh_generated),indent=JSON_INDENT))

if __name__=='__main__': main()
