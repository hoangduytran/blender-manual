#!/usr/bin/env python3
"""Independent physical resource preparation; no Sphinx document build.

Dedicated marked preview, never writes existing HTML or doctree trees.
Generated assets are deliberately not claimed ready for production here.
"""
from __future__ import annotations
import argparse
import contextlib
import fcntl
from functools import cache
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter
from collections.abc import Collection, Iterable, Mapping
from enum import StrEnum
from typing import Any
from common.process_logging import configure_process_logging
from resources.images import (atomic_copy, atomic_json, discard_link_staging, inventory, is_unsafe_file_entry,
                              set_link, signature)
from resources.generated_assets import language_codes, GENERATED, is_marked_dir
from resources.static_assets import (
    THEME_STATIC_SOURCE, collect, package_roots, validate_names, real_dir, reconcile, link_tree,
)
from resources.resource_names import (
    DEFAULT_FIXTURE_LANGUAGES, IMAGES_DIR, JSON_INDENT, LOCALE_IMAGE_DIRECTORIES, LOCK_FILENAME, MANUAL_IMAGES_DIR,
    PREPARED_OVERRIDES_FILENAME, SESSION_LOCK, STATIC_DIR, DIRECT_COMMON_FILENAME, TEMPLATE_SUFFIXES, resource_key,
    shared_manifest_filename, split_languages,
)
from common.build_config import project_layout
from common.scratch import own_folders
from common.constants import (
    DEFAULT_LANGUAGE, FILE_ENCODING, LOCALE_DIR, LOCK_FILE_MODE, RST_SOURCE_DIR, SHARED_ASSETS_DIRNAME,
)

ROOT = 'build-resource-preview-independent'
MARKER = '.resource-only-v1'
ACTUAL_MANIFEST = '.actual-static.json'
ACTUAL_GENERATED = GENERATED | {'pygments_dark.css', '_stemmer.js'}
STEMMER_SOURCE_DIR = 'non-minified-js'
STEMMER_GLOB = '*-stemmer.js'
REFRESHABLE_STATIC_SUFFIXES = frozenset({'.css', '.js'})
SHARED_PUBLICATION_PREFIX = '.shared-publication-'
PUBLICATION_PREFIX = 'existing-'          # report 'publication': existing-images / existing-static
# The report 'publication' of a shared CSS/JavaScript refresh (no image can have changed).
STATIC_PUBLICATION = PUBLICATION_PREFIX + STATIC_DIR.removeprefix('_')
# Top-level checkout trees a managed build root must never overlap.
PROTECTED_TREES = (RST_SOURCE_DIR, LOCALE_DIR, 'build_files', 'tools', 'tests')
TESTS_TREE = 'tests'
SIGNATURE_FIELDS = 5                      # images.signature(): dev, ino, size, mtime_ns, ctime_ns
SIGNATURE_IDENTITY_FIELDS = 2             # dev, ino: the same file, possibly edited


class ActualManifestKey(StrEnum):
    """Keys of a language's ``.actual-static.json`` generated-asset record."""

    NAMES = 'names'
    KEY = 'key'
    FILES = 'files'
    REFERENCE = 'reference'


class GeneratedStaticReport(StrEnum):
    """Keys of one language's generated-asset result inside ``generated_static``."""

    INITIALIZATIONS = 'initializations'
    GENERATED_WRITES = 'generated_writes'
    FILES = 'files'
    PHYSICAL_PATHS_SKIPPED = 'physical_paths_skipped'
    REFERENCE = 'reference'
    WORKER = 'worker'


class PreparationReport(StrEnum):
    """Report keys that callers of :func:`prepare` and the shared refreshers read,
    including the watcher; the last three are keys of ``per_language`` and ``shared`` entries."""

    PRODUCER = 'producer'
    LANGUAGES = 'languages'
    SPHINX_BUILD_CALLS = 'sphinx_build_calls'
    SHARED = 'shared'
    PER_LANGUAGE = 'per_language'
    RELOAD_LANGUAGES = 'reload_languages'
    PUBLICATION = 'publication'
    GENERATED_STATIC = 'generated_static'
    SPHINX_INVOCATIONS = 'sphinx_invocations'
    SECONDS = 'seconds'
    LINKS_CHANGED = 'links_changed'
    COPIED = 'copied'
    REMOVED = 'removed'


