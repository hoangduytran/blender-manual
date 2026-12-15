#!/usr/bin/env python3
"""Independent physical resource preparation; no Sphinx document build.

Dedicated marked preview, never writes existing HTML or doctree trees.
Generated assets are deliberately not claimed ready for production here.
"""
from __future__ import annotations
import argparse
import fcntl
import json
import os
from pathlib import Path
from time import perf_counter
from shared_resources_preview import inventory, signature
from shared_generated_preview import language_codes, GENERATED
from shared_static_preview import collect, package_roots, validate_names, real_dir, reconcile, link_tree
from shared_unified_preview import sync_shared, load_manifest, save_manifest, image_links

ROOT = 'build-resource-preview-independent'
MARKER = '.resource-only-v1'
ACTUAL_MANIFEST = '.actual-static.json'
ACTUAL_GENERATED = GENERATED | {'pygments_dark.css', '_stemmer.js'}
STABLE_LAYOUT = '.stable-image-links-v1'


def managed_root(repo, requested=None):
    """Resolve an owned output directory directly under the checkout."""
    repo = Path(repo).resolve()
    root = repo / (ROOT if requested is None else Path(requested))
    if (root.parent != repo or root.name.startswith('.') or root.is_symlink()
            or root.name in {'manual', 'locale', 'build_files', 'tools', 'tests'}):
        raise ValueError(f'Invalid managed build root: {root}')
    marker = root / MARKER
    if root.exists() and (not root.is_dir() or not marker.is_file() or marker.is_symlink()):
        raise ValueError(f'Refusing unmarked managed build root: {root}')
    return root


def owned_generated(out):
    record = load_manifest(out/ACTUAL_MANIFEST)
    names = record.get('names', [])
    if not isinstance(names, list) or not all(isinstance(n, str) and n in ACTUAL_GENERATED for n in names):
        raise ValueError(f'Invalid generated ownership: {out}')
    for name in names:
        p = out/'_static'/name
        if p.is_symlink() or (p.exists() and not p.is_file()):
            raise ValueError(f'Unsafe generated asset: {p}')
    return set(names)


def override_inventory(repo, code, kind):
    """Support both historical locale image directory spellings, never merge collisions."""
    sources = {}
    for name in (('_images','images') if kind=='_images' else (kind,)):
        src = repo/'locale'/code/name
        if any(p.is_symlink() for p in (src,src.parent,src.parent.parent)):
            raise ValueError(f'Linked override root: {src}')
        incoming = inventory(src, flatten=False)
        if {n.casefold() for n in sources} & {n.casefold() for n in incoming}:
            raise ValueError(f'Conflicting override aliases: {src}')
        sources.update(incoming)
    return sources


def _verify_shared_files(directory, sources, manifest):
    if directory.is_symlink() or not directory.is_dir() or sources.keys() != manifest.keys():
        raise ValueError(f'English shared resource inventory is missing or out of date: {directory}')
    for name, source in sources.items():
        path = directory / name
        if (not path.is_file() or path.resolve() != path
                or [signature(source), signature(path)] != manifest[name]):
            raise ValueError(f'English shared resource is missing or out of date: {path}')
    return dict(files=len(manifest), copied=0, reused=len(manifest), removed=0)


