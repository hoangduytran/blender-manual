"""Opt-in mirror of the environment fields changed by authoritative MIHR."""

from contextlib import contextmanager
from enum import StrEnum
import fcntl
from hashlib import sha1, sha256
import json
import os
from pathlib import Path
import pickle
import re
import shutil
import stat
import sys
import tempfile
from threading import RLock
import time
import uuid

from common.constants import JSON_SUFFIX, RepeatableEnv
from common.durability import file_stamp, replace_file
from common.utils import canonical_json
from translations.git_commands import run_git
from common.constants import MS_PER_SECOND
from translations.mihr_keys import MASTER_DOCTREE_CACHE, TIMING_DECIMALS, PinKey
from translations.mihr_repository import (
    ALTERNATES, FILE_MODE, FILE_PROTOCOL_ENV, MaintenanceMetric, MihrRepository, build_key,
    valid_language,
)
from translations.private_git import (
    OID, ZERO, file_identity, fsync_path, owned_directory, owned_lock,
)


# Refs of the per-language stores before the single repository. Transitional
# (MIHR-REPOSITORY.md section 9.1): kept until no supported installation has
# a per-language store left, then removed with _migrate_legacy.
LEGACY_HEAD = 'refs/heads/environment'
LEGACY_PIN = 'refs/mihr/pin-'
# A receipt pin ref is <ref_prefix><PIN><commit>.
PIN = 'pin-'
# A save names its commit <ref_prefix><STAGING><random> while it runs, and
# writes Git's pack edges into a <build_dir>/<ENVIRONMENT_PACK_PREFIX>* folder.
STAGING = 'staging-'
ENVIRONMENT_PACK_PREFIX = '.environment-pack-'
PACK = re.compile(rb'pack-[0-9a-f]{40}\.pack(?=:)')
SCHEMA = 1
# Startup retention keeps every pin (owner 2026-12-19 23:25: no deletion by count, age or
# environment version). Pack count at which startup rewrites every pack into one.
RETENTION_PACKS = 128
# In-session compaction threshold (CP-2 Git policy comparison: every 16 saves kept the
# per-save cost flat at ~100 ms over 1,200 saves; each run ~100 ms, max 133 ms).
COMPACT_PACKS = 16
# Packs below this size are merged by in-session compaction (an environment
# commit's pack is a few kilobytes; a catalogue snapshot is megabytes).
SMALL_PACK_BYTES = 1 << 20
# Startup pack count above which the multi-pack lookup table is refreshed.
MAINTAIN_PACKS = 128
_NATIVE_IMPORT_LOCK = RLock()
# Files and folders of an environment commit's tree.
MANIFEST_FILE = 'manifest.json'
BASELINE_FILE = 'baseline.pickle'
DOCUMENTS_FOLDER = 'documents/'
REPEAT_FOLDER = 'repeat/'
# Leading hex digits of a record key used as its fan-out folder.
_FANOUT_DIGITS = 2
# A version-2 pack index: magic and version (8 bytes), then 256 four-byte fan-out counts.
_PACK_INDEX_MAGIC = b'\xfftOc'
_PACK_INDEX_PREAMBLE = 8
_FANOUT_ENTRIES = 256
_FANOUT_ENTRY_BYTES = 4
# ``git ls-tree`` entries an environment tree may hold: regular-file blobs.
_BLOB = 'blob'
_LS_TREE_FIELDS = 3
# ``git show-ref --exists`` status for a ref that does not exist.
_REF_ABSENT = 2
_ENVIRONMENT_FOLDERS = ('objects', 'objects/pack', 'refs', 'refs/heads')
_ENVIRONMENT_FILES = ('HEAD', 'config')


class WorkMetric(StrEnum):
    """Names of the measurements in :attr:`EnvironmentGit.work`.

    Logged as JSON (``... work {...}``) and parsed by bench scripts and
    evidence, so the values must keep their spelling.
    """

    LOCK_WAIT_MS = 'lock_wait_ms'
    READ_MS = 'read_ms'
    UNPICKLE_MS = 'unpickle_ms'
    RECORDS_MS = 'records_ms'
    REPEAT_MS = 'repeat_ms'
    REPEAT_ENCODED = 'repeat_encoded'
    REPEAT_REUSED = 'repeat_reused'
    LOGICAL_BYTES = 'logical_bytes'
    RECORDS = 'records'
    FAST_IMPORT_MS = 'fast_import_ms'
    FSYNC_MS = 'fsync_ms'
    NEW_OBJECTS = 'new_objects'
    PACK_BYTES = 'pack_bytes'
    INDEX_BYTES = 'index_bytes'
    REFS_MS = 'refs_ms'


class RetentionMetric(StrEnum):
    """Names in the report of :meth:`EnvironmentGit.retain` (with ``MaintenanceMetric``)."""

    PINS = 'pins'
    DAMAGED_COPIES = 'damaged_copies'
    ABANDONED_REMOVED = 'abandoned_removed'


class ManifestKey(StrEnum):
    """Fields of an environment commit's ``manifest.json`` (its identity first)."""

    SCHEMA = 'schema'
    CHECKOUT = 'checkout'
    BUILD = 'build'
    LANGUAGE = 'language'
    GENERATION = 'generation'
    NATIVE_SIGNATURE = 'native_signature'
    BASELINE_SHA256 = 'baseline_sha256'
    COMPILER = 'compiler'
    SERVING = 'serving'


def _ms(started: float) -> float:
    return round((time.perf_counter() - started) * MS_PER_SECOND, TIMING_DECIMALS)