def load_manifest(path):
    if is_unsafe_file_entry(path):
        raise ValueError(f'Unsafe manifest: {path}')
    return json.loads(path.read_text(encoding=FILE_ENCODING)) if path.exists() else {}


def save_manifest(path, old, new):
    if old != new or not path.exists():
        atomic_json(path, new)


def is_english_preparation(report: Mapping[str, Any], codes: Iterable[str]) -> bool:
    """Return whether *report* shows the English producer prepared exactly *codes* without running Sphinx.

    Used by every caller of a preparation (the watcher and ``managed_command``).

    :param report: a resource-preparation report (:class:`PreparationReport` keys).
    :param codes: the language codes the caller asked for, in order.
    :returns: True when the producer, the Sphinx build count and the language list all match.
    :raises KeyError: when a required report key is missing.
    """
    return (report[PreparationReport.PRODUCER] == DEFAULT_LANGUAGE
            and report[PreparationReport.SPHINX_BUILD_CALLS] == 0
            and report[PreparationReport.LANGUAGES] == list(codes))


def reload_languages(report: Mapping[str, Any], codes: Collection[str], locale_root: Path,
                     paths: Iterable[Path]) -> set[str]:
    """Return the languages of *codes* whose browsers must reload resources after preparation *report*.

    A language reloads when its links changed, when the report names it in
    ``reload_languages`` (or, without that key, when any shared file was written), when its
    generated static assets were written, or when an event path of *paths* lies in its locale
    directory below *locale_root*.

    :param report: the preparation report (:class:`PreparationReport` keys).
    :param codes: the languages being served.
    :param locale_root: the directory holding one subdirectory per language.
    :param paths: the resource event paths of the batch.
    :returns: the language codes to reload.
    :raises KeyError: when a required report key is missing.
    """
    languages = {code for code, info in report[PreparationReport.PER_LANGUAGE].items()
                 if info[PreparationReport.LINKS_CHANGED]}
    has_shared_writes = any(info[PreparationReport.COPIED] or info[PreparationReport.REMOVED]
                            for info in report[PreparationReport.SHARED].values())
    if PreparationReport.RELOAD_LANGUAGES in report:
        languages.update(report[PreparationReport.RELOAD_LANGUAGES])
    elif has_shared_writes:
        languages.update(codes)
    generated = report.get(PreparationReport.GENERATED_STATIC)
    if isinstance(generated, dict):
        languages.update(code for code, info in generated.items() if info[GeneratedStaticReport.GENERATED_WRITES])
    for path in paths:
        if not path.is_relative_to(locale_root):
            continue
        parts = path.relative_to(locale_root).parts
        is_language_path = bool(parts) and parts[0] in codes
        if is_language_path:
            languages.add(parts[0])
    return languages


def publication_scratch(root):
    """A staging folder for copies into the managed *root*'s published trees.

    Only a holder of the root's ``.lock`` taken exclusively may call this: an
    interrupted copy then leaves its temporary file here, never in a published
    tree, and :func:`discard_publications` removes it under the next exclusive
    lock. The folder is in *root*, so publishing from it is a rename.
    """
    return TemporaryDirectory(dir=root, prefix=SHARED_PUBLICATION_PREFIX)


def discard_publications(root):
    """Remove the staging folders of killed publications from *root*; return them.

    The caller holds the root's ``.lock`` exclusively, as every creator
    (:func:`publication_scratch`) did for the folder's whole life, so none of
    them is live. Only real directories of this user are removed.
    """
    removed = own_folders(root, SHARED_PUBLICATION_PREFIX)
    for folder in removed:
        shutil.rmtree(folder)
    return removed


def sync_shared(shared, sources, old, *, scratch):
    """Only the English producer calls this. Never traverse shared symlinks.

    Copies are staged in *scratch* (:func:`publication_scratch`), so a killed
    copy never leaves an unmanaged file in *shared*.
    """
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
            atomic_copy(src, target, scratch=scratch); copied += 1
        new[name] = [sig, signature(target)]
    return new, dict(files=len(new), copied=copied, reused=reused, removed=removed)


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


