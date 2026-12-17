"""Inventory a managed build root, or compare two inventories, without following links.

Inventory: ``cache_inventory.py ROOT`` prints identities (inode, size, mtime)
for every entry, link targets for symlinks, and SHA-256 for translation-cache
state. Comparison: ``cache_inventory.py --compare A.json B.json`` prints
counts of preserved, modified, created and removed entries by category, plus
the modified and created paths.
"""

from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import stat
import sys


def cleanup():
    """Reads only; nothing to remove."""


def category(path: str, row: dict) -> str:
    if row.get('target') is not None:
        return 'symlink'
    name = path.rsplit('/', 1)[-1]
    if row.get('dir'):
        return 'directory'
    if path.startswith('.doctrees/') and name == 'environment.pickle':
        return 'Sphinx environment'
    for suffix, label in (('.doctree', 'doctree'), ('.mo', 'MO shard'), ('.html', 'HTML page'),
                          ('searchindex.js', 'native search index'), ('searchindex.pkl.gz', 'Find index'),
                          ('repeatable.po', 'REPEAT PO'), ('repeatable.pkl.gz', 'REPEAT pickle')):
        if name.endswith(suffix):
            return label
    if path.startswith('.translation_cache/'):
        return 'translation cache state'
    if path.startswith('shared/'):
        return 'shared file'
    return 'other file'


def inventory(root: Path) -> dict:
    entries = {}
    for directory, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            path = Path(directory, name)
            relative = path.relative_to(root).as_posix()
            info = path.lstat()
            row = {'inode': info.st_ino, 'size': info.st_size, 'mtime_ns': info.st_mtime_ns}
            if stat.S_ISLNK(info.st_mode):
                row['target'] = os.readlink(path)
            elif stat.S_ISDIR(info.st_mode):
                row = {'dir': True}
            elif '.translation_cache' in path.parts:
                with path.open('rb') as stream:
                    row['sha256'] = hashlib.file_digest(stream, 'sha256').hexdigest()
            entries[relative] = row
    return entries


def compare(before: dict, after: dict) -> dict:
    counts = Counter()
    modified, created, removed = [], [], []
    for path in sorted(before.keys() | after.keys()):
        old, new = before.get(path), after.get(path)
        kind = category(path, new or old)
        if old is None:
            counts[f'{kind} created'] += 1
            created.append(path)
        elif new is None:
            counts[f'{kind} removed'] += 1
            removed.append(path)
        elif old == new:
            counts[f'{kind} preserved'] += 1
        else:
            counts[f'{kind} modified'] += 1
            modified.append(path)
    return {'counts': dict(sorted(counts.items())), 'modified': modified, 'created': created,
            'removed': removed}


def main(argv: list[str]) -> int:
    try:
        if argv[1] == '--compare':
            result = compare(json.loads(Path(argv[2]).read_text()), json.loads(Path(argv[3]).read_text()))
        else:
            root = Path(argv[1])
            if not root.is_dir() or root.is_symlink():
                raise SystemExit(f'Expected a real build root: {root}')
            result = inventory(root)
        json.dump(result, sys.stdout, sort_keys=True, indent=None if argv[1] != '--compare' else 1)
        print()
        return 0
    finally:
        cleanup()


if __name__ == '__main__':
    sys.exit(main(sys.argv))
