#!/usr/bin/env python3
"""Independent physical resource preparation; no Sphinx document build.

Dedicated marked preview, never writes existing HTML or doctree trees.
Generated assets are deliberately not claimed ready for production here.
"""
from __future__ import annotations
import argparse
import fcntl
from functools import cache
import importlib.util
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from resources.images import atomic_copy, inventory, signature
from resources.generated_assets import language_codes, GENERATED
from resources.static_assets import collect, package_roots, validate_names, real_dir, reconcile, link_tree
from resources.legacy_preparation import sync_shared, load_manifest, save_manifest, image_links
from common.build_config import project_layout

ROOT = 'build-resource-preview-independent'
MARKER = '.resource-only-v1'
ACTUAL_MANIFEST = '.actual-static.json'
ACTUAL_GENERATED = GENERATED | {'pygments_dark.css', '_stemmer.js'}


@cache
def native_stemmers():
    """Only treat stemmers shipped by this Sphinx installation as generated."""
    spec = importlib.util.find_spec('sphinx.search')
    if spec is None or spec.origin is None:
        return ()
    search_dir = Path(spec.origin).parent
    return tuple(sorted((search_dir / 'non-minified-js').glob('*-stemmer.js')))


def generated_names():
    return ACTUAL_GENERATED | {path.name for path in native_stemmers()}
STABLE_LAYOUT = '.stable-image-links-v1'


def managed_root(repo, requested=None):
    """Resolve an owned output directory inside the checkout.

    Production roots sit directly under the checkout (``build``). In Reduced
    Manual test mode the layout's default root may be nested (``build/tests``);
    any root must stay out of every source, catalogue and tool tree, and no
    directory on its path may be hidden or a symbolic link.
    """
    repo = Path(repo).resolve()
    layout = project_layout(repo)
    root = repo / (layout.default_build_root.relative_to(repo) if requested is None and layout.test_mode
                   else ROOT if requested is None else Path(requested))
    try:
        steps = root.relative_to(repo).parts
    except ValueError:
        steps = ()
    protected = {repo/'manual', repo/'locale', repo/'build_files', repo/'tools', repo/'tests',
                 layout.source_dir, layout.locale_root}
    chain = [repo.joinpath(*steps[:i]) for i in range(1, len(steps) + 1)]
    if (not steps or '..' in steps or (len(steps) > 1 and not layout.test_mode)
            or any(part.startswith('.') for part in steps) or any(p.is_symlink() for p in chain)
            or any(root == q or q.is_relative_to(root) or root.is_relative_to(q)
                   for q in protected if not (layout.test_mode and q == repo/'tests'))
            or (layout.test_mode and root == repo/'tests')):
        raise ValueError(f'Invalid managed build root: {root}')
    marker = root / MARKER
    if root.exists() and (not root.is_dir() or not marker.is_file() or marker.is_symlink()):
        raise ValueError(f'Refusing unmarked managed build root: {root}')
    return root


def owned_generated(out):
    record = load_manifest(out/ACTUAL_MANIFEST)
    names = record.get('names', [])
    allowed = generated_names()
    if not isinstance(names, list) or not all(isinstance(n, str) and n in allowed for n in names):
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
        src = project_layout(repo).locale_root/code/name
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


def refresh_shared_images(repo, root, codes, paths):
    """Publish a content-only edit to an existing shared image."""
    return _refresh_shared(repo, root, codes, paths, project_layout(repo).source_dir/'images', '_images')


def refresh_shared_static(repo, root, codes, paths):
    """Publish existing shared CSS or JavaScript without reconciling resource trees."""
    if any(path.suffix.lower() not in {'.css', '.js'} for path in paths):
        return None
    return _refresh_shared(repo, root, codes, paths, repo/'build_files'/'theme', '_static')


