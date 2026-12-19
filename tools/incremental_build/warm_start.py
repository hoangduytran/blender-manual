"""Verify a completed local managed build before launching any Sphinx child."""
from contextlib import contextmanager
from hashlib import sha256
from importlib import metadata
import json
import os
from pathlib import Path
import sys

from enum import StrEnum

from resources.image_geometry import GEOMETRY
from resources.prepared_tree import load_manifest, save_manifest
from resources.resource_names import IMAGES_DIR, STATIC_DIR, shared_manifest_filename
from common.build_config import CONFIGURATION_OUTPUT_FILES, OUTPUT_INDEX_PAGE, project_layout
from common.durability import file_stamp
from common.constants import ENVIRONMENT_PICKLE, I18N_SHARDS_DIRNAME, SHARED_ASSETS_DIRNAME, TRANSLATION_CACHE_DIRNAME

RECEIPT = '.warm-start-v1.json'
DEPENDENCIES = '.external-dependencies-v1.json'
PACKAGES = ('Sphinx', 'docutils', 'Furo', 'Pillow', 'Babel', 'Pygments',
            'sphinx-copybutton', 'sphinx-intl')
SKIPPED_DIRECTORIES = frozenset({'__pycache__', '.git'})
BYTECODE_SUFFIX = '.pyc'
# Build-root records owned by other components (search.heading_cache, resources.image_geometry).
SEARCH_SECTIONS_FILENAME = '.stage7-search-sections.json'
ROOT_RECORDS = (shared_manifest_filename(IMAGES_DIR), shared_manifest_filename(STATIC_DIR),
                SEARCH_SECTIONS_FILENAME, GEOMETRY)
# Files in a language's output directory that are not build outputs: the configuration owner
# publishes them (manual_config.json) on launcher runs, managed builds included, with no build
# (``MultiLanguageBuildConfig.publish_client_documents``), so a browser-setting change must not
# make a build look stale (owner 14:52; review-c4p2b B2). Only the top level of each output.
UNBUILT_OUTPUT_FILES = CONFIGURATION_OUTPUT_FILES
# Fields of a _stat() row: dev, ino, size, mtime_ns, ctime_ns. A file link's own row has five
# fields too (dev, ino, mtime_ns, ctime_ns, target), but _tree() yields it first and the target's
# _stat() row next under the same name, so inputs() keeps the target's signature.
FILE_SIGNATURE_FIELDS = 5


class FingerprintRecord(StrEnum):
    """Leading labels of fingerprint rows: hashed, so the spelling is part of the receipt."""

    BUILD = 'build'
    PYTHON = 'python'


class ReceiptKey(StrEnum):
    """Keys of the warm-start receipt."""

    INPUTS = 'inputs'
    OUTPUTS = 'outputs'


def _stat(path):
    return file_stamp(path.stat())


def _tree(base, *, source_links=None):
    """Yield ``(path, version)`` rows describing every file and directory under *base*.

    Walks *base* without following directory links, in sorted order, skipping ``__pycache__``,
    ``.git`` and ``*.pyc`` files. Each directory yields its ``(device, inode)``; each file yields
    its :func:`common.durability.file_stamp`. A file link yields two rows: first the link itself
    (device, inode, times and target text), then the stamp of the file it points to. Links found
    are added to *source_links* when given.

    Raises ``ValueError`` when *base* or any directory under it is a link (a linked directory
    could hide edits from this fingerprint), and ``OSError`` when an entry cannot be read
    (including a dangling link).
    """
    if base.is_symlink():
        raise ValueError('Linked tree requires native freshness checks')
    for directory, dirs, files in os.walk(base, followlinks=False):
        stat = Path(directory).stat()
        yield directory, (stat.st_dev, stat.st_ino)
        dirs[:] = sorted(d for d in dirs if d not in SKIPPED_DIRECTORIES)
        for name in sorted(files + [d for d in dirs if (Path(directory) / d).is_symlink()]):
            if name.endswith(BYTECODE_SUFFIX):
                continue
            path = Path(directory) / name
            if path.is_symlink() and path.is_dir():
                # A linked input directory can hide in-place edits to its children.
                raise ValueError('Linked directory requires native freshness checks')
            if path.is_symlink():
                if source_links is not None:
                    source_links.add(path)
                stat = path.lstat()
                yield str(path), (stat.st_dev, stat.st_ino, stat.st_mtime_ns,
                                  stat.st_ctime_ns, os.readlink(path))
            yield str(path), _stat(path)