@cache
def native_stemmers():
    """Only treat stemmers shipped by this Sphinx installation as generated."""
    spec = importlib.util.find_spec('sphinx.search')
    if spec is None or spec.origin is None:
        return ()
    search_dir = Path(spec.origin).parent
    return tuple(sorted((search_dir / STEMMER_SOURCE_DIR).glob(STEMMER_GLOB)))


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
    tests = repo / TESTS_TREE
    protected = {*(repo / tree for tree in PROTECTED_TREES), layout.source_dir, layout.locale_root}
    # Test mode nests its root under tests/, so tests/ itself is not protected there.
    guarded = [q for q in protected if not (layout.test_mode and q == tests)]
    chain = [repo.joinpath(*steps[:i]) for i in range(1, len(steps) + 1)]
    is_nesting_allowed = len(steps) <= 1 or layout.test_mode
    has_safe_steps = (bool(steps) and '..' not in steps and is_nesting_allowed
                      and not any(part.startswith('.') for part in steps)
                      and not any(p.is_symlink() for p in chain))
    overlaps_protected = any(root == q or q.is_relative_to(root) or root.is_relative_to(q) for q in guarded)
    is_tests_tree = layout.test_mode and root == tests
    if not has_safe_steps or overlaps_protected or is_tests_tree:
        raise ValueError(f'Invalid managed build root: {root}')
    if root.exists() and not is_marked_dir(root, MARKER):
        raise ValueError(f'Refusing unmarked managed build root: {root}')
    return root


def marked_root(repo, build_root=None):
    """The managed build root of *repo*, created with its marker when it does not exist yet.

    Parameters:
        repo: the checkout.
        build_root: the requested root; ``None``: the default (:func:`managed_root`).

    Returns:
        The validated root.

    Raises:
        ValueError: from :func:`managed_root` (an unsafe, protected or unmarked root).

    Side effects:
        Creates the root directory and its ``MARKER`` file when the root is missing.
    """
    root = managed_root(repo, build_root)
    if not root.exists():
        root.mkdir(parents=True); (root/MARKER).touch()  # nested only in test mode (managed_root)
    return root


@contextlib.contextmanager
def lock(path, *, shared=False, nonblocking=False):
    """Hold a file lock of the managed build root (``root / LOCK_FILENAME`` or ``root / SESSION_LOCK``).

    The one implementation of these locks: a symbolic link in place of the
    lock file is refused (``O_NOFOLLOW``), a new file is private
    (``LOCK_FILE_MODE``). The lock is released when the context exits.

    Parameters:
        path: the lock file.
        shared: take a shared lock (readers) instead of an exclusive one.
        nonblocking: fail at once instead of waiting for a holder.

    Yields:
        The lock file's descriptor.

    Raises:
        RuntimeError: *nonblocking* and another process holds the lock; the message names the processes that
            have the lock file open (:func:`lock_holders`) and how to stop them.
        OSError: the lock file cannot be opened (for example a symbolic link, ``ELOOP``).

    Side effects:
        Creates the lock file when it does not exist.
    """
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, LOCK_FILE_MODE)
    mode = (fcntl.LOCK_SH if shared else fcntl.LOCK_EX) | (fcntl.LOCK_NB if nonblocking else 0)
    with os.fdopen(fd, 'a') as file:
        try:
            fcntl.flock(file, mode)
        except BlockingIOError as exc:
            raise RuntimeError(_held_message(path)) from exc
        yield file.fileno()


# Bound on the whole holder query (lsof and ps together); the refusal is reported without holders past it.
_HOLDER_QUERY_SECONDS = 10
_LSOF = ('/usr/sbin/lsof', '/usr/bin/lsof')
# Each holder's command line, shown on one line.
_HOLDER_COMMAND_CHARACTERS = 200


def lock_holders(path) -> list[tuple[int, str]]:
    """(pid, command) of every other process that has *path* open, as ``lsof`` reports it now.

    Asked at the moment of the refusal, not recorded when the lock is taken: the lock passes to every child
    that inherits its descriptor (M11-F2) and survives its taker, so only the processes holding the file open
    now are the holders, and nothing can be stale after a crash. One ``lsof`` and one ``ps`` call, both within
    one overall bound. Empty when ``lsof`` is missing, fails or runs out of time.
    """
    tool = next((candidate for candidate in _LSOF if os.access(candidate, os.X_OK)), None)
    if tool is None:
        return []
    deadline = perf_counter() + _HOLDER_QUERY_SECONDS
    try:
        found = subprocess.run([tool, '-t', str(Path(path).resolve())], capture_output=True, text=True,
                               timeout=_HOLDER_QUERY_SECONDS).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    pids = sorted({int(word) for word in found.split() if word.isdigit()} - {os.getpid()})
    commands = {}
    remaining = deadline - perf_counter()
    if pids and remaining > 0:
        try:
            listing = subprocess.run(['/bin/ps', '-o', 'pid=,command=', '-p', ','.join(map(str, pids))],
                                     capture_output=True, text=True, timeout=remaining).stdout
        except (OSError, subprocess.TimeoutExpired):
            listing = ''
        for line in listing.splitlines():
            pid, _, command = line.strip().partition(' ')
            if pid.isdigit():
                commands[int(pid)] = ' '.join(command.split())[:_HOLDER_COMMAND_CHARACTERS]
    return [(pid, commands.get(pid) or '?') for pid in pids]


