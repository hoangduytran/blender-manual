#!/usr/bin/env python3
"""Stage 5A: actual Manual native/guarded comparison, isolated build roots.

Run only on the feature branch. Native reference output is retained for audit;
never use fixture-generated static files as actual Manual resources.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter

from resources.direct_urls import URLs, direct_url
from resources.generated_assets import language_codes, validate_language
from resources.images import BRANCH, atomic_copy, atomic_json, set_link
from resources.static_assets import collect, package_roots
from resources.sphinx_guard import digest
from resources.legacy_sphinx_hook import RECEIPT
from common.build_config import project_layout

ROOTS = ('build-resource-stage5-native', 'build-resource-stage5-managed')
MARKER = '.stage5-manual-v1'


def marked_root(repo, name):
    if name not in ROOTS:
        raise ValueError('Not a Stage 5 build root')
    root = repo / name
    if root.is_symlink() or (root.exists() and (not root.is_dir() or not (root/MARKER).is_file() or (root/MARKER).is_symlink())):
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
    if dst.is_symlink() or (dst.exists() and not dst.is_file()):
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
    src = native/code; out = managed/code; shared = managed/'shared'
    for d in (out, shared, out/'_static', out/'_images'):
        if d.is_symlink():
            raise ValueError(f'Unexpected directory link: {d}')
        d.mkdir(parents=True, exist_ok=True)
    common = set(); expected = {}; counts = dict(shared_copies=0, local_copies=0, links_changed=0)
    for kind in ('_images','_static'):
        for name, source in sorted(inventory(src/kind).items()):
            rel = kind+'/'+name; canonical = shared/rel; target = out/rel
            checksum = digest(source); expected[rel] = checksum
            shareable = kind == '_images' or name in physical
            if shareable and code == 'en':
                counts['shared_copies'] += put(source, canonical)
            if shareable and canonical.is_file() and digest(canonical) == checksum:
                common.add(rel)
                if code != 'en':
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
    (out/'.direct-fixture').touch()
    atomic_json(out/'.direct-common.json', sorted(common))
    atomic_json(out/'.direct-expected.json', expected)
    validate_language(out/'_static/documentation_options.js', code)
    return counts, common, expected


def snapshot(root):
    return {p.relative_to(root).as_posix(): (digest(p), p.stat().st_mtime_ns, p.stat().st_ino)
            for p in root.rglob('*') if p.is_file()}


def verify(native, managed, code, common, expected):
    src = native/code; out = managed/code
    for rel, checksum in expected.items():
        target = managed/'shared'/rel if code=='en' and rel in common else out/rel
        if not target.is_file() or digest(target)!=checksum:
            raise RuntimeError(f'Asset changed or missing: {target}')
    pages = urls = 0
    for page in src.rglob('*.html'):
        rel = page.relative_to(src).as_posix(); actual = out/rel
        if not actual.is_file():
            raise RuntimeError(f'Missing guarded page: {actual}')
        a=URLs(); a.feed(actual.read_text(encoding='utf-8'))
        b=URLs(); b.feed(page.read_text(encoding='utf-8'))
        wanted=[direct_url(x,rel,common) if code=='en' else x for x in b.paths]
        if sorted(a.paths)!=sorted(wanted):
            raise RuntimeError(f'URL mismatch {code}/{rel}: {a.paths!r} != {wanted!r}')
        for url in a.paths:
            if not (actual.parent/url).is_file():
                raise RuntimeError(f'Broken resource URL: {actual}: {url}')
        pages+=1; urls+=len(a.paths)
    if not pages:
        raise RuntimeError('No actual HTML pages verified')
    if code=='en' and any(p.is_symlink() for kind in ('_images','_static') for p in (out/kind).rglob('*')):
        raise RuntimeError('English resource symlink found')
    validate_language(out/'_static/documentation_options.js', code)
    return dict(pages=pages, urls=urls)


def ordered_build(codes, build):
    for code in language_codes(codes):
        build(code)


def run(repo, languages):
    import launcher
    from common import build_commands as commands
    codes=language_codes(languages.replace(',', ' ').split() if isinstance(languages,str) else languages)
    branch=subprocess.check_output(['git','-C',str(repo),'branch','--show-current'],text=True).strip()
    if branch != BRANCH:
        raise ValueError(f'Expected {BRANCH}, found {branch}')
    for code in codes:
        for kind in ('_images','_static'):
            if any(p.is_file() or p.is_symlink() for p in (project_layout(repo).locale_root/code/kind).rglob('*')):
                raise ValueError(f'Override present: {code}/{kind}; Stage 5A baseline comparison cannot use it yet')
    native,managed=(marked_root(repo,n) for n in ROOTS)
    # Fresh output is mandatory: native builds must not write through old links.
    # Keep prior runs for diagnosis rather than deleting anything automatically.
    for root in (native,managed):
        if any(p.name != MARKER for p in root.iterdir()):
            raise ValueError(f'Nonempty Stage 5 root: {root}; archive it before another full comparison')
    physical=collect([*package_roots(),repo/'build_files/theme'])
    def configuration(root):
        args=launcher._parse(['build','--langs',','.join(codes),'--build-root',str(root)])
        config=launcher.resolve(args)
        if config.build_root.resolve()!=root or config.builder!='html':
            raise ValueError('Unexpected build root or non-html builder')
        launcher.announce(config,write=True)
        return config
    ncfg=configuration(native); mcfg=configuration(managed)
    def build(config,code,guarded):
        env=commands.child_environment(config,code)
        if config.for_language(code).is_translated:
            launcher.run(commands.smart_mo_argv(config,code),env)
        argv=commands.sphinx_build_argv(config,code,tags=('shared_stage5',) if guarded else ('shared_stage5_native',))
        argv.extend(['-D','shared_assets_enabled=0'])
        launcher.run(argv,env)
    report={'producer':'en','languages':codes,'results':{}}
    start=perf_counter(); shared_before=None
    def compare(code):
        nonlocal shared_before
        print(f'=== Stage 5 actual Manual: {code} ===',flush=True)
        build(ncfg,code,False)
        counts,common,expected=prepare_language(native,managed,code,physical)
        current=snapshot(managed/'shared')
        if shared_before is not None and current!=shared_before:
            raise RuntimeError('Foreign preparation changed canonical resources')
        shared_before=current
        build(mcfg,code,True)
        if snapshot(managed/'shared')!=shared_before:
            raise RuntimeError('Guarded build changed canonical resources')
        receipt = json.loads((managed/code/RECEIPT).read_text(encoding='utf-8'))
        if not all(receipt.get(k,0)>0 for k in ('image_guard_calls','static_guard_calls')):
            raise RuntimeError(f'Guard receipt missing or invalid: {code}')
        counts.update(receipt)
        counts.update(verify(native,managed,code,common,expected))
        report['results'][code]=counts
    ordered_build(codes,compare)
    report['seconds']=round(perf_counter()-start,3)
    atomic_json(managed/'stage5-report.json',report)
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--languages',default='vi,en')
    args=parser.parse_args()
    print(json.dumps(run(Path(__file__).resolve().parents[2],args.languages),indent=2))

if __name__=='__main__': main()