def _fingerprint(records):
    """Return the SHA-256 hex digest of *records*, each serialized as one sorted-key JSON line."""
    digest = sha256()
    for row in records:
        digest.update(json.dumps(row, sort_keys=True, default=str).encode())
        digest.update(b'\n')
    return digest.hexdigest()


def record_dependencies(app, out):
    """Record the Sphinx dependencies of *app* that the source watcher cannot see, in *out*.

    A dependency (from ``app.env.dependencies``) is external when it lies outside the source
    directory, inside a hidden or ``__pycache__`` directory, or is ignored by the default
    ``watchfiles`` filter. The sorted list of external absolute paths is written to
    ``<out>/`` :data:`DEPENDENCIES` (atomically and durably, only when it changed or is
    missing). :func:`inputs` fingerprints these files, and ``tracked_documents.install`` refuses
    to reuse the inventory unless the list is empty.

    Raises ``ValueError`` when the existing record is an unsafe file entry, or ``OSError`` /
    ``ValueError`` when it cannot be read or written.
    """
    from watchfiles import Change, DefaultFilter

    source = Path(app.srcdir)
    accepted = DefaultFilter()
    external = set()
    for path in {path for paths in app.env.dependencies.values() for path in paths}:
        dependency = Path(os.path.abspath(source / path))
        if not dependency.is_relative_to(source):
            external.add(str(dependency))
            continue
        relative = dependency.relative_to(source)
        is_hidden_or_cache = any(part.startswith('.') or part == '__pycache__' for part in relative.parts)
        if is_hidden_or_cache or not accepted(Change.modified, str(dependency)):
            external.add(str(dependency))
    target = out / DEPENDENCIES
    save_manifest(target, load_manifest(target), sorted(external))


def inputs(config, codes, package_roots, *, source_links=None, source_signatures=None):
    """Fingerprint everything a managed build of *codes* depends on, or return ``None``.

    Only builds without intersphinx, without a forced translation rebuild and with RST touching
    disabled can be verified; others return ``None``. The fingerprint covers the per-language
    Sphinx values and translation projection, the Python executable and version, the versions
    of :data:`PACKAGES`, the trees (see :func:`_tree`) of the source directory, ``build_files``,
    ``tools``, each language's locale directory and *package_roots*, and the files listed in each
    language's external-dependency record.

    Side outputs, filled while walking the source directory: *source_links* receives its file
    links; *source_signatures* maps each source file's relative POSIX name to its version row
    (the link row of a link is overwritten by its target's stamp, which follows it).

    Returns the hex digest, or ``None`` when the build cannot be verified, a dependency record is
    not a list, or an ``OSError``, ``ValueError`` or ``TypeError`` occurs (for example a linked
    directory). Reads only; writes nothing.
    """
    can_warm_start = (config.no_intersphinx and not config.translation.force_rebuild
                      and config.translation.no_touch_rst)
    if not can_warm_start:
        return None
    repo = config.project_root
    try:
        records = [(FingerprintRecord.BUILD, [(code, config.sphinx_values(code), config.translation_projection(code))
                                              for code in codes]),
                   (FingerprintRecord.PYTHON, sys.executable, sys.version)]
        for package in PACKAGES:
            try:
                records.append((package, metadata.version(package)))
            except metadata.PackageNotFoundError:
                records.append((package, None))
        for base in (config.source_dir, repo/'build_files', repo/'tools',
                     *(project_layout(repo).locale_root/code for code in codes), *sorted(package_roots)):
            if base.exists():
                tree = _tree(base, source_links=source_links if base == config.source_dir else None)
                if base == config.source_dir and source_signatures is not None:
                    for name, version in tree:
                        records.append((name, version))
                        if len(version) == FILE_SIGNATURE_FIELDS:
                            source_signatures[Path(name).relative_to(base).as_posix()] = version
                else:
                    records.extend(tree)
        for code in codes:
            path = config.for_language(code).output_dir / DEPENDENCIES
            if not path.exists():
                continue
            dependencies = load_manifest(path)
            if not isinstance(dependencies, list):
                return None
            records.extend((name, _stat(Path(name))) for name in dependencies)
        return _fingerprint(records)
    except (OSError, ValueError, TypeError):
        return None


