#!/usr/bin/env python3
"""Stage 5A: actual Manual native/guarded comparison, isolated build roots.

Run only on the feature branch. Native reference output is retained for audit;
never use fixture-generated static files as actual Manual resources.
"""
from __future__ import annotations

import argparse
import json
from time import perf_counter

from common.build_commands import SphinxOption, option_value
from common.build_config import SphinxSetting, project_layout
from common.constants import DEFAULT_LANGUAGE, FILE_ENCODING, HTML_BUILDER_NAME, HTML_SUFFIX, SHARED_ASSETS_DIRNAME
from common.launcher_command import LauncherCommand
from resources.direct_urls import URLs, direct_url
from resources.generated_assets import is_marked_dir, language_codes, validate_language
from resources.images import (
    BRANCH, atomic_copy, atomic_json, current_branch, is_unsafe_file_entry, repository_of_tools, set_link,
)
from resources.resource_names import (
    DIRECT_COMMON_FILENAME, DIRECT_EXPECTED_FILENAME, DIRECT_FIXTURE_FILENAME, DOCUMENTATION_OPTIONS_JS,
    IMAGES_DIR, JSON_INDENT, RESOURCE_KINDS, STATIC_DIR, resource_key, split_languages,
)
from resources.static_assets import THEME_STATIC_SOURCE, collect, package_roots
from resources.sphinx_guard import digest
from resources.legacy_sphinx_hook import RECEIPT, GuardCount

ROOTS = ('build-resource-stage5-native', 'build-resource-stage5-managed')
MARKER = '.stage5-manual-v1'
STAGE5_REPORT_FILENAME = 'stage5-report.json'
DEFAULT_ACCEPTANCE_LANGUAGES = 'vi,en'
NATIVE_TAG = 'shared_stage5_native'
GUARDED_TAG = 'shared_stage5'
# The legacy shared-assets extension stays off in both builds.
_LEGACY_SHARING_OFF = option_value(SphinxSetting.SHARED_ASSETS_ENABLED, 0)


def marked_root(repo, name):
    if name not in ROOTS:
        raise ValueError('Not a Stage 5 build root')
    root = repo / name
    if root.is_symlink() or (root.exists() and not is_marked_dir(root, MARKER)):
        raise ValueError(f'Refusing unmarked or linked root: {root}')
    if not root.exists():
        root.mkdir(); (root/MARKER).touch()
    return root


def inventory(root):
    if root.is_symlink():
        raise ValueError(f'Native output must be real: {root}')
    result = {}
    for p in root.rglob('*'):
        if p.is_symlink():
            raise ValueError(f'Unexpected native link: {p}')
        if p.is_file():
            result[p.relative_to(root).as_posix()] = p
    return result


def put(src, dst):
    if is_unsafe_file_entry(dst):
        raise ValueError(f'Unsafe real destination: {dst}')
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.is_file() and digest(src) == digest(dst):
        return 0
    atomic_copy(src, dst)
    return 1


def prepare_language(native, managed, code, physical, *, overrides=None):
    """Only EN publishes canonical assets; VI links matching EN output.

    Overrides are deliberately rejected in this first actual-config comparison:
    the native baseline must be equivalent, and no fixture writes may reach
    locale source files. Override integration is a separate acceptance gate.
    """
    if overrides:
        raise ValueError('Stage 5A comparison requires no locale asset overrides')
    src = native/code; out = managed/code; shared = managed/SHARED_ASSETS_DIRNAME
    is_producer = code == DEFAULT_LANGUAGE
    for d in (out, shared, out/STATIC_DIR, out/IMAGES_DIR):
        if d.is_symlink():
            raise ValueError(f'Unexpected directory link: {d}')
        d.mkdir(parents=True, exist_ok=True)
    common = set(); expected = {}; counts = dict(shared_copies=0, local_copies=0, links_changed=0)
    for kind in RESOURCE_KINDS:
        for name, source in sorted(inventory(src/kind).items()):
            rel = resource_key(kind, name); canonical = shared/rel; target = out/rel
            checksum = digest(source); expected[rel] = checksum
            shareable = kind == IMAGES_DIR or name in physical
            if shareable and is_producer:
                counts['shared_copies'] += put(source, canonical)
            is_identical_shared = shareable and canonical.is_file() and digest(canonical) == checksum
            if is_identical_shared:
                common.add(rel)
                if not is_producer:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    if target.exists() and not target.is_symlink():
                        raise ValueError(f'Refusing to replace real file with link: {target}')
                    counts['links_changed'] += set_link(target, canonical)
                elif target.exists() or target.is_symlink():
                    raise ValueError(f'Unexpected English common output: {target}')
            else:
                if target.is_symlink():
                    raise ValueError(f'Asset ownership changed; use a fresh Stage 5 root: {target}')
                counts['local_copies'] += put(source, target)
    # The existing Stage 4D extension reads these exact manifests.
    (out/DIRECT_FIXTURE_FILENAME).touch()
    atomic_json(out/DIRECT_COMMON_FILENAME, sorted(common))
    atomic_json(out/DIRECT_EXPECTED_FILENAME, expected)
    validate_language(out/STATIC_DIR/DOCUMENTATION_OPTIONS_JS, code)
    return counts, common, expected