def _refresh_shared(repo, root, codes, paths, source_root, kind):
    # A changed inode or a stale destination takes the full reconciliation path.
    root = managed_root(repo, root)
    shared = root / 'shared' / kind
    if not paths or any(not source.is_relative_to(source_root) for source in paths):
        return None
    with os.fdopen(os.open(root / '.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        managed_root(repo, root)
        if shared.resolve() != shared or not shared.is_dir():
            return None
        manifest = root / ('.'+kind[1:]+'.json')
        try:
            old = load_manifest(manifest)
            if not isinstance(old, dict):
                return None
            updates = {}
            seen = set()
            for source in sorted(paths):
                name = source.name if kind == '_images' else source.relative_to(source_root).as_posix()
                if name in seen or source.resolve() != source or not source.is_file():
                    return None
                seen.add(name)
                destination = shared / name
                record = old.get(name)
                if (not isinstance(record, list) or len(record) != 2
                        or not all(isinstance(sig, list) and len(sig) == 5
                                   and all(type(value) is int for value in sig) for sig in record)
                        or destination.resolve() != destination or not destination.is_file()):
                    return None
                source_signature = signature(source)
                if source_signature[:2] != record[0][:2] or signature(destination) != record[1]:
                    return None
                if source_signature != record[0]:
                    updates[name] = source, destination, source_signature
            reload_languages = []
            for code in codes:
                out = root / code
                if out.is_symlink():
                    return None
                overrides = load_manifest(out / '.prepared-overrides.json')[kind]
                if not isinstance(overrides, dict):
                    return None
                if updates.keys() - overrides.keys():
                    reload_languages.append(code)
        except (OSError, ValueError, KeyError, TypeError):
            return None
        new = old.copy()
        if updates:
            # An interrupted copy may leave scratch data, but never an unowned
            # file in the published tree. The stale receipt forces reconciliation.
            with TemporaryDirectory(dir=root, prefix='.shared-publication-') as scratch:
                for name, (source, destination, source_signature) in updates.items():
                    atomic_copy(source, destination, scratch=Path(scratch))
                    if signature(source) != source_signature:
                        raise RuntimeError(f'Shared source changed during publication: {source}')
                    new[name] = [source_signature, signature(destination)]
            save_manifest(manifest, old, new)
    return {
        'producer': 'en', 'languages': list(codes), 'sphinx_build_calls': 0,
        'shared': {kind: {'files': len(old), 'copied': len(updates),
                          'reused': len(old) - len(updates), 'removed': 0}},
        'per_language': {}, 'reload_languages': reload_languages,
        'publication': 'existing-' + kind[1:],
    }


def prepare(repo, languages, *, roots=None, after_language=None, stable_layout=False,
            shared_readonly=False, build_root=None):
    started = perf_counter()
    repo = Path(repo).resolve()
    root = managed_root(repo, build_root)
    codes = language_codes(languages)
    marker = root / MARKER
    if root.is_symlink() or (root.exists() and (not root.is_dir() or not marker.is_file() or marker.is_symlink())):
        raise ValueError(f'Refusing unmarked or linked resource root: {root}')
    if shared_readonly and not marker.is_file():
        raise ValueError('Prepare the shared resources before rendering a translated language')
    source_dir = project_layout(repo).source_dir
    for source in (source_dir, source_dir/'images', repo/'build_files', repo/'build_files/theme'):
        if source.is_symlink():
            raise ValueError(f'Linked project source root: {source}')
    images = inventory(project_layout(repo).source_dir/'images', flatten=True)
    if not images:
        raise ValueError('No source images')
    static = collect([*(package_roots() if roots is None else roots), repo/'build_files/theme'])
    generated = {name.casefold() for name in generated_names()}
    if any(n.split('/')[0].casefold() in generated for n in static):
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
            if kind=='_static' and any(n.split('/')[0].casefold() in generated or n.endswith(('.jinja','_t')) for n in own):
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
            try:
                old = load_manifest(manifest)
            except (json.JSONDecodeError, UnicodeError):
                if shared_readonly:
                    raise
                old = {}
            if not isinstance(old, dict):
                if shared_readonly:
                    raise ValueError(f'Invalid shared resource manifest: {manifest}')
                old = {}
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
    repo=Path(__file__).resolve().parents[2]
    from livehtml.watcher import session
    with session(repo):
        print(json.dumps(prepare(repo,args.languages.replace(',',' ').split()),indent=2))

if __name__=='__main__': main()