def outputs(config, codes):
    """Fingerprint the completed build outputs of *codes*, or return ``None`` if one is incomplete.

    Each language must have its index page, external-dependency record and environment pickle.
    The fingerprint covers the trees of the shared assets, translation cache and i18n shard
    folders, of each language's output and doctree directories (less its
    :data:`UNBUILT_OUTPUT_FILES`), and the stamps of the :data:`ROOT_RECORDS` that exist. Returns ``None`` on a missing completion file or an
    ``OSError`` / ``ValueError``. Reads only.
    """
    root = config.build_root
    try:
        records = []
        unbuilt = set()
        folders = [root/SHARED_ASSETS_DIRNAME, root/TRANSLATION_CACHE_DIRNAME, root/I18N_SHARDS_DIRNAME]
        for code in codes:
            record = config.for_language(code)
            completed = (record.output_dir/OUTPUT_INDEX_PAGE, record.output_dir/DEPENDENCIES,
                         record.doctree_dir/ENVIRONMENT_PICKLE)
            if not all(p.is_file() for p in completed):
                return None
            folders.extend((record.output_dir, record.doctree_dir))
            unbuilt.update(str(record.output_dir / name) for name in UNBUILT_OUTPUT_FILES)
        for directory in folders:
            records.extend(row for row in _tree(directory) if row[0] not in unbuilt)
        for name in ROOT_RECORDS:
            path = root / name
            if path.exists():
                records.append((name, _stat(path)))
        return _fingerprint(records)
    except (OSError, ValueError):
        return None


def matches(config, codes, source):
    """Return whether the stored warm-start receipt equals *source* and the current outputs.

    *source* is the result of :func:`inputs`; ``None`` never matches. Unreadable or unsafe
    receipts do not match. A match means the build can be skipped entirely.
    """
    if source is None:
        return False
    output = outputs(config, codes)
    if output is None:
        return False
    try:
        return load_manifest(config.build_root / RECEIPT) == {ReceiptKey.INPUTS: source, ReceiptKey.OUTPUTS: output}
    except (OSError, ValueError):
        return False


def store(config, codes, source):
    """Write the warm-start receipt for a build that completed with inputs *source*.

    Nothing is stored when *source* is ``None``, when any translated language with a PO file
    still has documents in its pending render ticket (or the ticket cannot be read: its
    ``RuntimeError`` is swallowed), or when the outputs are incomplete. The receipt
    ``{inputs, outputs}`` is written to ``<build root>/`` :data:`RECEIPT` atomically and durably.
    Taking each ticket takes that language's render lock
    (``translations.pending_invalidations.ticket``).
    """
    if source is None:
        return
    from translations.pending_invalidations import ticket
    from translations.smart_mo_compile import ShardRunConfig

    for code in codes:
        record = config.for_language(code)
        if record.is_translated and record.po_path.is_file():
            try:
                if ticket(ShardRunConfig.from_build_config(config, code)).documents:
                    return
            except RuntimeError:
                return
    output = outputs(config, codes)
    if output is not None:
        save_manifest(config.build_root / RECEIPT, {}, {ReceiptKey.INPUTS: source, ReceiptKey.OUTPUTS: output})


@contextmanager
def preserved(config, codes, source, package_roots):
    """Keep a matching warm-start receipt valid across a block that writes only covered outputs.

    For a block that changes outputs the receipt covers but no input: LiveHTML's
    startup environment Git bootstrap records each translation's completed pin
    in its compile receipt under ``.translation_cache``. Without this, the next
    one-shot build of the same inputs no longer verifies and runs every
    language's Sphinx again (CP8 F2, since 015cc5d1f).

    The receipt is stored again after the block only when it matched *source*
    and the outputs before the block, the block returned normally, and
    :func:`inputs` still equals *source* afterwards. So it certifies no output it
    did not already certify, apart from the block's own writes, and no output of
    other inputs: a save that lands meanwhile changes the inputs, and the
    receipt is left as it is, failing closed. :func:`store` itself still refuses
    while a translation has documents pending. *package_roots* are those given
    to :func:`inputs`.

    The caller must be the only writer of the build outputs during the block
    (LiveHTML's coordinator thread before serving starts); a concurrent writer
    of outputs, unlike one of inputs, is not detected.
    """
    certified = matches(config, codes, source)
    yield
    if certified and inputs(config, codes, package_roots) == source:
        store(config, codes, source)