def snapshot(root):
    return {p.relative_to(root).as_posix(): (digest(p), p.stat().st_mtime_ns, p.stat().st_ino)
            for p in root.rglob('*') if p.is_file()}


def verify(native, managed, code, common, expected):
    src = native/code; out = managed/code
    is_producer = code == DEFAULT_LANGUAGE
    for rel, checksum in expected.items():
        target = managed/SHARED_ASSETS_DIRNAME/rel if is_producer and rel in common else out/rel
        if not target.is_file() or digest(target)!=checksum:
            raise RuntimeError(f'Asset changed or missing: {target}')
    pages = urls = 0
    for page in src.rglob('*' + HTML_SUFFIX):
        rel = page.relative_to(src).as_posix(); actual = out/rel
        if not actual.is_file():
            raise RuntimeError(f'Missing guarded page: {actual}')
        a=URLs(); a.feed(actual.read_text(encoding=FILE_ENCODING))
        b=URLs(); b.feed(page.read_text(encoding=FILE_ENCODING))
        wanted=[direct_url(x,rel,common) if is_producer else x for x in b.paths]
        if sorted(a.paths)!=sorted(wanted):
            raise RuntimeError(f'URL mismatch {code}/{rel}: {a.paths!r} != {wanted!r}')
        for url in a.paths:
            if not (actual.parent/url).is_file():
                raise RuntimeError(f'Broken resource URL: {actual}: {url}')
        pages+=1; urls+=len(a.paths)
    if not pages:
        raise RuntimeError('No actual HTML pages verified')
    has_resource_link = any(p.is_symlink() for kind in RESOURCE_KINDS for p in (out/kind).rglob('*'))
    if is_producer and has_resource_link:
        raise RuntimeError('English resource symlink found')
    validate_language(out/STATIC_DIR/DOCUMENTATION_OPTIONS_JS, code)
    return dict(pages=pages, urls=urls)


def ordered_build(codes, build):
    for code in language_codes(codes):
        build(code)


def run(repo, languages):
    import launcher
    from common import build_commands as commands
    codes=language_codes(split_languages(languages) if isinstance(languages,str) else languages)
    branch=current_branch(repo)
    if branch != BRANCH:
        raise ValueError(f'Expected {BRANCH}, found {branch}')
    for code in codes:
        for kind in RESOURCE_KINDS:
            if any(p.is_file() or p.is_symlink() for p in (project_layout(repo).locale_root/code/kind).rglob('*')):
                raise ValueError(f'Override present: {code}/{kind}; Stage 5A baseline comparison cannot use it yet')
    native,managed=(marked_root(repo,n) for n in ROOTS)
    # Fresh output is mandatory: native builds must not write through old links.
    # Keep prior runs for diagnosis rather than deleting anything automatically.
    for root in (native,managed):
        if any(p.name != MARKER for p in root.iterdir()):
            raise ValueError(f'Nonempty Stage 5 root: {root}; archive it before another full comparison')
    physical=collect([*package_roots(),repo.joinpath(*THEME_STATIC_SOURCE)])
    def configuration(root):
        args=launcher._parse([LauncherCommand.BUILD.value,'--langs',','.join(codes),'--build-root',str(root)])
        config=launcher.resolve(args)
        if config.build_root.resolve()!=root or config.builder!=HTML_BUILDER_NAME:
            raise ValueError('Unexpected build root or non-html builder')
        launcher.announce(config,write=True)
        return config
    ncfg=configuration(native); mcfg=configuration(managed)
    def build(config,code,guarded):
        env=commands.child_environment(config,code)
        if config.for_language(code).is_translated:
            launcher.run(commands.smart_mo_argv(config,code),env)
        argv=commands.sphinx_build_argv(config,code,tags=(GUARDED_TAG,) if guarded else (NATIVE_TAG,))
        argv.extend([SphinxOption.DEFINE,_LEGACY_SHARING_OFF])
        launcher.run(argv,env)
    report={'producer':DEFAULT_LANGUAGE,'languages':codes,'results':{}}
    start=perf_counter(); shared_before=None
    def compare(code):
        nonlocal shared_before
        print(f'=== Stage 5 actual Manual: {code} ===',flush=True)
        build(ncfg,code,False)
        counts,common,expected=prepare_language(native,managed,code,physical)
        current=snapshot(managed/SHARED_ASSETS_DIRNAME)
        if shared_before is not None and current!=shared_before:
            raise RuntimeError('Foreign preparation changed canonical resources')
        shared_before=current
        build(mcfg,code,True)
        if snapshot(managed/SHARED_ASSETS_DIRNAME)!=shared_before:
            raise RuntimeError('Guarded build changed canonical resources')
        receipt = json.loads((managed/code/RECEIPT).read_text(encoding=FILE_ENCODING))
        if not all(receipt.get(k,0)>0 for k in GuardCount):
            raise RuntimeError(f'Guard receipt missing or invalid: {code}')
        counts.update(receipt)
        counts.update(verify(native,managed,code,common,expected))
        report['results'][code]=counts
    ordered_build(codes,compare)
    report['seconds']=round(perf_counter()-start,3)
    atomic_json(managed/STAGE5_REPORT_FILENAME,report)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--languages',default=DEFAULT_ACCEPTANCE_LANGUAGES)
    args=parser.parse_args()
    print(json.dumps(run(repository_of_tools(),args.languages),indent=JSON_INDENT))

if __name__=='__main__': main()
