#!/usr/bin/env python3
"""Prepare only literal static assets in an isolated preview; never build HTML."""
from __future__ import annotations

import argparse
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import subprocess
from time import perf_counter

from resources.images import (BRANCH, LANG, atomic_copy, atomic_json,
                                      inventory, signature, set_link)
from common.build_config import project_layout

MARKER = '.static-preview-v1'
GENERATED = {'documentation_options.js', 'language_data.js', 'translations.js',
             'opensearch.xml', 'basic.css', 'copybutton.js', 'pygments.css',
             'base-stemmer.js', 'english-stemmer.js'}
PACKAGES = {'sphinx': 'themes/basic/static',
            'sphinx_basic_ng': 'theme/basic-ng/static',
            'furo': 'theme/furo/static', 'sphinx_copybutton': '_static'}


def package_roots():
    result = []
    for name, rel in PACKAGES.items():
        spec = importlib.util.find_spec(name)
        if spec is None or not spec.origin:
            raise ValueError(f'Missing package: {name}')
        result.append(Path(spec.origin).resolve().parent / rel)
    return result


def collect(roots):
    result = {}
    folded = {}
    for root in roots:
        if not root.is_dir():
            raise ValueError(f'Missing static source: {root}')
        for name, source in inventory(root, flatten=False).items():
            if name in GENERATED or name.endswith(('.jinja', '_t')):
                continue
            if name.casefold() in folded:
                raise ValueError(f'Ambiguous static path: {name} ({folded[name.casefold()]})')
            folded[name.casefold()] = name
            result[name] = source
    return result


def validate_names(files):
    seen = {}
    for name in files:
        p = Path(name)
        if p.is_absolute() or '..' in p.parts or not p.parts:
            raise ValueError(f'Invalid asset path: {name}')
        for parent in [p, *p.parents]:
            key = parent.as_posix().casefold()
            if key in seen and seen[key] != parent:
                raise ValueError(f'Case collision: {parent}')
            seen[key] = parent
        if any(parent.as_posix() in files for parent in p.parents):
            raise ValueError(f'File/directory collision: {name}')


def real_dir(path):
    if path.is_symlink() or (path.exists() and not path.is_dir()):
        raise ValueError(f'Expected real directory: {path}')
    path.mkdir(exist_ok=True)


def reconcile(dst, desired, *, preserve=()):
    """Only modify links in our marked preview; never follow a directory link."""
    if set(desired) & set(preserve):
        raise ValueError("A generated file cannot also be a shared link")
    changed = 0
    for child in dst.iterdir():
        if child.name in preserve:
            continue
        if child.name not in desired:
            if child.is_symlink():
                child.unlink(); changed += 1
            elif child.is_dir():
                changed += reconcile(child, {})
                child.rmdir()
            else:
                raise ValueError(f'Unexpected real output file: {child}')
    for name, source in desired.items():
        target = dst / name
        if isinstance(source, dict):
            if target.is_symlink():
                target.unlink(); changed += 1
            real_dir(target)
            changed += reconcile(target, source)
        else:
            if target.is_dir() and not target.is_symlink():
                changed += reconcile(target, {})
                target.rmdir()
            elif target.exists() and not target.is_symlink():
                raise ValueError(f'Unexpected real output file: {target}')
            changed += set_link(target, source)
    return changed


def link_tree(shared, sources, overrides):
    """Collapse a complete shared subtree into one link when no override intersects it."""
    def walk(prefix):
        names = set(sources) | set(overrides)
        children = {Path(n).parts[len(prefix)] for n in names
                    if Path(n).parts[:len(prefix)] == prefix and len(Path(n).parts) > len(prefix)}
        out = {}
        for child in sorted(children):
            parts = (*prefix, child)
            name = '/'.join(parts)
            if name in overrides:
                out[child] = overrides[name]
            elif name in sources:
                out[child] = shared / name
            elif not any(n.startswith(name + '/') for n in overrides):
                out[child] = shared / name
            else:
                out[child] = walk(parts)
        return out
    return walk(())