def _pack_objects(index: Path) -> int:
    """Object count of a version-2 pack index (the last fan-out entry)."""
    with index.open('rb') as stream:
        header = stream.read(_PACK_INDEX_PREAMBLE + _FANOUT_ENTRIES * _FANOUT_ENTRY_BYTES)
    if header[:len(_PACK_INDEX_MAGIC)] != _PACK_INDEX_MAGIC:
        raise ValueError(f'Unexpected pack index format: {index.name}')
    return int.from_bytes(header[-_FANOUT_ENTRY_BYTES:], 'big')


def _hashed_name(doc) -> str:
    """``<fan-out>/<sha256>.json``: the file name of a document's record under its folder."""
    key = sha256(doc.encode()).hexdigest()
    return f'{key[:_FANOUT_DIGITS]}/{key}{JSON_SUFFIX}'


def _record_path(doc):
    return DOCUMENTS_FOLDER + _hashed_name(doc)


# REPEAT records as JSON in each environment commit (REPEAT-JSON.md §4): the
# English occurrence file and this language's translation file of every
# document with records, keyed like the freshness records. In the commit,
# they belong to exactly the generation, pins, retention and recovery of the
# environment beside them.
REPEAT_MANIFEST = REPEAT_FOLDER + MANIFEST_FILE
REPEAT_ENGLISH = REPEAT_FOLDER + 'english/'
REPEAT_TRANSLATIONS = REPEAT_FOLDER + 'translations/'


def _repeat_key(doc):
    return _hashed_name(doc)


def _blob_name(data: bytes) -> str:
    """The Git object name of *data* as a blob, without asking Git."""
    return sha1(b'blob %d\0' % len(data) + data).hexdigest()


def _stamp(path):
    info = path.lstat()
    is_regular_file = stat.S_ISREG(info.st_mode)
    if not is_regular_file or path.resolve(strict=True) != path:
        raise ValueError(f'Linked or non-regular environment file: {path}')
    return list(file_stamp(info))


def write_native_environment(env: object, target: str | os.PathLike) -> None:
    """Durably materialize the regular Sphinx pickle.

    The directory sync refuses a symbolic link in place of the doctree
    directory (``nofollow``), so a pickle recovered through a linked
    directory fails its caller.
    """
    replace_file(Path(target), lambda stream: pickle.dump(env, stream, pickle.HIGHEST_PROTOCOL),
                 prefix='.environment-', nofollow=True)