def _held_message(path) -> str:
    holders = lock_holders(path)
    if not holders:
        return f'Another integrated build/live session is active ({path}); its holder could not be listed'
    listed = '; '.join(f'pid {pid}: {command}' for pid, command in holders)
    pids = ' '.join(str(pid) for pid, _ in holders)
    return (f'Another integrated build/live session is active ({path}); processes with the lock file open: '
            f'{listed}. Stop them with "kill {pids}" (a running session: its own stop command), or wait for them '
            'to finish; the lock is released when every holder has exited')


@contextlib.contextmanager
def session(repo, build_root=None, *, create=True):
    """Hold the managed root's session lock: one integrated build or live session at a time.

    The one owner of this lock (the launcher's one-shots, run_live, request_stop and the preparation CLIs).
    Every child that writes the root must inherit the yielded descriptor (``pass_fds``, M11-F2): the lock then
    stays held until the last holder exits, so a child that outlives its parent keeps the next session out.

    Parameters:
        repo: the checkout.
        build_root: the requested root; ``None``: the default (:func:`managed_root`).
        create: create and mark a missing root (:func:`marked_root`). False for a command that writes only an
            existing root (search-index, C5k): a missing root is not created, and nothing is held.

    Yields:
        (root, descriptor): the managed build root and the lock's descriptor; descriptor ``None`` when *create*
        is false and the root does not exist.

    Raises:
        ValueError: from :func:`managed_root` (an unsafe or unmarked root), also when checked again once the lock
            is held (a root replaced meanwhile).
        RuntimeError: another session holds the lock (:func:`lock`, nonblocking; the message names the holders).

    Side effects:
        Creates the root and its marker (*create*) and the lock file.
    """
    root = marked_root(repo, build_root) if create else managed_root(repo, build_root)
    if not root.is_dir():
        yield root, None
        return
    with lock(root/SESSION_LOCK, nonblocking=True) as descriptor:
        managed_root(repo, build_root)   # N2: still the marked root now that the lock is held
        yield root, descriptor


def owned_generated(out):
    record = load_manifest(out/ACTUAL_MANIFEST)
    names = record.get(ActualManifestKey.NAMES, [])
    allowed = generated_names()
    is_owned_name_list = isinstance(names, list) and all(isinstance(n, str) and n in allowed for n in names)
    if not is_owned_name_list:
        raise ValueError(f'Invalid generated ownership: {out}')
    for name in names:
        p = out/STATIC_DIR/name
        if is_unsafe_file_entry(p):
            raise ValueError(f'Unsafe generated asset: {p}')
    return set(names)


def override_inventory(repo, code, kind):
    """Support both historical locale image directory spellings, never merge collisions."""
    sources = {}
    for name in (LOCALE_IMAGE_DIRECTORIES if kind == IMAGES_DIR else (kind,)):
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
        is_current_copy = (path.is_file() and path.resolve() == path
                           and [signature(source), signature(path)] == manifest[name])
        if not is_current_copy:
            raise ValueError(f'English shared resource is missing or out of date: {path}')
    return dict(files=len(manifest), copied=0, reused=len(manifest), removed=0)


def refresh_shared_images(repo, root, codes, paths):
    """Publish a content-only edit to an existing shared image."""
    return _refresh_shared(repo, root, codes, paths, project_layout(repo).source_dir/MANUAL_IMAGES_DIR, IMAGES_DIR)


def refresh_shared_static(repo, root, codes, paths):
    """Publish existing shared CSS or JavaScript without reconciling resource trees."""
    if any(path.suffix.lower() not in REFRESHABLE_STATIC_SUFFIXES for path in paths):
        return None
    return _refresh_shared(repo, root, codes, paths, repo.joinpath(*THEME_STATIC_SOURCE), STATIC_DIR)


