#!/usr/bin/env python3
"""Stage-1 image resource preparation. No Sphinx, no RST or HTML processing.

Only writes to a dedicated, marked preview root. Not a production builder.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from time import perf_counter
from common.build_config import project_layout
from common.constants import DEFAULT_LANGUAGE, FILE_ENCODING, SHARED_ASSETS_DIRNAME
from common.durability import sync_directory, sync_fd
from resources.resource_names import (
    DEFAULT_FIXTURE_LANGUAGES, IMAGES_DIR, JSON_INDENT, LOCK_FILENAME, MANUAL_IMAGES_DIR, shared_manifest_filename, split_languages,
)

MARKER = '.shared-resource-preview-v1'
BRANCH = 'feature/new_make_for_foreign_languages'
LANG = re.compile(r'[a-zA-Z0-9][a-zA-Z0-9_-]*\Z')
PREVIEW_ROOT_PREFIX = 'build-resource-preview'
_GIT_CURRENT_BRANCH = ('branch', '--show-current')
_STAGING_LINK_NAME = 'link'
_STAGING_LINK_PREFIX = '.link-'


def current_branch(repo: Path) -> str:
    """The checked-out branch of *repo* (empty when HEAD is detached)."""
    return subprocess.check_output(['git', '-C', str(repo), *_GIT_CURRENT_BRANCH], text=True).strip()


def is_unsafe_file_entry(path: Path) -> bool:
    """A link, or an existing entry that is not a regular file."""
    return path.is_symlink() or (path.exists() and not path.is_file())


def is_hidden_relative(path: Path, root: Path) -> bool:
    """True when any component of *path* below *root* starts with a dot."""
    return any(part.startswith('.') for part in path.relative_to(root).parts)


_REPOSITORY_DEPTH = 2                  # tools/resources/<module>.py -> the checkout


def repository_of_tools() -> Path:
    """The checkout that holds this tool tree."""
    return Path(__file__).resolve().parents[_REPOSITORY_DEPTH]


def is_valid_language_code(code: str) -> bool:
    """A syntactically valid code that is not the reserved shared directory name."""
    return bool(LANG.fullmatch(code)) and code.casefold() != SHARED_ASSETS_DIRNAME


def is_marked_or_empty_dir(root: Path, marker: str) -> bool:
    """An existing output root may be reused only if it is a directory that is empty or marked."""
    return root.is_dir() and (not any(root.iterdir()) or (root / marker).is_file())


def inventory(root: Path, *, flatten: bool) -> dict[str, Path]:
    result = {}
    folded = {}
    if not root.is_dir():
        return result
    for path in sorted(root.rglob('*')):
        if is_hidden_relative(path, root):
            continue
        if path.is_symlink():
            raise ValueError(f'Source symlink requires explicit review: {path}')
        if not path.is_file():
            continue
        rel = path.name if flatten else path.relative_to(root).as_posix()
        key = rel.casefold()
        if key in folded:
            raise ValueError(f'Ambiguous asset name: {folded[key]} and {path}')
        folded[key] = path
        result[rel] = path
    return result


def signature(path: Path) -> list[int]:
    s = path.stat()
    return [s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns]


def atomic_copy(src: Path, dst: Path, *, scratch: Path | None = None) -> None:
    """Copy *src* to *dst* atomically, its data durable before the rename.

    A copy is reused later by its signature alone (``.images.json``), so its
    bytes must be on storage before the name points at them. The caller
    syncs the directory once for a whole copy pass, before its manifest
    (:func:`prepare`).
    """
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=dst.parent if scratch is None else scratch, delete=False) as f:
        tmp = Path(f.name)
    try:
        shutil.copy2(src, tmp)
        fd = os.open(tmp, os.O_RDONLY)
        try:
            sync_fd(fd)
        finally:
            os.close(fd)
        os.replace(tmp, dst)
    finally:
        tmp.unlink(missing_ok=True)


def atomic_json(dst: Path, value: dict) -> None:
    """Write a manifest atomically and durably: the English renderer and later runs trust it."""
    with tempfile.NamedTemporaryFile(mode='w', encoding=FILE_ENCODING, dir=dst.parent, delete=False) as f:
        tmp = Path(f.name)
        json.dump(value, f, sort_keys=True, indent=JSON_INDENT)
        f.flush()
        sync_fd(f.fileno())
    try:
        os.replace(tmp, dst)
        sync_directory(dst.parent)
    finally:
        tmp.unlink(missing_ok=True)


def remove_owned(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink()
    elif path.is_dir():
        shutil.rmtree(path)


def link_matches(dst: Path, src: Path) -> bool:
    return dst.is_symlink() and os.readlink(dst) == os.path.relpath(src, dst.parent)


def set_link(dst: Path, src: Path) -> int:
    if link_matches(dst, src):
        return 0
    # A replacement link is published atomically (no unlink/create gap for
    # the HTTP server). Never write through an existing symlink.
    if dst.is_symlink():
        with tempfile.TemporaryDirectory(prefix=_STAGING_LINK_PREFIX, dir=dst.parent) as tmp:
            # Link text is relative to the FINAL directory, not staging.
            link = Path(tmp) / _STAGING_LINK_NAME
            link.symlink_to(os.path.relpath(src, dst.parent), target_is_directory=src.is_dir())
            os.replace(link, dst)
    else:
        remove_owned(dst)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.symlink_to(os.path.relpath(src, dst.parent), target_is_directory=src.is_dir())
    return 1


def prepare(repo: Path, root: Path, languages: list[str]) -> dict:
    repo = repo.resolve()
    # Deliberately cannot target build/, production paths or arbitrary directories.
    is_preview_root = root.parent.resolve() == repo and root.name.startswith(PREVIEW_ROOT_PREFIX)
    if not is_preview_root or root.is_symlink():
        raise ValueError('Output must be a non-symlink build-resource-preview* directory directly under the repository')
    # Canonicalize only after rejecting a symlink at the output root itself.
    # On macOS /var/... and /private/var/... refer to the same location,
    # but mixing them in os.path.relpath produces invalid relative links.
    root = root.resolve()
    if root.exists() and not is_marked_or_empty_dir(root, MARKER):
        raise ValueError(f'Refusing unmarked output: {root}')
    languages = list(dict.fromkeys([DEFAULT_LANGUAGE, *languages]))
    if not all(is_valid_language_code(code) for code in languages):
        raise ValueError('Invalid language code')
    if len({code.casefold() for code in languages}) != len(languages):
        raise ValueError('Case-colliding language codes')
    layout = project_layout(repo)
    sources = inventory(layout.source_dir / MANUAL_IMAGES_DIR, flatten=True)
    if not sources:
        raise ValueError('No source images found in manual/images')
    overrides = {code: inventory(layout.locale_root / code / IMAGES_DIR, flatten=False) for code in languages}
    for code, files in overrides.items():
        keys = {name.casefold(): name for name in sources}
        for name in files:
            if name.casefold() in keys and keys[name.casefold()] != name:
                raise ValueError(f'{code}: override spelling differs from shared asset: {name}')
            if '/' in name:
                raise ValueError(f'{code}: nested image override requires explicit Sphinx mapping: {name}')
    root.mkdir(exist_ok=True)
    (root / MARKER).touch(exist_ok=True)
    start = perf_counter()
    with (root / LOCK_FILENAME).open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        shared = root / SHARED_ASSETS_DIRNAME / IMAGES_DIR
        for directory in [root / SHARED_ASSETS_DIRNAME, shared, *(root / code for code in languages)]:
            if directory.is_symlink():
                raise ValueError(f'Refusing unexpected directory link: {directory}')
        shared.mkdir(parents=True, exist_ok=True)
        manifest_path = root / shared_manifest_filename(IMAGES_DIR)
        if manifest_path.is_symlink():
            raise ValueError('Refusing linked manifest')
        old = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
        new = {}
        copied = removed = reused = links = 0
        for name, src in sources.items():
            target = shared / name
            sig = signature(src)
            is_unchanged_copy = (target.is_file() and not target.is_symlink()
                                 and old.get(name) == [sig, signature(target)])
            if is_unchanged_copy:
                reused += 1
            else:
                atomic_copy(src, target)
                copied += 1
            new[name] = [sig, signature(target)]
        for name in old.keys() - new.keys():
            if Path(name).name != name:
                raise ValueError('Invalid old manifest entry')
            (shared / name).unlink(missing_ok=True)
            removed += 1
        if copied or removed:
            # The copies' renames, before the manifest that names them.
            sync_directory(shared)
        atomic_json(manifest_path, new)
        for code in languages:
            dst = root / code / IMAGES_DIR
            own = overrides[code]
            if not own:
                links += set_link(dst, shared)
                continue
            if dst.is_symlink():
                dst.unlink()
            dst.mkdir(parents=True, exist_ok=True)
            desired = {name: shared / name for name in sources}
            desired.update(own)
            for child in dst.iterdir():
                if child.name not in desired:
                    remove_owned(child)
            for name, src in desired.items():
                links += set_link(dst / name, src)
        return {'source_images': len(sources), 'copied': copied, 'reused': reused,
                'removed': removed, 'links_changed': links,
                'overrides': {k: len(v) for k, v in overrides.items()},
                'rst_read': 0, 'html_written': 0, 'seconds': round(perf_counter() - start, 3)}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--languages', default=DEFAULT_FIXTURE_LANGUAGES)
    p.add_argument('--output', default=PREVIEW_ROOT_PREFIX)
    args = p.parse_args()
    repo = repository_of_tools()
    branch = current_branch(repo)
    if branch != BRANCH:
        p.error(f'Expected {BRANCH}; found {branch or "detached HEAD"}')
    try:
        print(json.dumps(prepare(repo, repo / args.output, split_languages(args.languages)), indent=JSON_INDENT))
    except (OSError, ValueError) as exc:
        p.exit(1, f'Preview failed: {exc}\n')


if __name__ == '__main__':
    main()