class EnvironmentGit:
    """Store verified timestamp changes in the installation's private MIHR repository.

    One language's environment history for one build root lives under
    ``refs/environment/<build>/<lang>`` (its HEAD) and
    ``refs/mihr/<build>/<lang>/`` (receipt pins and staging refs) in the single
    repository of :class:`~translations.mihr_repository.MihrRepository`. A
    store from the earlier one-repository-per-language layout
    (``<build dir>/<lang>.git``) is migrated on first use and kept aside as
    ``.<lang>.git.migrated-<id>``.

    Synchronization strategy: every operation holds the repository lock
    shared and this store's language lock (``<build dir>/.<lang>.lock``), in
    that order. Retention, repair and the removal of stale temporary packs
    hold the repository lock exclusively, because they delete or replace
    objects every store shares, and they take it only after a check under
    the shared lock finds work to do. Merging small packs holds the shared
    lock plus the repository's maintenance lock, so it runs beside writers.

    The native environment and compiler receipt still control LiveHTML
    recovery. This mirror allows measuring the substitute persistence path.
    """

    def __init__(self, parent: Path, checkout: Path, build_root: Path, language: str):
        self.language = valid_language(language)
        # The repository validates the parent against the checkout; only the
        # build root is this store's own concern.
        self.store = MihrRepository(parent, checkout)
        self.parent = self.store.parent
        build_root = Path(build_root).resolve(strict=True)
        overlaps_build_root = self.parent.is_relative_to(build_root) or build_root.is_relative_to(self.parent)
        if overlaps_build_root:
            raise ValueError('The private Git parent must be separate from the build root')
        self.identity = {ManifestKey.SCHEMA.value: SCHEMA,
                         ManifestKey.CHECKOUT.value: file_identity(self.store.checkout),
                         ManifestKey.BUILD.value: file_identity(build_root), ManifestKey.LANGUAGE.value: language}
        self.checkout_dir = self.store.home
        build_name = build_key(build_root)
        self.build_dir = self.checkout_dir / (build_root.name + '-' + build_name)
        self.repo = self.store.repo
        self.head_ref = f'refs/environment/{build_name}/{language}'
        self.ref_prefix = f'refs/mihr/{build_name}/{language}/'
        self.legacy = self.build_dir / f'{language}.git'
        self.lock_file = self.build_dir / f'.{language}.lock'
        # Measurements of the last operation (owner 17:19 UTC): times in ms,
        # sizes in bytes as Python sees them (not physical disk I/O).
        self.work = {}

    def _git(self, *args, data=None, check=True, env=None, config=()):
        return run_git(self.repo, args, config=('fastimport.unpackLimit=0', *config), data=data, check=check, env=env)

    @contextmanager
    def _locked(self, *, repair=False, exclusive=False):
        self.work = {}
        waiting = time.perf_counter()
        with self.store.locked(exclusive=exclusive or repair):
            owned_directory(self.build_dir, create=True, private=True)
            with owned_lock(self.lock_file, fcntl.LOCK_EX):
                self.work[WorkMetric.LOCK_WAIT_MS] = _ms(waiting)
                try:
                    self._check_layout()
                except (OSError, ValueError, RuntimeError):
                    if not repair:
                        raise
                    # Ownership or layout is wrong: nothing is read from it.
                    self.store.salvage(readable=False)
                    self._check_layout()
                else:
                    if repair and self._fsck_failed():
                        self.store.salvage()
                        self._check_layout()
                self._migrate_legacy()
                yield

    def _fsck_failed(self) -> bool:
        """Whether ``git fsck`` finds the repository damaged."""
        return bool(self._git('fsck', '--full', '--no-dangling', check=False).returncode)

    def _check_layout(self):
        owned_directory(self.repo, private=True)
        for folder in _ENVIRONMENT_FOLDERS:
            owned_directory(self.repo / folder)
        for file in _ENVIRONMENT_FILES:
            _stamp(self.repo / file)
        if os.path.lexists(self.repo / ALTERNATES):
            raise ValueError('Object alternates are invalid for a private environment repository')

    def _migrate_legacy(self):
        """Move a per-language store's history into the single repository once.

        Fetches its HEAD and receipt pins under this store's refs (object IDs
        are unchanged, so receipts stay valid), then renames the old store
        aside; it is never deleted.

        Resumable: if a run was interrupted after the fetch and before the
        rename, both histories exist. When the single repository holds
        exactly the old store's refs at the same commits, the rename is
        completed. Any difference is refused, never resolved by choosing one.

        Transitional: removed with :data:`LEGACY_HEAD` and :data:`LEGACY_PIN`
        once no supported installation has a per-language store and the owner
        approves (MIHR-REPOSITORY.md section 9.1).
        """
        has_legacy_store = self.legacy.is_dir() and not self.legacy.is_symlink()
        if not has_legacy_store:
            return
        expected = self._migrated_names(self._refs(self.legacy, LEGACY_HEAD, LEGACY_PIN))
        current = self._refs(self.repo, self.head_ref, self.ref_prefix)
        if current:
            if current != expected:
                raise ValueError(f'Both {self.legacy} and {self.head_ref} hold environment history, and they '
                                 f'differ ({len(expected)} and {len(current)} refs); refusing to choose one')
            self._retire_legacy(len(expected), resumed=True)
            return
        refspecs = [f'+{LEGACY_HEAD}:{self.head_ref}'] if self.head_ref in expected else []
        if len(expected) > len(refspecs):
            refspecs.append(f'+{LEGACY_PIN}*:{self.ref_prefix}{PIN}*')
        if refspecs:
            self._git('fetch', '--quiet', '--no-tags', '--no-write-fetch-head', '--no-auto-gc',
                      str(self.legacy), *refspecs, config=('protocol.file.allow=always',),
                      env=dict(FILE_PROTOCOL_ENV))
            self._sync_refs(pins=True)
        if self._refs(self.repo, self.head_ref, self.ref_prefix) != expected:
            raise RuntimeError(f'Migrating {self.legacy} did not reproduce its refs; the old store is kept')
        self._retire_legacy(len(expected), resumed=False)

    @staticmethod
    def _refs(git_dir: Path, *prefixes: str) -> dict[str, str]:
        """``{ref name: commit}`` of the refs in *git_dir* whose names start with one of *prefixes*."""
        listed = run_git(git_dir, ('for-each-ref', '--format=%(refname) %(objectname)'))
        refs = dict(line.split(' ', 1) for line in listed.stdout.decode().splitlines())
        return {name: commit for name, commit in refs.items() if name.startswith(prefixes)}

    def _migrated_names(self, legacy: dict[str, str]) -> dict[str, str]:
        """The old store's refs under the names they get in the single repository."""
        named = {}
        for name, commit in legacy.items():
            if name == LEGACY_HEAD:
                named[self.head_ref] = commit
            elif name.startswith(LEGACY_PIN):
                named[self.ref_prefix + PIN + name[len(LEGACY_PIN):]] = commit
        return named

    def _retire_legacy(self, count: int, *, resumed: bool) -> None:
        """Rename the migrated old store aside (never deleted) and sync its directory."""
        saved = self.legacy.with_name(f'.{self.legacy.name}.migrated-{uuid.uuid4().hex}')
        os.rename(self.legacy, saved)
        fsync_path(self.build_dir, directory=True)
        verb = 'resumed migration of' if resumed else 'migrated'
        print(f'LiveHTML environment Git {verb} {self.legacy} into {self.repo} ({count} refs); kept {saved}',
              flush=True)

    def _sync_refs(self, *, pins=False):
        """Sync the directories of the HEAD ref (and the pins).

        Git itself flushes each ref file it writes (``core.fsync=all``, see
        ``git_commands.GIT_CONFIG``) but not the directory that names it.
        """
        head = self.repo / self.head_ref
        if head.exists():
            fsync_path(head.parent, directory=True)
        pin_directory = self.repo / self.ref_prefix.rstrip('/')
        if pins and pin_directory.exists():
            fsync_path(pin_directory, directory=True)

    def _set_aside_history(self) -> None:
        """Move this language's unreadable environment history aside, leaving every other history alone.

        Called with the repository lock held exclusively, after the repository
        itself validated. The refs are renamed under
        ``refs/damaged/<build>/<lang>/<stamp>/`` (kept, never deleted), so
        bootstrap re-anchors this language to native Sphinx. If the refs
        cannot be moved, the repository is salvaged instead.
        """
        stamp = uuid.uuid4().hex
        aside = f'refs/damaged/{self.ref_prefix.removeprefix("refs/mihr/")}{stamp}/'
        try:
            for name, commit in self._refs(self.repo, self.head_ref, self.ref_prefix).items():
                self._git('update-ref', aside + name.removeprefix('refs/'), commit, ZERO)
                self._git('update-ref', '-d', name, commit)
            if self._ref_status(self.head_ref) != _REF_ABSENT:
                raise RuntimeError(f'{self.head_ref} could not be moved aside')
        except RuntimeError:
            self.store.salvage()
            return
        self._sync_refs(pins=True)
        # Deleting a packed ref rewrites packed-refs (renamed into the repository directory).
        fsync_path(self.repo, directory=True)
        print(f'LiveHTML set aside the {self.language} environment history under {aside}', flush=True)

    def _head(self):
        result = self._git('show-ref', '--verify', '--hash', self.head_ref, check=False)
        if result.returncode:
            # An absent ref is possible only in a newly initialized store.
            if self._ref_status(self.head_ref) == _REF_ABSENT:
                return ZERO
            raise RuntimeError(f'Cannot read the private environment ref: {result.stderr.decode().strip()}')
        return self._oid(result.stdout.decode().strip())

    def _ref_status(self, ref: str) -> int:
        """The status of ``git show-ref --exists`` for *ref* (:data:`_REF_ABSENT` when it does not exist)."""
        return self._git('show-ref', '--exists', ref, check=False).returncode

    @staticmethod
    def _oid(value):
        if not OID.fullmatch(value):
            raise ValueError('Expected a complete environment Git commit SHA')
        return value

    def _blobs(self, revision, paths):
        revision = self._oid(revision)
        request = b''.join(f'{revision}:{path}\n'.encode() for path in paths)
        output = self._git('cat-file', '--batch', data=request).stdout
        offset = 0
        for path in paths:
            # Use offsets for batch reads to avoid repeatedly copying the suffix.
            end = output.find(b'\n', offset)
            if end < 0:
                raise ValueError(f'Incomplete Git blob header for {path}')
            line = output[offset:end].split()
            is_blob_header = len(line) == _LS_TREE_FIELDS and line[1] == _BLOB.encode()
            if not is_blob_header:
                raise ValueError(f'Missing environment record: {path}')
            begin, size = end + 1, int(line[2])
            offset = begin + size + 1
            if output[offset - 1:offset] != b'\n':
                raise ValueError(f'Incomplete Git blob for {path}')
            yield output[begin:offset - 1]

    def _verify_manifest(self, document):
        is_this_store = (isinstance(document, dict)
                         and all(document.get(key) == value for key, value in self.identity.items()))
        if not is_this_store:
            raise ValueError('Incompatible private environment repository identity')
        has_generation = type(document.get(ManifestKey.GENERATION)) is int
        has_native_signature = isinstance(document.get(ManifestKey.NATIVE_SIGNATURE), list)
        if not (has_generation and has_native_signature):
            raise ValueError('Invalid private environment manifest')
        return document

    def _manifest(self, revision):
        return self._verify_manifest(json.loads(next(self._blobs(revision, [MANIFEST_FILE]))))

    def _load_native(self, contents):
        # The watcher does not execute conf.py. Native Sphinx pickles can
        # contain objects from extensions that conf.py adds to sys.path.
        with _NATIVE_IMPORT_LOCK:
            sys.path.insert(0, self._extensions)
            try:
                return pickle.loads(contents)
            finally:
                sys.path.remove(self._extensions)

    @property
    def _extensions(self) -> str:
        """The checkout's Sphinx extensions (the record classes and the REPEAT codec)."""
        return str(Path(self.identity[ManifestKey.CHECKOUT][0]) / 'build_files' / 'extensions')

    def _has_commit(self, revision) -> bool:
        """Whether the repository holds *revision* as a commit."""
        return not self._git('cat-file', '-e', f'{revision}^{{commit}}', check=False).returncode

    def _publish(self, revision, parent):
        self._git('update-ref', '--no-deref', self.head_ref, revision, parent)
        self._sync_refs()

    def _commit(self, parent, manifest, records, *, replace=False, expected_head=None, retain=False, reused=(),
                removed=()):
        staging_ref = f'{self.ref_prefix}{STAGING}{uuid.uuid4().hex}'
        title = f"Environment generation {manifest[ManifestKey.GENERATION]}".encode()
        body = [
            f'commit {staging_ref}\nmark :1\ncommitter Manual LiveHTML <livehtml@localhost> '
            f'{int(time.time())} +0000\n'.encode(), f'data {len(title)}\n'.encode(), title + b'\n',
        ]
        if parent != ZERO:
            body.append(f'from {parent}\n'.encode())
        if replace:
            body.append(b'deleteall\n')
        body.extend(f'D {path}\n'.encode() for path in removed)
        for path, contents in [(MANIFEST_FILE, canonical_json(manifest)), *records]:
            body.extend([f'M 100644 inline {path}\ndata {len(contents)}\n'.encode(), contents, b'\n'])
        # Files kept from the parent tree under ``deleteall``, by blob name.
        body.extend(f'M 100644 {self._oid(oid)} {path}\n'.encode() for path, oid in reused)
        body.extend([b'\nget-mark :1\n', b'done\n'])

        stream = b''.join(body)
        self.work.update({WorkMetric.LOGICAL_BYTES: len(stream), WorkMetric.RECORDS: len(records) + 1})
        with tempfile.TemporaryDirectory(prefix=ENVIRONMENT_PACK_PREFIX, dir=self.build_dir) as tmp:
            edges = Path(tmp) / 'edges'
            try:
                started = time.perf_counter()
                result = self._git('fast-import', '--quiet', '--done', '--depth=0',
                                   f'--export-pack-edges={edges}', data=stream)
                # Hashing, object construction, compression and the pack write.
                self.work[WorkMetric.FAST_IMPORT_MS] = _ms(started)
                revision = self._oid(result.stdout.decode().strip())
                pack_names = PACK.findall(edges.read_bytes())
                # No pack: every object already existed (an identical commit made in the
                # same second, such as a re-anchor after its history was set aside).
                if not pack_names and not self._has_commit(revision):
                    raise RuntimeError('Git did not report the pack containing the environment commit')
                packs = self.repo / 'objects' / 'pack'
                payload_bytes = objects = pack_bytes = 0
                started = time.perf_counter()
                for name in pack_names:
                    pack = packs / name.decode()
                    index = pack.with_suffix('.idx')
                    # Git flushed the pack and its index (core.fsync=all);
                    # their directory is synced below.
                    for path in (pack, index):
                        payload_bytes += path.stat().st_size
                    pack_bytes += pack.stat().st_size
                    objects += _pack_objects(index)
                fsync_path(packs, directory=True)
                self.work.update({WorkMetric.FSYNC_MS: _ms(started), WorkMetric.NEW_OBJECTS: objects,
                                  WorkMetric.PACK_BYTES: pack_bytes,
                                  WorkMetric.INDEX_BYTES: payload_bytes - pack_bytes})
                started = time.perf_counter()
                self._publish(revision, parent if expected_head is None else expected_head)
                if retain:
                    ref = self.ref_prefix + PIN + revision
                    self._git('update-ref', '--no-deref', ref, revision, ZERO)
                    fsync_path(self.repo / ref.rsplit('/', 1)[0], directory=True)
                self.work[WorkMetric.REFS_MS] = _ms(started)
            finally:
                # A process exit may leave a staging ref. No reader uses it.
                self._git('update-ref', '-d', staging_ref, check=False)
        return revision, payload_bytes

    def bootstrap(self, native_path: str | os.PathLike, *, repair: bool = False) -> tuple[str, int]:
        """Reuse a verified baseline or re-anchor stale state to native Sphinx."""
        native_path = Path(native_path)
        with self._locked(repair=repair):
            try:
                parent = self._head()
                prior = self._manifest(parent) if parent != ZERO else None
            except (RuntimeError, ValueError):
                if not repair:
                    raise
                self._set_aside_history()
                parent, prior = ZERO, None
            stamp = _stamp(native_path)
            is_current_baseline = bool(prior) and prior[ManifestKey.NATIVE_SIGNATURE] == stamp
            if is_current_baseline:
                self._git('cat-file', '-e', f'{parent}:{BASELINE_FILE}')
                return parent, 0
            started = time.perf_counter()
            native = native_path.read_bytes()
            if _stamp(native_path) != stamp:
                raise RuntimeError('Native environment changed during bootstrap')
            self.work[WorkMetric.READ_MS] = _ms(started)
            started = time.perf_counter()
            env = self._load_native(native)
            self.work[WorkMetric.UNPICKLE_MS] = _ms(started)
            started = time.perf_counter()
            digest = sha256(native).hexdigest()
            records = [(_record_path(doc), canonical_json([doc, timestamp])) for doc, timestamp in env.all_docs.items()]
            self.work[WorkMetric.RECORDS_MS] = _ms(started)
            started = time.perf_counter()
            repeat, reused = self._repeat_files(env, parent if prior else None)
            self.work[WorkMetric.REPEAT_MS] = _ms(started)
            manifest = {**self.identity,
                        ManifestKey.GENERATION.value: prior[ManifestKey.GENERATION] + 1 if prior else 0,
                        ManifestKey.NATIVE_SIGNATURE.value: stamp, ManifestKey.BASELINE_SHA256.value: digest,
                        ManifestKey.COMPILER.value: None, ManifestKey.SERVING.value: None}
            return self._commit(parent, manifest, [(BASELINE_FILE, native), *records, *repeat], replace=True,
                                reused=reused)

    def _tree(self, revision, *prefixes):
        """``{path: blob name}`` of *revision*'s files under *prefixes*."""
        entries = {}
        output = self._git('ls-tree', '-r', '-z', self._oid(revision), '--', *prefixes).stdout
        for line in output.split(b'\0'):
            if line:
                meta, path = line.decode().split('\t', 1)
                mode, kind, name = meta.split()
                is_file_blob = mode == FILE_MODE and kind == _BLOB
                if not is_file_blob or not OID.fullmatch(name):
                    raise ValueError(f'Unexpected environment tree entry: {path}')
                entries[path] = name
        return entries

    def _repeat_files(self, env, parent):
        """``(files to write, files kept from *parent*)`` of the REPEAT JSON of *env*.

        Only documents re-read since *parent* are encoded: a document whose
        freshness record and REPEAT files the parent already holds keeps
        their blobs. English (no records) writes none.
        """
        store = getattr(env, RepeatableEnv.RECORDS.value, None)
        if not store:
            return [], []
        with _NATIVE_IMPORT_LOCK:
            sys.path.insert(0, self._extensions)
            try:
                from repeatable_json import REPEAT_JSON_SCHEMA_VERSION, encode_document
            finally:
                sys.path.remove(self._extensions)
        manifest = canonical_json(dict(schema=REPEAT_JSON_SCHEMA_VERSION))
        stored = self._tree(parent, DOCUMENTS_FOLDER, REPEAT_FOLDER) if parent else {}
        current = stored.get(REPEAT_MANIFEST) == _blob_name(manifest)
        written, reused = [(REPEAT_MANIFEST, manifest)], []
        for doc in sorted(store):
            has_read_records = bool(store[doc]) and doc in env.all_docs
            if not has_read_records:
                continue
            key = _repeat_key(doc)
            paths = (REPEAT_ENGLISH + key, REPEAT_TRANSLATIONS + key)
            fresh = stored.get(_record_path(doc)) == _blob_name(canonical_json([doc, env.all_docs[doc]]))
            is_stored = all(path in stored for path in paths)
            if current and fresh and is_stored:
                reused.extend((path, stored[path]) for path in paths)
            else:
                written.extend(zip(paths, encode_document(doc, self.language, store[doc])))
        self.work.update({WorkMetric.REPEAT_ENCODED: _document_count(written, manifest=True),
                          WorkMetric.REPEAT_REUSED: _document_count(reused)})
        return written, reused

    def _repeat_changed(self, parent, repeat):
        """``(files to write, paths to delete)``: the REPEAT JSON of a MIHR commit's changed documents.

        Every commit that writes a document's freshness record writes its
        REPEAT files too: the records MIHR checked against the doctree it
        published (``mihr_authoritative.verified_repeat`` refuses a page
        published without the check). A bootstrap reuses the files of a page
        whose freshness record is unchanged, so they always come from a
        checked or a native read, at a cost proportional to the change.
        """
        if repeat is None:
            return [], []
        with _NATIVE_IMPORT_LOCK:
            sys.path.insert(0, self._extensions)
            try:
                from repeatable_json import REPEAT_JSON_SCHEMA_VERSION, encode_document
            finally:
                sys.path.remove(self._extensions)
        manifest = canonical_json(dict(schema=REPEAT_JSON_SCHEMA_VERSION))
        written, removed = [(REPEAT_MANIFEST, manifest)], []
        stored = self._tree(parent, REPEAT_FOLDER)
        if stored.get(REPEAT_MANIFEST) not in (None, _blob_name(manifest)):
            raise ValueError('The REPEAT schema of the parent environment commit differs')
        for doc, records in sorted(repeat.items()):
            paths = (REPEAT_ENGLISH + _repeat_key(doc), REPEAT_TRANSLATIONS + _repeat_key(doc))
            if records:
                written.extend(zip(paths, encode_document(doc, self.language, records)))
            else:
                removed.extend(path for path in paths if path in stored)
        self.work[WorkMetric.REPEAT_ENCODED] = _document_count(written, manifest=True)
        return written, removed

    def repeat_records(self, revision: str) -> dict:
        """``{document: records}`` of the REPEAT JSON of environment commit *revision*."""
        with self._locked():
            self._manifest(revision)
            entries = self._tree(revision, REPEAT_FOLDER)
            english = sorted(path for path in entries if path.startswith(REPEAT_ENGLISH))
            translated_keys = sorted(path.removeprefix(REPEAT_TRANSLATIONS) for path in entries
                                     if path.startswith(REPEAT_TRANSLATIONS))
            if translated_keys != [path.removeprefix(REPEAT_ENGLISH) for path in english]:
                raise ValueError('A REPEAT document lacks its English or translation file')
            paths = [*english, *(REPEAT_TRANSLATIONS + path.removeprefix(REPEAT_ENGLISH) for path in english)]
            contents = dict(zip(paths, self._blobs(revision, paths))) if paths else {}
        with _NATIVE_IMPORT_LOCK:
            sys.path.insert(0, self._extensions)
            try:
                from repeatable_json import decode_document
            finally:
                sys.path.remove(self._extensions)
        records = {}
        for path in english:
            key = path.removeprefix(REPEAT_ENGLISH)
            doc, decoded = decode_document(contents[path], contents[REPEAT_TRANSLATIONS + key], self.language)
            if _repeat_key(doc) != key:
                raise ValueError(f'The REPEAT files of {doc} are stored under another key')
            records[doc] = decoded
        return records

    def update(self, before: str, after: str, changed: dict, *, compiler: dict | None,
               serving: str | None = None, repeat: dict | None = None) -> tuple[str, int]:
        """Commit existing documents' new freshness from the already verified MIHR proof.

        *repeat* (``{document: records}``, ``mihr_authoritative.verified_repeat``) gives the
        changed documents' REPEAT records, encoded into the same commit.
        """
        with self._locked():
            parent = self._head()
            if parent == ZERO:
                raise ValueError('The private Git baseline is missing')
            prior = self._manifest(parent)
            if prior[ManifestKey.NATIVE_SIGNATURE] != before:
                raise ValueError('Native environment changed outside the private Git history')
            manifest = {**prior, ManifestKey.GENERATION.value: prior[ManifestKey.GENERATION] + 1,
                        ManifestKey.NATIVE_SIGNATURE.value: after, ManifestKey.COMPILER.value: compiler,
                        ManifestKey.SERVING.value: serving}
            written, removed = self._repeat_changed(parent, repeat)
            return self._commit(parent, manifest, [*self._changed_records(parent, changed), *written],
                                removed=removed)

    def _changed_records(self, parent, changed):
        if not changed:
            raise ValueError('At least one changed document is required')
        paths = [_record_path(doc) for doc in changed]
        records = []
        for (doc, timestamp), path, record in zip(changed.items(), paths, self._blobs(parent, paths), strict=True):
            recorded, previous = json.loads(record)
            is_newer_record = recorded == doc and type(timestamp) is int and previous < timestamp
            if not is_newer_record:
                raise ValueError(f'Invalid environment freshness for {doc}')
            records.append((path, canonical_json([doc, timestamp])))
        return records

    def commit_authoritative(self, pin: dict | None, native_signature: str, changed: dict, *,
                             compiler: dict, serving: str | None, repeat: dict | None = None) -> tuple[str, int]:
        """Use the acknowledged parent even if a failed transaction advanced HEAD.

        *repeat* as for :meth:`update`.
        """
        with self._locked():
            head = self._head()
            parent = pin[PinKey.REVISION] if pin is not None else head
            if parent == ZERO:
                raise ValueError('The private Git baseline is missing')
            prior = self._manifest(parent)
            if pin is not None:
                if prior[ManifestKey.COMPILER] != pin[PinKey.COMPILER]:
                    raise ValueError('The environment commit differs from the receipt pin')
            else:
                matches_native = native_signature is not None and prior[ManifestKey.NATIVE_SIGNATURE] == native_signature
                if not matches_native:
                    raise ValueError('The Git baseline does not match the native environment')
            manifest = {**prior, ManifestKey.GENERATION.value: prior[ManifestKey.GENERATION] + 1,
                        ManifestKey.NATIVE_SIGNATURE.value: [], ManifestKey.COMPILER.value: compiler,
                        ManifestKey.SERVING.value: serving}
            written, removed = self._repeat_changed(parent, repeat)
            return self._commit(parent, manifest, [*self._changed_records(parent, changed), *written],
                                expected_head=head, retain=True, removed=removed)

    def verify_authoritative(self, pin: dict, freshness: dict | None = None) -> None:
        """Verify the exact retained commit and, for a new proof, its changed records."""
        with self._locked():
            revision = self._oid(pin[PinKey.REVISION])
            if self._git('show-ref', '--verify', '--hash', self.ref_prefix + PIN + revision).stdout.strip() != revision.encode():
                raise ValueError('The receipt commit is no longer retained')
            records = {_record_path(doc): [doc, stamp] for doc, stamp in (freshness or {}).items()}
            manifest, *values = map(json.loads, self._blobs(revision, [MANIFEST_FILE, *records]))
            self._verify_manifest(manifest)
            matches_proof = manifest[ManifestKey.COMPILER] == pin[PinKey.COMPILER] and values == list(records.values())
            if not matches_proof:
                raise ValueError('The environment commit does not match the render proof')

    def retain_revision(self, revision: str) -> list:
        """Keep a native baseline commit under a pin ref; return its native signature."""
        with self._locked():
            revision = self._oid(revision)
            manifest = self._manifest(revision)
            if not manifest[ManifestKey.NATIVE_SIGNATURE]:
                raise ValueError('Only a native baseline commit can be a completed environment')
            ref = self.ref_prefix + PIN + revision
            if self._git('show-ref', '--verify', '--hash', ref, check=False).stdout.strip() != revision.encode():
                self._git('update-ref', '--no-deref', ref, revision, ZERO)
                fsync_path(self.repo / ref.rsplit('/', 1)[0], directory=True)
            return manifest[ManifestKey.NATIVE_SIGNATURE]

    def verify_completed(self, pin: dict) -> None:
        """Verify a completed pin: the retained native baseline commit it names."""
        with self._locked():
            revision = self._oid(pin[PinKey.REVISION])
            if self._git('show-ref', '--verify', '--hash', self.ref_prefix + PIN + revision,
                         check=False).stdout.strip() != revision.encode():
                raise ValueError('The completed environment commit is no longer retained')
            manifest = self._manifest(revision)
            self._verify_manifest(manifest)
            if manifest[ManifestKey.NATIVE_SIGNATURE] != pin[PinKey.NATIVE_SIGNATURE]:
                raise ValueError('The completed environment commit does not match its pin')

    def recover(self, revision: str) -> object:
        """Read one explicitly selected committed state after restart or rollback."""
        manifest = self._manifest(revision)
        baseline = next(self._blobs(revision, [BASELINE_FILE]))
        if sha256(baseline).hexdigest() != manifest[ManifestKey.BASELINE_SHA256]:
            raise ValueError('Native environment baseline checksum mismatch')
        env = self._load_native(baseline)
        paths = [_record_path(doc) for doc in env.all_docs]
        for doc, raw in zip(env.all_docs, self._blobs(revision, paths), strict=True):
            name, timestamp = json.loads(raw)
            is_record_of_doc = name == doc and type(timestamp) is int
            if not is_record_of_doc:
                raise ValueError(f'Incompatible timestamp for {doc}')
            env.all_docs[doc] = timestamp
        if manifest[ManifestKey.COMPILER] is not None:
            env.__dict__.pop(MASTER_DOCTREE_CACHE, None)
        return env

    def materialize(self, revision: str, target: str | os.PathLike) -> None:
        """Create a native pickle on demand, synchronizing its file and directory."""
        with self._locked():
            write_native_environment(self.recover(revision), target)

    def _language_refs(self, kind: str = '') -> dict[str, str]:
        """This language's refs named ``<ref_prefix><kind>...``: ``{name: commit}``."""
        listed = self._git('for-each-ref', '--format=%(refname) %(objectname)', self.ref_prefix).stdout.decode()
        refs = {}
        for line in listed.splitlines():
            name, revision = line.split()
            if name.startswith(self.ref_prefix + kind):
                refs[name] = self._oid(revision)
        return refs

    def _retention_needed(self, protected, minimum_packs):
        """Under the shared lock: check the protected commits; the pin count, whether to repack, staging refs."""
        with self._locked():
            refs = self._language_refs()
            pins = {name: commit for name, commit in refs.items() if name.startswith(self.ref_prefix + PIN)}
            missing = protected - set(pins.values()) - {self._head()}
            if missing:
                raise ValueError(f'Protected environment commits are not retained: {sorted(missing)}')
            repack = len(self.store.pack_files()) >= minimum_packs
            has_staging = any(name.startswith(self.ref_prefix + STAGING) for name in refs)
            return len(pins), repack, has_staging

    def _pack_edge_folders(self) -> list[Path]:
        """The real folders named :data:`ENVIRONMENT_PACK_PREFIX` in this build's private folder."""
        return [path for path in self.build_dir.glob(ENVIRONMENT_PACK_PREFIX + '*')
                if path.is_dir() and not path.is_symlink()]

    def _discard_abandoned(self, has_staging: bool) -> int:
        """Remove the staging refs and pack-edge folders of killed saves; the count removed.

        Ownership: this language's ``<ref_prefix>staging-*`` refs, and
        ``.environment-pack-*`` folders in this build's private folder.
        Liveness: a save holds the shared repository lock for the whole life
        of both (:meth:`_commit`), so under the exclusive lock no save runs
        and every one found is abandoned. A staging ref keeps its objects
        until then (``MihrRepository.collect_unreachable``). Detected under
        the shared lock (:meth:`_retention_needed`) and by a listing; the
        exclusive lock is taken only when there is something to remove.
        """
        if not (has_staging or self._pack_edge_folders()):
            return 0
        with self._locked(exclusive=True):
            staging = self._language_refs(STAGING)
            if staging:
                self._git('update-ref', '--no-deref', '--stdin',
                          data=''.join(f'delete {name} {commit}\n' for name, commit in staging.items()).encode())
                self._sync_refs(pins=True)
            removed, failed = 0, []
            for folder in self._pack_edge_folders():
                try:
                    shutil.rmtree(folder)
                except FileNotFoundError:
                    continue
                except OSError as exc:   # kept for the next startup; never fails the startup
                    failed.append(f'{folder}: {exc}')
                    continue
                removed += 1
            if removed:
                fsync_path(self.build_dir, directory=True)
            if failed:
                print(f'LiveHTML environment Git kept {len(failed)} abandoned pack folder(s) it could not remove: '
                      + '; '.join(failed), flush=True)
            return len(staging) + removed

    def _verify_retained(self, revisions):
        """Every *revision* (and HEAD) still reads after maintenance rewrote the packs."""
        with self._locked():
            for revision in {*revisions, self._head()}:
                if revision != ZERO:
                    self._manifest(revision)

    def retain(self, protected: tuple = (), *, minimum_packs: int = RETENTION_PACKS) -> dict | None:
        """Maintain the store at startup while keeping every pin and all history.

        No pin ref is deleted (owner 2026-12-19 23:25: completed recovery
        points are kept whatever their number, age or environment version).
        Every revision in *protected* (the live receipt pin and the completed
        pin) must still be retained; otherwise :class:`ValueError`. The
        repository's maintenance owner then packs loose refs into Git's
        ``packed-refs`` (:meth:`MihrRepository.pack_refs`) and, once there are
        *minimum_packs* packs, rewrites every
        pack into one (:meth:`MihrRepository.collect_unreachable`), dropping
        only objects no ref reaches, such as an interrupted transaction's.
        Storage is not bounded: every pinned commit and its history stay.
        Damaged copies are reported, never deleted. Call only while no
        renderer reads the store. Returns ``None`` when there was nothing to
        do, else the report (:class:`RetentionMetric`, ``MaintenanceMetric``).

        Whether there is work is decided first under the shared lock; the
        exclusive lock, which waits for every writer of the shared repository,
        is taken only when there is (sessions qualification: unconditional
        exclusive locking delayed startup by up to 1.9 s).
        """
        protected = {self._oid(revision) for revision in protected}
        pins, repack, has_staging = self._retention_needed(protected, minimum_packs)
        # Stale Git lock files first: one on packed-refs would block deleting a packed staging ref.
        temporary = self.store.remove_stale_temporaries()
        abandoned = self._discard_abandoned(has_staging)
        packed = self.store.pack_refs()
        if not (packed or repack or temporary or abandoned):
            return None
        collected = self.store.collect_unreachable() if repack else {}
        self._verify_retained(protected)
        damaged = sorted(self.checkout_dir.glob(f'.{self.repo.name}.damaged-*'))
        removed = MaintenanceMetric.TEMPORARY_FILES_REMOVED.value
        return {RetentionMetric.PINS.value: pins, MaintenanceMetric.LOOSE_REFS_PACKED.value: packed,
                RetentionMetric.ABANDONED_REMOVED.value: abandoned,
                RetentionMetric.DAMAGED_COPIES.value: len(damaged),
                **collected, removed: temporary}

    def compact(self, *, minimum_packs: int = COMPACT_PACKS) -> dict | None:
        """Bound the pack count during a session without retiring history.

        Delegates to the repository's maintenance owner: stale temporary pack
        files are removed (:meth:`MihrRepository.remove_stale_temporaries`) and
        packs below :data:`SMALL_PACK_BYTES` are merged once *minimum_packs* of
        them exist (:meth:`MihrRepository.merge_small_packs`). HEAD is then
        read back.
        """
        started = time.perf_counter()
        removed = self.store.remove_stale_temporaries()
        merged = self.store.merge_small_packs(minimum_packs=minimum_packs, smaller_than=SMALL_PACK_BYTES)
        if merged is None:
            return None
        self._verify_retained(())
        return {**merged, MaintenanceMetric.TEMPORARY_FILES_REMOVED.value: removed, MaintenanceMetric.MS.value: _ms(started)}

    def maintain(self, *, minimum_packs: int = MAINTAIN_PACKS) -> bool:
        """Refresh the pack lookup table at startup without retiring history."""
        return self.store.refresh_pack_index(minimum_packs=minimum_packs)


def _document_count(files: list, *, manifest: bool = False) -> int:
    """Documents in a list of REPEAT files: an English and a translation file each, after the manifest."""
    return (len(files) - int(manifest)) // len((REPEAT_ENGLISH, REPEAT_TRANSLATIONS))


def native_signature(path: str | os.PathLike) -> list:
    """The signature of a native environment pickle, as a baseline commit records it."""
    return _stamp(Path(path))


def for_language(config: object, code: str) -> 'EnvironmentGit':
    """Open the environment history of one language in the installation's MIHR repository."""
    return EnvironmentGit(config.path_for_private_git_livehtml, config.project_root, config.build_root, code)