def _refresh_shared(repo, root, codes, paths, source_root, kind):
    # A changed inode or a stale destination takes the full reconciliation path.
    root = managed_root(repo, root)
    shared = root / SHARED_ASSETS_DIRNAME / kind
    are_sources_under_root = all(source.is_relative_to(source_root) for source in paths)
    if not paths or not are_sources_under_root:
        return None
    with lock(root / LOCK_FILENAME):
        managed_root(repo, root)
        discard_publications(root)
        if shared.resolve() != shared or not shared.is_dir():
            return None
        manifest = root / shared_manifest_filename(kind)
        try:
            old = load_manifest(manifest)
            if not isinstance(old, dict):
                return None
            updates = {}
            seen = set()
            for source in sorted(paths):
                name = source.name if kind == IMAGES_DIR else source.relative_to(source_root).as_posix()
                is_real_new_source = name not in seen and source.resolve() == source and source.is_file()
                if not is_real_new_source:
                    return None
                seen.add(name)
                destination = shared / name
                record = old.get(name)
                is_real_destination = destination.resolve() == destination and destination.is_file()
                if not _is_signature_pair(record) or not is_real_destination:
                    return None
                recorded_source, published = record
                source_signature = signature(source)
                is_same_source_file = (source_signature[:SIGNATURE_IDENTITY_FIELDS]
                                       == recorded_source[:SIGNATURE_IDENTITY_FIELDS])
                if not is_same_source_file or signature(destination) != published:
                    return None
                if source_signature != recorded_source:
                    updates[name] = source, destination, source_signature
            reload_languages = []
            for code in codes:
                out = root / code
                if out.is_symlink():
                    return None
                overrides = load_manifest(out / PREPARED_OVERRIDES_FILENAME)[kind]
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
            with publication_scratch(root) as scratch:
                for name, (source, destination, source_signature) in updates.items():
                    atomic_copy(source, destination, scratch=Path(scratch))
                    if signature(source) != source_signature:
                        raise RuntimeError(f'Shared source changed during publication: {source}')
                    new[name] = [source_signature, signature(destination)]
            save_manifest(manifest, old, new)
    return {
        PreparationReport.PRODUCER: DEFAULT_LANGUAGE, PreparationReport.LANGUAGES: list(codes),
        PreparationReport.SPHINX_BUILD_CALLS: 0,
        PreparationReport.SHARED: {kind: {'files': len(old), 'copied': len(updates),
                                          'reused': len(old) - len(updates), 'removed': 0}},
        PreparationReport.PER_LANGUAGE: {}, PreparationReport.RELOAD_LANGUAGES: reload_languages,
        PreparationReport.PUBLICATION: PUBLICATION_PREFIX + kind.removeprefix('_'),
    }


def _is_signature_pair(record):
    """A manifest entry: ``[source signature, published signature]``, each five integers."""
    if not isinstance(record, list) or len(record) != 2:
        return False
    return all(isinstance(sig, list) and len(sig) == SIGNATURE_FIELDS
               and all(type(value) is int for value in sig) for sig in record)