def prepare(repo, languages, *, roots=None, after_language=None, stable_layout=False,
            shared_readonly=False, build_root=None):
    started = perf_counter()
    repo = Path(repo).resolve()
    root = managed_root(repo, build_root)
    codes = language_codes(languages)
    marker = root / MARKER
    if root.is_symlink() or (root.exists() and (not root.is_dir() or not marker.is_file() or marker.is_symlink())):
        raise ValueError(f'Refusing unmarked or linked resource root: {root}')
    if shared_readonly and not (root/'en/index.html').is_file():
        raise ValueError('Build English first to prepare the shared resources')
    for source in (repo/'manual', repo/'manual/images', repo/'build_files', repo/'build_files/theme'):
        if source.is_symlink():
            raise ValueError(f'Linked project source root: {source}')
    images = inventory(repo/'manual/images', flatten=True)
    if not images:
        raise ValueError('No source images')
    static = collect([*(package_roots() if roots is None else roots), repo/'build_files/theme'])
    if any(n.split('/')[0].casefold() in {g.casefold() for g in ACTUAL_GENERATED} for n in static):
        raise ValueError('Physical static source conflicts with generated ownership')
    sources = {'_images':images, '_static':static}
    overrides = {}
    # Validate ALL inventories before publishing; do not follow locale-root links.
    for code in codes:
        overrides[code] = {}
        for kind, common in sources.items():
            own = override_inventory(repo,code,kind)
            if kind=='_images' and any('/' in n for n in own):
                raise ValueError('Nested image override requires explicit mapping')
            if kind=='_static' and any(n.split('/')[0].casefold() in {g.casefold() for g in ACTUAL_GENERATED} or n.endswith(('.jinja','_t')) for n in own):
                raise ValueError('Generated/template override is not supported')
            validate_names({**common, **own})
            overrides[code][kind] = own
    if not root.exists():
        root.mkdir(); marker.touch()
    fd = os.open(root/'.lock', os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd,'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if root.is_symlink() or not marker.is_file() or marker.is_symlink():
            raise ValueError('Resource marker changed')
        layout = root / STABLE_LAYOUT
        if layout.is_symlink() or (layout.exists() and not layout.is_file()):
            raise ValueError('Invalid image layout marker')
        if stable_layout and not layout.exists():
            layout.touch()
        report = dict(languages=codes, producer='en', shared={}, per_language={},
                      manual_rst_read=0, manual_html_written=0, sphinx_invocations=0,
                      generated_static='deferred; actual-config generation not enabled')
        if not shared_readonly:
            real_dir(root/'shared')
        # English alone updates both canonical trees. Foreign consumers start afterwards.
        for kind, common in sources.items():
            manifest = root/('.'+kind[1:]+'.json')
            old = load_manifest(manifest)
            if shared_readonly:
                stats = _verify_shared_files(root/'shared'/kind, common, old)
            else:
                new, stats = sync_shared(root/'shared'/kind, common, old)
                save_manifest(manifest,old,new)
            report['shared'][kind] = stats
        for code in (codes[1:] if shared_readonly else codes):
            out = root/code
            real_dir(out)
            links = 0
            direct = []
            owned = owned_generated(out)
            for kind, common in sources.items():
                own = overrides[code][kind]
                dst = out/kind
                shared = root/'shared'/kind
                if code=='en':
                    # Common resources are addressed directly. Explicit EN overrides
                    # remain local links to the source, never links to shared.
                    real_dir(dst)
                    links += reconcile(dst, link_tree(shared, {}, own), preserve=owned if kind=='_static' else ())
                    direct.extend(kind+'/'+n for n in common if n not in own)
                elif kind=='_images':
                    # Stage 6 chooses persistent per-file links once, so adding
                    # the first override does not replace thousands of links.
                    if layout.is_file():
                        if dst.is_symlink(): dst.unlink(); links += 1
                        real_dir(dst)
                        links += reconcile(dst, {**{n:shared/n for n in common},**own})
                    else:
                        links += image_links(dst,shared,common,own)
                else:
                    real_dir(dst)
                    # Keep foreign static links stable too, including nested
                    # CSS/JS/font paths, after the Stage 6 one-time migration.
                    if layout.is_file():
                        tree={}
                        for name,source in {**{n:shared/n for n in common},**own}.items():
                            here=tree
                            parts=Path(name).parts
                            for part in parts[:-1]: here=here.setdefault(part,{})
                            here[parts[-1]]=source
                    else:
                        tree=link_tree(shared,common,own)
                    links += reconcile(dst, tree, preserve=owned)
            override_record = out / '.prepared-overrides.json'
            save_manifest(override_record, load_manifest(override_record), {
                kind: {name: str(path) for name, path in overrides[code][kind].items()}
                for kind in sources
            })
            path = out/'.direct-common.json'
            previous = load_manifest(path)
            save_manifest(path,previous,sorted(direct))
            report['per_language'][code] = dict(links_changed=links, shared_copies=0,
                direct_common=len(direct), overrides=sum(map(len,overrides[code].values())))
            if after_language is not None:
                if not isinstance(report['generated_static'], dict):
                    report['generated_static'] = {}
                report['generated_static'][code] = after_language(repo, root, code, static)
                report['sphinx_invocations'] += report['generated_static'][code]['initializations']
        report['seconds'] = round(perf_counter()-started,3)
        return report


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--languages',default='en,vi')
    args=parser.parse_args()
    repo=Path(__file__).resolve().parents[1]
    from shared_stage6_watch_preview import session
    with session(repo):
        print(json.dumps(prepare(repo,args.languages.replace(',',' ').split()),indent=2))

if __name__=='__main__': main()