def prepare(repo, root, languages, roots=None):
    start = perf_counter()
    repo = repo.resolve()
    if root.parent.resolve() != repo or root.name != 'build-resource-preview-static' or root.is_symlink():
        raise ValueError('Only the dedicated static preview root is allowed')
    root = root.resolve()
    if root.exists() and (not root.is_dir() or (any(root.iterdir()) and not (root / MARKER).is_file())):
        raise ValueError('Unmarked output directory')
    languages = list(dict.fromkeys(['en', *languages]))
    if any(not LANG.fullmatch(c) or c.casefold() == 'shared' for c in languages) or len({c.casefold() for c in languages}) != len(languages):
        raise ValueError('Invalid language codes')
    sources = collect([*(package_roots() if roots is None else roots), repo / 'build_files/theme'])
    locale_root = project_layout(repo).locale_root
    own = {c: inventory(locale_root / c / '_static', flatten=False) for c in languages}
    for files in own.values():
        if any(n in GENERATED or n.endswith(('.jinja', '_t')) for n in files):
            raise ValueError('Generated/template override needs separate policy')
        validate_names({**sources, **files})
    validate_names(sources)
    real_dir(root)
    (root / MARKER).touch(exist_ok=True)
    with (root / '.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        real_dir(root / 'shared')
        shared = root / 'shared/_static'
        real_dir(shared)
        manifest = root / '.static.json'
        if manifest.is_symlink():
            raise ValueError('Linked manifest')
        old = json.loads(manifest.read_text()) if manifest.exists() else {}
        validate_names(old)
        copied = reused = removed = links = 0
        # Remove only previously managed files; reject linked ancestors.
        def target_for(name, create=False):
            target = shared / name
            current = shared
            for part in target.parent.relative_to(shared).parts:
                current = current / part
                if current.is_symlink() or (current.exists() and not current.is_dir()):
                    raise ValueError(f'Unsafe shared parent: {current}')
                if create:
                    current.mkdir(exist_ok=True)
            return target
        for name in old.keys() - sources.keys():
            target_for(name).unlink(missing_ok=True); removed += 1
        new = {}
        for name, src in sources.items():
            target = target_for(name, True)
            sig = signature(src)
            if target.is_file() and not target.is_symlink() and old.get(name) == [sig, signature(target)]:
                reused += 1
            else:
                atomic_copy(src, target); copied += 1
            new[name] = [sig, signature(target)]
        # Prune empty shared directories so stale names are not exposed by directory links.
        for d in sorted(shared.rglob('*'), key=lambda p: len(p.parts), reverse=True):
            if d.is_dir() and not d.is_symlink() and not any(d.iterdir()):
                d.rmdir()
        if new != old or not manifest.exists():
            atomic_json(manifest, new)
        for code in languages:
            real_dir(root / code)
            dst = root / code / '_static'
            real_dir(dst)
            links += reconcile(dst, link_tree(shared, sources, own[code]))
    return dict(static_files=len(sources), copied=copied, reused=reused, removed=removed,
                links_changed=links, overrides={c: len(v) for c,v in own.items()},
                generated_deferred=sorted(GENERATED), rst_read=0, html_written=0,
                seconds=round(perf_counter()-start, 3))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--languages', default='en,vi')
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    branch = subprocess.check_output(['git','-C',str(repo),'branch','--show-current'], text=True).strip()
    if branch != BRANCH:
        parser.error(f'Expected {BRANCH}, found {branch}')
    try:
        print(json.dumps(prepare(repo, repo/'build-resource-preview-static', args.languages.replace(',', ' ').split()), indent=2))
    except (OSError, ValueError) as exc:
        parser.exit(1, f'Static preview failed: {exc}\n')


if __name__ == '__main__':
    main()
