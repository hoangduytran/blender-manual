"""Opt-in mirror of the environment fields changed by authoritative MIHR."""

from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import pickle
import re
import stat
import subprocess
import sys
import tempfile
from threading import RLock
import time
import uuid

from translations.mihr_repository import MihrRepository
from translations.private_git import (
    OID, ZERO, _git_env, _identity, _json, _owned_directory, _sync, timed_flock,
)


# Refs of the per-language stores before the single repository (migrated).
LEGACY_HEAD = 'refs/heads/environment'
LEGACY_PIN = 'refs/mihr/pin-'
GIT_TIMEOUT_SECONDS = 90
PACK = re.compile(rb'pack-[0-9a-f]{40}\.pack(?=:)')
SCHEMA = 1
# Startup retention: receipt pins kept, and pack count that forces a rewrite.
RETAINED_PINS = 64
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


def _record_path(doc):
    key = sha256(doc.encode()).hexdigest()
    return f'documents/{key[:2]}/{key}.json'


def _stamp(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or path.resolve(strict=True) != path:
        raise ValueError(f'Linked or non-regular environment file: {path}')
    return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]


def write_native_environment(env: object, target: str | os.PathLike) -> None:
    """Durably materialize the regular Sphinx pickle."""
    target = Path(target)
    fd, name = tempfile.mkstemp(prefix='.environment-', dir=target.parent)
    stage = Path(name)
    try:
        with os.fdopen(fd, 'wb') as stream:
            pickle.dump(env, stream, pickle.HIGHEST_PROTOCOL)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(stage, target)
        _sync(target.parent, directory=True)
    finally:
        stage.unlink(missing_ok=True)


