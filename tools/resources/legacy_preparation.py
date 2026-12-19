#!/usr/bin/env python3
"""Stage 3: English-first shared assets in an isolated unified preview.

The real Manual, its build/, and the three earlier preview trees are not used
as output. Generated assets remain language-owned fixture output; production
configuration equivalence and Sphinx write interception are later stages.
"""
from __future__ import annotations

from enum import StrEnum
import argparse
import fcntl
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys
import tempfile
from time import perf_counter

from resources.images import (BRANCH, atomic_copy, atomic_json, current_branch,
    inventory, is_unsafe_file_entry, repository_of_tools, signature, set_link)
from resources.static_assets import (collect, is_generated_or_template, package_roots, validate_names,
    real_dir, reconcile, link_tree, PACKAGES, THEME_STATIC_SOURCE)
from resources.generated_assets import (GENERATED, language_codes, required_generated,
    generate_language, run_sphinx, validate_language, cleanup, is_marked_dir)
from resources.resource_names import (
    DEFAULT_FIXTURE_LANGUAGES, DOCUMENTATION_OPTIONS_JS, FIXTURE_VERSION, IMAGES_DIR, JSON_INDENT,
    LOCK_FILE_MODE, LOCK_FILENAME, MANUAL_IMAGES_DIR, STATIC_DIR, shared_manifest_filename, split_languages,
)
from common.build_config import project_layout
from common.constants import DEFAULT_LANGUAGE, FILE_ENCODING, SHARED_ASSETS_DIRNAME

ROOT_NAME = 'build-resource-preview-unified'
MARKER = '.unified-preview-v1'
GENERATED_MANIFEST = '.generated.json'
STAGING_PREFIX = '.unified-static-stage-'
GENERATOR_MODULE = 'generated_assets.py'


class GeneratedRecord(StrEnum):
    """Keys of a language's ``.generated.json``."""

    KEY = 'key'
    FILES = 'files'
    SHA256 = 'sha256'


def guard(repo, root):
    is_unified_root = root.parent.resolve() == repo and root.name == ROOT_NAME
    if not is_unified_root or root.is_symlink():
        raise ValueError('Only the dedicated unified preview directory is allowed')
    if root.exists():
        if not is_marked_dir(root, MARKER):
            raise ValueError(f'Refusing unmarked output: {root}')


def load_manifest(path):
    if is_unsafe_file_entry(path):
        raise ValueError(f'Unsafe manifest: {path}')
    return json.loads(path.read_text(encoding=FILE_ENCODING)) if path.exists() else {}


def save_manifest(path, old, new):
    if old != new or not path.exists():
        atomic_json(path, new)


def sync_shared(shared, sources, old):
    """Only the English producer calls this. Never traverse shared symlinks."""
    validate_names(sources)
    validate_names(old)
    real_dir(shared)
    for p in shared.rglob('*'):
        if p.is_symlink():
            raise ValueError(f'Unexpected shared symlink: {p}')
        name = p.relative_to(shared).as_posix()
        if p.is_file() and name not in old and name not in sources:
            raise ValueError(f'Unmanaged shared file: {p}')
    removed = copied = reused = 0
    for name in old.keys() - sources.keys():
        target = shared / name
        if target.is_file():
            target.unlink(); removed += 1
    for d in sorted(shared.rglob('*'), key=lambda p: len(p.parts), reverse=True):
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
    new = {}
    for name, src in sources.items():
        target = shared / name
        parent = shared
        for part in target.parent.relative_to(shared).parts:
            parent = parent / part
            real_dir(parent)
        sig = signature(src)
        if target.is_file() and old.get(name) == [sig, signature(target)]:
            reused += 1
        else:
            if target.exists() and not target.is_file():
                raise ValueError(f'Unexpected shared destination: {target}')
            atomic_copy(src, target); copied += 1
        new[name] = [sig, signature(target)]
    return new, dict(files=len(new), copied=copied, reused=reused, removed=removed)


def fixture_key(version):
    # Deliberately a fixture cache key, not the production configuration hash.
    versions = {}
    for name in PACKAGES:
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = None
    generator = Path(__file__).with_name(GENERATOR_MODULE)
    return dict(version=version, python=sys.version, packages=versions,
                generator=hashlib.sha256(generator.read_bytes()).hexdigest())


def generated_valid(dst, record, key, code):
    if record.get(GeneratedRecord.KEY) != key:
        return False
    files = record.get(GeneratedRecord.FILES, {})
    has_valid_generated_names = required_generated(code) <= files.keys() <= GENERATED
    if not has_valid_generated_names:
        return False
    for name in GENERATED:
        p = dst / name
        if p.is_symlink():
            raise ValueError(f'Generated asset must never be a symlink: {p}')
        if name in files:
            if not p.is_file() or signature(p) != files[name]:
                return False
        elif p.exists():
            return False
    return True


def publish_generated(repo, dst, code, version, key, previous, runner, refresh):
    for name in GENERATED:
        p = dst / name
        if is_unsafe_file_entry(p):
            raise ValueError(f'Unsafe generated asset: {p}')
    if not refresh and generated_valid(dst, previous, key, code):
        return previous, 0, 0
    scratch = tempfile.TemporaryDirectory(prefix=STAGING_PREFIX, dir=repo)
    try:
        work = Path(scratch.name).resolve()
        publish = work / 'publish'; publish.mkdir()
        result = generate_language(work, publish, code, version, runner)
        source = publish / code / STATIC_DIR
        # Validate all fixture output before replacing any language-owned file.
        validate_language(source / DOCUMENTATION_OPTIONS_JS, code)
        writes = 0
        files = {}
        for name, digest in result[GeneratedRecord.FILES].items():
            target = dst / name
            is_current = target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == digest
            if not is_current:
                atomic_copy(source / name, target); writes += 1
            files[name] = signature(target)
        for name in GENERATED - files.keys():
            target = dst / name
            if target.exists():
                target.unlink(); writes += 1
        record = {GeneratedRecord.KEY: key, GeneratedRecord.FILES: files,
                  GeneratedRecord.SHA256: result[GeneratedRecord.FILES]}
        return record, 1, writes
    finally:
        cleanup(scratch)