def prepare(repo, languages, *, roots=None, after_language=None, stable_layout=False,
            shared_readonly=False, build_root=None):
    started = perf_counter()
    repo = Path(repo).resolve()
    root = managed_root(repo, build_root)
    codes = language_codes(languages)
    marker = root / MARKER
    if root.is_symlink() or (root.exists() and not is_marked_dir(root, MARKER)):
        raise ValueError(f'Refusing unmarked or linked resource root: {root}')
    if shared_readonly and not marker.is_file():
        raise ValueError('Prepare the shared resources before rendering a translated language')
    source_dir = project_layout(repo).source_dir
    theme = repo.joinpath(*THEME_STATIC_SOURCE)
    for source in (source_dir, source_dir/MANUAL_IMAGES_DIR, theme.parent, theme):
        if source.is_symlink():
            raise ValueError(f'Linked project source root: {source}')
    images = inventory(project_layout(repo).source_dir/MANUAL_IMAGES_DIR, flatten=True)
    if not images:
        raise ValueError('No source images')
    static = collect([*(package_roots() if roots is None else roots), theme])
    generated = {name.casefold() for name in generated_names()}

    def is_generated_name(name):
        return name.split('/')[0].casefold() in generated

    if any(is_generated_name(n) for n in static):
        raise ValueError('Physical static source conflicts with generated ownership')
    sources = {IMAGES_DIR: images, STATIC_DIR: static}
    overrides = {}
    # Validate ALL inventories before publishing; do not follow locale-root links.
    for code in codes:
        overrides[code] = {}
        for kind, common in sources.items():
            own = override_inventory(repo,code,kind)
            if kind == IMAGES_DIR and any('/' in n for n in own):
                raise ValueError('Nested image override requires explicit mapping')
            has_generated_override = any(is_generated_name(n) or n.endswith(TEMPLATE_SUFFIXES) for n in own)
            if kind == STATIC_DIR and has_generated_override:
                raise ValueError('Generated/template override is not supported')
            validate_names({**common, **own})
            overrides[code][kind] = own
    if not root.exists():
        root.mkdir(); marker.touch()
    with lock(root/LOCK_FILENAME):
        if root.is_symlink() or not is_marked_dir(root, MARKER):
            raise ValueError('Resource marker changed')
        discard_publications(root)
        layout = root / STABLE_LAYOUT
        if is_unsafe_file_entry(layout):
            raise ValueError('Invalid image layout marker')
        if stable_layout and not layout.exists():
            layout.touch()
        report = dict(languages=codes, producer=DEFAULT_LANGUAGE, shared={}, per_language={},
                      manual_rst_read=0, manual_html_written=0, sphinx_invocations=0,
                      generated_static='deferred; actual-config generation not enabled')
        shared_root = root/SHARED_ASSETS_DIRNAME
        if not shared_readonly:
            real_dir(shared_root)
        # English alone updates both canonical trees. Foreign consumers start afterwards.
        for kind, common in sources.items():
            manifest = root/shared_manifest_filename(kind)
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
                stats = _verify_shared_files(shared_root/kind, common, old)
            else:
                with publication_scratch(root) as scratch:
                    new, stats = sync_shared(shared_root/kind, common, old, scratch=Path(scratch))
                save_manifest(manifest,old,new)
            report[PreparationReport.SHARED][kind] = stats
        for code in (codes[1:] if shared_readonly else codes):
            out = root/code
            real_dir(out)
            # A killed collapsed-link replacement stages in out/, which reconcile never visits.
            discard_link_staging(out)
            links = 0
            direct = []
            owned = owned_generated(out)
            for kind, common in sources.items():
                own = overrides[code][kind]
                dst = out/kind
                shared = shared_root/kind
                if code == DEFAULT_LANGUAGE:
                    # Common resources are addressed directly. Explicit EN overrides
                    # remain local links to the source, never links to shared.
                    real_dir(dst)
                    links += reconcile(dst, link_tree(shared, {}, own), preserve=owned if kind == STATIC_DIR else ())
                    direct.extend(resource_key(kind, n) for n in common if n not in own)
                elif kind == IMAGES_DIR:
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
            override_record = out / PREPARED_OVERRIDES_FILENAME
            save_manifest(override_record, load_manifest(override_record), {
                kind: {name: str(path) for name, path in overrides[code][kind].items()}
                for kind in sources
            })
            path = out/DIRECT_COMMON_FILENAME
            previous = load_manifest(path)
            save_manifest(path,previous,sorted(direct))
            report[PreparationReport.PER_LANGUAGE][code] = dict(links_changed=links, shared_copies=0,
                direct_common=len(direct), overrides=sum(map(len,overrides[code].values())))
            if after_language is not None:
                generated_static = report[PreparationReport.GENERATED_STATIC]
                if not isinstance(generated_static, dict):
                    generated_static = report[PreparationReport.GENERATED_STATIC] = {}
                generated_static[code] = after_language(repo, root, code, static)
                report[PreparationReport.SPHINX_INVOCATIONS] += generated_static[code][
                    GeneratedStaticReport.INITIALIZATIONS]
        report[PreparationReport.SECONDS] = round(perf_counter()-started,3)
        return report


def main():
    configure_process_logging()
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--languages',default=DEFAULT_FIXTURE_LANGUAGES)
    args=parser.parse_args()
    repo=Path(__file__).resolve().parents[2]
    with session(repo):
        print(json.dumps(prepare(repo,split_languages(args.languages)),indent=JSON_INDENT))

if __name__=='__main__': main()