def _stale_temporaries(packs):
    """Temporary pack files older than the longest Git process of ours (left by a killed run)."""
    limit = time.time() - GIT_TIMEOUT_SECONDS
    found = []
    for path in packs.glob('tmp_*'):
        try:
            if path.is_file() and path.stat().st_mtime < limit:
                found.append(path)
        except FileNotFoundError:
            continue  # a running writer finished with it
    return found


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
        if not re.fullmatch(r'[a-z][a-z0-9_-]*', language):
            raise ValueError(f'Invalid environment language: {language}')
        self.parent = Path(parent)
        checkout, build_root = Path(checkout).resolve(strict=True), Path(build_root).resolve(strict=True)
        if not self.parent.is_absolute() or self.parent.resolve() != self.parent:
            raise ValueError('The private Git parent must be an absolute canonical path')
        for protected in (checkout, build_root):
            if self.parent.is_relative_to(protected) or protected.is_relative_to(self.parent):
                raise ValueError('The private Git parent must be separate from the checkout and build root')
        owner, build = _identity(checkout), _identity(build_root)
        self.language = language
        self.identity = dict(schema=SCHEMA, checkout=owner, build=build, language=language)
        self.store = MihrRepository(self.parent, checkout)
        self.checkout_dir = self.store.home
        build_name = sha256(_json(build)).hexdigest()[:16]
        self.build_dir = self.checkout_dir / (build_root.name + '-' + build_name)
        self.repo = self.store.repo
        self.head_ref = f'refs/environment/{build_name}/{language}'
        self.ref_prefix = f'refs/mihr/{build_name}/{language}/'
        self.legacy = self.build_dir / f'{language}.git'
        self.lock_file = self.build_dir / f'.{language}.lock'

    def _git(self, *args, data=None, check=True, env=None):
        command = ('git', '--git-dir', str(self.repo),
                   '-c', 'core.fsync=all', '-c', 'core.fsyncMethod=fsync',
                   '-c', 'core.logAllRefUpdates=false', '-c', 'core.hooksPath=' + os.devnull,
                   '-c', 'gc.auto=0', '-c', 'maintenance.auto=false',
                   '-c', 'fastimport.unpackLimit=0', *args)
        result = subprocess.run(command, input=data, capture_output=True, env={**_git_env(), **(env or {})},
                                timeout=GIT_TIMEOUT_SECONDS)
        if check and result.returncode:
            raise RuntimeError(f'Git {args[0]} failed: {result.stderr.decode(errors="replace").strip()}')
        return result

    @contextmanager
    def _locked(self, *, create=False, repair=False, exclusive=False):
        with self.store.locked(exclusive=exclusive or repair):
            _owned_directory(self.build_dir, create=True, private=True)
            fd = os.open(self.lock_file, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR | os.O_NONBLOCK, 0o600)
            with os.fdopen(fd, 'rb') as handle:
                info = os.fstat(handle.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
                    raise ValueError(f'Unsafe environment lock: {self.lock_file}')
                timed_flock(handle, fcntl.LOCK_EX, self.lock_file.name)
                try:
                    self._check_layout()
                    if repair:
                        self._git('fsck', '--full', '--no-dangling')
                except (OSError, ValueError, RuntimeError):
                    if not repair:
                        raise
                    self._preserve_damaged()
                    self._check_layout()
                self._migrate_legacy()
                yield

    def _check_layout(self):
        _owned_directory(self.repo, private=True)
        for folder in ('objects', 'objects/pack', 'refs', 'refs/heads'):
            _owned_directory(self.repo / folder)
        for file in ('HEAD', 'config'):
            _stamp(self.repo / file)
        if os.path.lexists(self.repo / 'objects' / 'info' / 'alternates'):
            raise ValueError('Object alternates are invalid for a private environment repository')

    def _migrate_legacy(self):
        """Move a per-language store's history into the single repository once.

        Fetches its HEAD and receipt pins under this store's refs (object IDs
        are unchanged, so receipts stay valid), then renames the old store
        aside; it is never deleted.
        """
        if not self.legacy.is_dir() or self.legacy.is_symlink():
            return
        if self._git('show-ref', '--exists', self.head_ref, check=False).returncode == 0:
            raise ValueError(f'Both {self.legacy} and {self.head_ref} hold environment history')
        listed = subprocess.run(('git', '--git-dir', str(self.legacy), 'for-each-ref', '--format=%(refname)'),
                                capture_output=True, env=_git_env(), timeout=GIT_TIMEOUT_SECONDS, check=True)
        names = listed.stdout.decode().split()
        refspecs = [f'+{LEGACY_HEAD}:{self.head_ref}'] if LEGACY_HEAD in names else []
        if any(name.startswith(LEGACY_PIN) for name in names):
            refspecs.append(f'+{LEGACY_PIN}*:{self.ref_prefix}pin-*')
        if refspecs:
            self._git('-c', 'protocol.file.allow=always', 'fetch', '--quiet', '--no-tags',
                      '--no-write-fetch-head', '--no-auto-gc', str(self.legacy), *refspecs,
                      env={'GIT_ALLOW_PROTOCOL': 'file'})
            self._sync_refs(pins=True)
        saved = self.legacy.with_name(f'.{self.legacy.name}.migrated-{uuid.uuid4().hex}')
        os.rename(self.legacy, saved)
        _sync(self.build_dir, directory=True)
        print(f'LiveHTML environment Git migrated {self.legacy} into {self.repo} ({len(names)} refs); '
              f'kept {saved}', flush=True)

    def _sync_refs(self, *, pins=False):
        """Sync the HEAD ref file and its directory (and the pin directory)."""
        head = self.repo / self.head_ref
        if head.exists():
            _sync(head)
            _sync(head.parent, directory=True)
        pin_directory = self.repo / self.ref_prefix.rstrip('/')
        if pins and pin_directory.exists():
            _sync(pin_directory, directory=True)

    def _preserve_damaged(self):
        # Called with the repository lock held exclusively.
        saved = self.repo.with_name(f'.{self.repo.name}.damaged-{uuid.uuid4().hex}')
        os.rename(self.repo, saved)
        _sync(self.checkout_dir, directory=True)
        self.store.initialize()
        print(f'LiveHTML preserved damaged environment history at {saved}', flush=True)

    def _head(self):
        result = self._git('show-ref', '--verify', '--hash', self.head_ref, check=False)
        if result.returncode:
            # An absent ref is possible only in a newly initialized store.
            exists = self._git('show-ref', '--exists', self.head_ref, check=False).returncode
            if exists == 2:
                return ZERO
            raise RuntimeError(f'Cannot read the private environment ref: {result.stderr.decode().strip()}')
        return self._oid(result.stdout.decode().strip())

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
            if len(line) != 3 or line[1] != b'blob':
                raise ValueError(f'Missing environment record: {path}')
            begin, size = end + 1, int(line[2])
            offset = begin + size + 1
            if output[offset - 1:offset] != b'\n':
                raise ValueError(f'Incomplete Git blob for {path}')
            yield output[begin:offset - 1]

    def _verify_manifest(self, document):
        if not isinstance(document, dict) or any(document.get(key) != value for key, value in self.identity.items()):
            raise ValueError('Incompatible private environment repository identity')
        if type(document.get('generation')) is not int or not isinstance(document.get('native_signature'), list):
            raise ValueError('Invalid private environment manifest')
        return document

    def _manifest(self, revision):
        return self._verify_manifest(json.loads(next(self._blobs(revision, ['manifest.json']))))

    def _load_native(self, contents):
        # The watcher does not execute conf.py. Native Sphinx pickles can
        # contain objects from extensions that conf.py adds to sys.path.
        extensions = str(Path(self.identity['checkout'][0]) / 'build_files' / 'extensions')
        with _NATIVE_IMPORT_LOCK:
            sys.path.insert(0, extensions)
            try:
                return pickle.loads(contents)
            finally:
                sys.path.remove(extensions)

    def _publish(self, revision, parent):
        self._git('update-ref', '--no-deref', self.head_ref, revision, parent)
        self._sync_refs()

    def _commit(self, parent, manifest, records, *, replace=False, expected_head=None, retain=False):
        staging_ref = f'{self.ref_prefix}staging-{uuid.uuid4().hex}'
        title = f"Environment generation {manifest['generation']}".encode()
        body = [
            f'commit {staging_ref}\nmark :1\ncommitter Manual LiveHTML <livehtml@localhost> '
            f'{int(time.time())} +0000\n'.encode(), f'data {len(title)}\n'.encode(), title + b'\n',
        ]
        if parent != ZERO:
            body.append(f'from {parent}\n'.encode())
        if replace:
            body.append(b'deleteall\n')
        for path, contents in [('manifest.json', _json(manifest)), *records]:
            body.extend([f'M 100644 inline {path}\ndata {len(contents)}\n'.encode(), contents, b'\n'])
        body.extend([b'\nget-mark :1\n', b'done\n'])

        with tempfile.TemporaryDirectory(prefix='.environment-pack-', dir=self.build_dir) as tmp:
            edges = Path(tmp) / 'edges'
            try:
                result = self._git('fast-import', '--quiet', '--done', '--depth=0',
                                   f'--export-pack-edges={edges}', data=b''.join(body))
                revision = self._oid(result.stdout.decode().strip())
                pack_names = PACK.findall(edges.read_bytes())
                if not pack_names:
                    raise RuntimeError('Git did not report the pack containing the environment commit')
                packs = self.repo / 'objects' / 'pack'
                payload_bytes = 0
                for name in pack_names:
                    pack = packs / name.decode()
                    index = pack.with_suffix('.idx')
                    for path in (pack, index):
                        _sync(path)
                        payload_bytes += path.stat().st_size
                _sync(packs, directory=True)
                self._publish(revision, parent if expected_head is None else expected_head)
                if retain:
                    ref = self.ref_prefix + 'pin-' + revision
                    self._git('update-ref', '--no-deref', ref, revision, ZERO)
                    _sync(self.repo / ref)
                    _sync(self.repo / ref.rsplit('/', 1)[0], directory=True)
            finally:
                # A process exit may leave a staging ref. No reader uses it.
                self._git('update-ref', '-d', staging_ref, check=False)
        return revision, payload_bytes

    def bootstrap(self, native_path: str | os.PathLike, *, repair: bool = False) -> tuple[str, int]:
        """Reuse a verified baseline or re-anchor stale state to native Sphinx."""
        native_path = Path(native_path)
        with self._locked(create=True, repair=repair):
            try:
                parent = self._head()
                prior = self._manifest(parent) if parent != ZERO else None
            except (RuntimeError, ValueError):
                if not repair:
                    raise
                self._preserve_damaged()
                parent, prior = ZERO, None
            stamp = _stamp(native_path)
            if prior and prior['native_signature'] == stamp:
                self._git('cat-file', '-e', f'{parent}:baseline.pickle')
                return parent, 0
            native = native_path.read_bytes()
            if _stamp(native_path) != stamp:
                raise RuntimeError('Native environment changed during bootstrap')
            env, digest = self._load_native(native), sha256(native).hexdigest()
            records = [(_record_path(doc), _json([doc, timestamp])) for doc, timestamp in env.all_docs.items()]
            manifest = dict(self.identity, generation=prior['generation'] + 1 if prior else 0,
                            native_signature=stamp, baseline_sha256=digest, compiler=None, serving=None)
            return self._commit(parent, manifest, [('baseline.pickle', native), *records], replace=True)

    def update(self, before: str, after: str, changed: dict, *, compiler: dict | None,
               serving: str | None = None) -> tuple[str, int]:
        """Commit existing documents' new freshness from the already verified MIHR proof."""
        with self._locked():
            parent = self._head()
            if parent == ZERO:
                raise ValueError('The private Git baseline is missing')
            prior = self._manifest(parent)
            if prior['native_signature'] != before:
                raise ValueError('Native environment changed outside the private Git history')
            manifest = dict(prior, generation=prior['generation'] + 1, native_signature=after,
                            compiler=compiler, serving=serving)
            return self._commit(parent, manifest, self._changed_records(parent, changed))

    def _changed_records(self, parent, changed):
        if not changed:
            raise ValueError('At least one changed document is required')
        paths = [_record_path(doc) for doc in changed]
        records = []
        for (doc, timestamp), path, record in zip(changed.items(), paths, self._blobs(parent, paths), strict=True):
            recorded, previous = json.loads(record)
            if recorded != doc or type(timestamp) is not int or previous >= timestamp:
                raise ValueError(f'Invalid environment freshness for {doc}')
            records.append((path, _json([doc, timestamp])))
        return records

    def commit_authoritative(self, pin: dict | None, native_signature: str, changed: dict, *,
                             compiler: dict, serving: str | None) -> tuple[str, int]:
        """Use the acknowledged parent even if a failed transaction advanced HEAD."""
        with self._locked():
            head = self._head()
            parent = pin['revision'] if pin is not None else head
            if parent == ZERO:
                raise ValueError('The private Git baseline is missing')
            prior = self._manifest(parent)
            if pin is not None:
                if prior['compiler'] != pin['compiler']:
                    raise ValueError('The environment commit differs from the receipt pin')
            elif native_signature is None or prior['native_signature'] != native_signature:
                raise ValueError('The Git baseline does not match the native environment')
            manifest = dict(prior, generation=prior['generation'] + 1, native_signature=[],
                            compiler=compiler, serving=serving)
            return self._commit(parent, manifest, self._changed_records(parent, changed),
                                expected_head=head, retain=True)

    def verify_authoritative(self, pin: dict, freshness: dict | None = None) -> None:
        """Verify the exact retained commit and, for a new proof, its changed records."""
        with self._locked():
            revision = self._oid(pin['revision'])
            if self._git('show-ref', '--verify', '--hash', self.ref_prefix + 'pin-' + revision).stdout.strip() != revision.encode():
                raise ValueError('The receipt commit is no longer retained')
            records = {_record_path(doc): [doc, stamp] for doc, stamp in (freshness or {}).items()}
            manifest, *values = map(json.loads, self._blobs(revision, ['manifest.json', *records]))
            self._verify_manifest(manifest)
            if manifest['compiler'] != pin['compiler'] or values != list(records.values()):
                raise ValueError('The environment commit does not match the render proof')

    def recover(self, revision: str) -> object:
        """Read one explicitly selected committed state after restart or rollback."""
        manifest = self._manifest(revision)
        baseline = next(self._blobs(revision, ['baseline.pickle']))
        if sha256(baseline).hexdigest() != manifest['baseline_sha256']:
            raise ValueError('Native environment baseline checksum mismatch')
        env = self._load_native(baseline)
        paths = [_record_path(doc) for doc in env.all_docs]
        for doc, raw in zip(env.all_docs, self._blobs(revision, paths), strict=True):
            name, timestamp = json.loads(raw)
            if name != doc or type(timestamp) is not int:
                raise ValueError(f'Incompatible timestamp for {doc}')
            env.all_docs[doc] = timestamp
        if manifest['compiler'] is not None:
            env.__dict__.pop('master_doctree', None)
        return env

    def materialize(self, revision: str, target: str | os.PathLike) -> None:
        """Create a native pickle on demand, synchronizing its file and directory."""
        with self._locked():
            write_native_environment(self.recover(revision), target)

    def _pins(self):
        listed = self._git('for-each-ref', '--format=%(refname) %(objectname)', self.ref_prefix).stdout.decode()
        pins = {}
        for line in listed.splitlines():
            name, revision = line.split()
            if name.startswith(self.ref_prefix + 'pin-'):
                pins[name] = self._oid(revision)
        return pins

    def _retention_needed(self, protected, keep, minimum_packs):
        """Under the shared lock: check the protected commits; is there anything to retire or remove?"""
        with self._locked():
            pins = self._pins()
            missing = {self._oid(revision) for revision in protected} - set(pins.values()) - {self._head()}
            if missing:
                raise ValueError(f'Protected environment commits are not retained: {sorted(missing)}')
            packs = self.repo / 'objects' / 'pack'
            return (len(pins) > keep or len(list(packs.glob('pack-*.pack'))) >= minimum_packs
                    or any(path.is_file() for path in packs.glob('tmp_*')))

    def retain(self, protected: tuple = (), *, keep: int = RETAINED_PINS,
               minimum_packs: int = RETENTION_PACKS) -> dict | None:
        """Bound retained history at startup while keeping every protected commit.

        Keeps the newest *keep* receipt pins by environment generation, every
        revision in *protected* (the live receipt pin) and HEAD. Older pin refs
        are deleted, then all packs are rewritten into one. ``git repack -a -d``
        writes and syncs the new pack before it deletes the packs it replaces,
        so an interruption leaves either the old or the new pack set readable.
        Objects reachable only from deleted pins are dropped. Damaged copies are
        reported, never deleted. Call only while no renderer reads the store.

        Git's temporary pack files (``tmp_pack_*``, ``tmp_idx_*``...) left by an
        interrupted repack or save are removed: every writer holds this lock, so
        under it such a file belongs to no running process, and Git never reads
        one (an interrupted repack leaves the old packs complete).

        Whether there is work is decided first under the shared lock; the
        exclusive lock, which waits for every writer of the shared repository,
        is taken only when there is (sessions qualification: unconditional
        exclusive locking delayed startup by up to 1.9 s).
        """
        if not self._retention_needed(protected, keep, minimum_packs):
            return None
        with self._locked(exclusive=True):
            temporary = [path for path in (self.repo / 'objects' / 'pack').glob('tmp_*') if path.is_file()]
            for path in temporary:
                path.unlink()
            if temporary:
                _sync(self.repo / 'objects' / 'pack', directory=True)
            protected = {self._oid(revision) for revision in protected}
            pins = self._pins()
            head = self._head()
            missing = protected - set(pins.values()) - {head}
            if missing:
                raise ValueError(f'Protected environment commits are not retained: {sorted(missing)}')
            packs = self.repo / 'objects' / 'pack'
            pack_count = len(list(packs.glob('pack-*.pack')))
            if len(pins) <= keep and pack_count < minimum_packs:
                return None
            ordered = sorted(pins.items(), key=lambda item: self._manifest(item[1])['generation'], reverse=True)
            kept = {name for name, revision in ordered[:keep]}
            kept |= {name for name, revision in pins.items() if revision in protected}
            dropped = [(name, revision) for name, revision in pins.items() if name not in kept]
            for name, revision in dropped:
                self._git('update-ref', '--no-deref', '-d', name, revision)
            if dropped:
                _sync(self.repo / self.ref_prefix, directory=True)
            self._git('repack', '-a', '-d', '-q', '--no-write-bitmap-index')
            (packs / 'multi-pack-index').unlink(missing_ok=True)
            _sync(packs, directory=True)
            for revision in protected | {head}:
                if revision != ZERO:
                    self._manifest(revision)
            damaged = sorted(self.checkout_dir.glob(f'.{self.repo.name}.damaged-*'))
            return dict(pins_before=len(pins), pins_dropped=len(dropped), packs_before=pack_count,
                        packs_after=len(list(packs.glob('pack-*.pack'))), damaged_copies=len(damaged),
                        temporary_files_removed=len(temporary))

    def compact(self, *, minimum_packs: int = COMPACT_PACKS) -> dict | None:
        """Bound the pack count during a session without retiring history.

        Every save adds one small pack, and each Git process's cost grows with
        the number of packs (measured: +69 ms per save after 1,200 saves).
        Once *minimum_packs* packs smaller than :data:`SMALL_PACK_BYTES` exist,
        ``git pack-objects --stdin-packs`` copies their objects (deltas reused)
        into one new pack and ``multi-pack-index expire`` deletes the packs it
        made redundant. Loose objects and large packs (the source and
        catalogue snapshots that share this repository) are left to the
        repository's own compaction: rolling them up here took 675-957 ms per
        run (P44 run 1). No ref is deleted and every object stays in a pack,
        so every pinned revision stays readable. Git writes and syncs the new
        pack before expiring the packs it replaces.

        The merge runs beside saves under the shared repository lock and the
        maintenance lock (P44 run 2: under the exclusive lock, each run first
        waited for the catalogue snapshot writers, 0.7-0.95 s). Temporary
        files left by an interrupted run are removed under the exclusive lock;
        only files older than any Git process of ours may run count, since a
        running writer's temporary pack looks the same (P44 run 3: a fresh
        one made a run wait 1.4 s for the exclusive lock).
        """
        started = time.perf_counter()
        packs = self.repo / 'objects' / 'pack'
        removed = 0
        if self.repo.is_dir() and _stale_temporaries(packs):
            with self._locked(exclusive=True):
                temporary = _stale_temporaries(packs)
                for path in temporary:
                    path.unlink()
                _sync(packs, directory=True)
                removed = len(temporary)
        with self.store.maintenance():
            small = sorted(path.name for path in packs.glob('pack-*.pack') if path.stat().st_size < SMALL_PACK_BYTES)
            if len(small) < max(minimum_packs, 2):
                return None
            before = len(list(packs.glob('pack-*.pack')))
            merged = self._git('pack-objects', '--stdin-packs', '-q', '--delta-base-offset', str(packs / 'pack'),
                               data=('\n'.join(small) + '\n').encode()).stdout.decode().strip()
            if not OID.fullmatch(merged):
                raise RuntimeError(f'Unexpected pack name from Git: {merged!r}')
            # Objects present in several packs resolve to the merged pack, so
            # expire finds the small packs unreferenced and deletes them.
            self._git('multi-pack-index', 'write', f'--preferred-pack=pack-{merged}.pack')
            self._git('multi-pack-index', 'expire')
            _sync(packs, directory=True)
            head = self._head()
            if head != ZERO:
                self._manifest(head)
            return dict(packs_before=before, packs_after=len(list(packs.glob('pack-*.pack'))),
                        small_packs_merged=len(small), temporary_files_removed=removed,
                        ms=round((time.perf_counter() - started) * 1000, 1))

    def maintain(self, *, minimum_packs: int = MAINTAIN_PACKS) -> bool:
        """Refresh the pack lookup table at startup without retiring history."""
        with self.store.maintenance():
            packs = self.repo / 'objects' / 'pack'
            pack_times = [path.stat().st_mtime_ns for path in packs.glob('pack-*.idx')]
            if len(pack_times) < minimum_packs:
                return False
            table = packs / 'multi-pack-index'
            if table.is_file() and table.stat().st_mtime_ns >= max(pack_times):
                return False
            self._git('multi-pack-index', 'write')
            _sync(packs, directory=True)
            return True


def for_language(config: object, code: str) -> 'EnvironmentGit':
    """Open the environment history of one language in the installation's MIHR repository."""
    return EnvironmentGit(config.path_for_private_git_livehtml, config.project_root, config.build_root, code)