def _top_level(name):
    """The first path component of a relative resource name."""
    return name.split('/')[0]


def image_links(dst, shared, sources, overrides):
    if not overrides:
        changed = 0
        if dst.is_dir() and not dst.is_symlink():
            changed += reconcile(dst, {}); dst.rmdir()
        elif dst.exists() and not dst.is_symlink():
            raise ValueError(f'Unexpected real output file: {dst}')
        return changed + set_link(dst, shared)
    if dst.is_symlink():
        dst.unlink()
        changed = 1
    else:
        changed = 0
    real_dir(dst)
    return changed + reconcile(dst, {**{n: shared / n for n in sources}, **overrides})


def prepare(repo, root, languages, *, version=FIXTURE_VERSION, roots=None,
            runner=run_sphinx, refresh_generated=False):
    started = perf_counter()
    repo = Path(repo).resolve(); root = Path(root)
    guard(repo, root)
    root = root.parent.resolve() / root.name
    codes = language_codes(languages)
    layout = project_layout(repo)
    images = inventory(layout.source_dir / MANUAL_IMAGES_DIR, flatten=True)
    if not images:
        raise ValueError('No images in manual/images')
    static = collect([*(package_roots() if roots is None else roots), repo.joinpath(*THEME_STATIC_SOURCE)])
    reserved = {name.casefold() for name in GENERATED}
    if any(_top_level(n).casefold() in reserved for n in static):
        raise ValueError("Static source conflicts with generated asset ownership")
    own = {}
    for code in codes:
        im = inventory(layout.locale_root / code / IMAGES_DIR, flatten=False)
        st = inventory(layout.locale_root / code / STATIC_DIR, flatten=False)
        if any('/' in n for n in im):
            raise ValueError(f'{code}: nested image override needs explicit mapping')
        if any(_top_level(n).casefold() in reserved or is_generated_or_template(n) for n in st):
            raise ValueError(f'{code}: generated/template override requires separate policy')
        validate_names({**images, **im}); validate_names({**static, **st})
        own[code] = (im, st)
    if not root.exists():
        root.mkdir(); (root / MARKER).touch()
    lockpath = root / LOCK_FILENAME
    fd = os.open(lockpath, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, LOCK_FILE_MODE)
    with os.fdopen(fd, 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        guard(repo, root)
        shared_root = root / SHARED_ASSETS_DIRNAME
        real_dir(shared_root)
        # Both shared trees are produced once, BEFORE any foreign-language work.
        shared_stats = {}
        for subdir, sources in ((IMAGES_DIR, images), (STATIC_DIR, static)):
            manifest = root / shared_manifest_filename(subdir)
            old = load_manifest(manifest)
            new, shared_stats[subdir] = sync_shared(shared_root / subdir, sources, old)
            save_manifest(manifest, old, new)
        key = fixture_key(version)
        report = dict(languages=codes, producer=DEFAULT_LANGUAGE, shared=shared_stats,
                      per_language={}, manual_rst_read=0, manual_html_written=0,
                      fixture_rst_documents=0, fixture_html_documents=0)
        # Complete EN links and generated files before starting VI or any other consumer.
        for code in codes:
            real_dir(root / code)
            dst = root / code / STATIC_DIR; real_dir(dst)
            manifest = root / code / GENERATED_MANIFEST
            previous = load_manifest(manifest)
            record, fixtures, writes = publish_generated(repo, dst, code, version,
                key, previous, runner, refresh_generated)
            im, st = own[code]
            links = image_links(root / code / IMAGES_DIR, shared_root / IMAGES_DIR, images, im)
            links += reconcile(dst, link_tree(shared_root / STATIC_DIR, static, st), preserve=GENERATED)
            save_manifest(manifest, previous, record)
            report['per_language'][code] = dict(links_changed=links, image_overrides=len(im),
                static_overrides=len(st), generated_files=len(record[GeneratedRecord.FILES]),
                generated_writes=writes, fixture_runs=fixtures, shared_copies=0)
            report['fixture_rst_documents'] += fixtures
            report['fixture_html_documents'] += fixtures
        report['seconds'] = round(perf_counter()-started, 3)
        return report


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--languages', default=DEFAULT_FIXTURE_LANGUAGES)
    p.add_argument('--version', default=FIXTURE_VERSION, help='Fixture version only')
    p.add_argument('--refresh-generated', action='store_true')
    args = p.parse_args()
    repo = repository_of_tools()
    branch = current_branch(repo)
    if branch != BRANCH:
        p.error(f'Expected {BRANCH}, found {branch}')
    try:
        print(json.dumps(prepare(repo, repo / ROOT_NAME, split_languages(args.languages),
              version=args.version, refresh_generated=args.refresh_generated), indent=JSON_INDENT))
    except (OSError, ValueError, RuntimeError) as exc:
        p.exit(1, f'Unified preview failed: {exc}\n')


if __name__ == '__main__':
    main()
