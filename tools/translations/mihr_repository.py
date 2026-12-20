"""One private MIHR Git repository per Blender Manual installation.

The repository records snapshots of the files each language renders from:
the English sources and, for a translation, its catalogue, at their
relative paths in the checkout. Every language has two refs:

``refs/sources/observed/<lang>``
    the latest snapshot recorded for the language;
``refs/sources/published/<build>/<lang>``
    the snapshot that build root's current HTML, doctrees and Find records
    were rendered from (build roots render independently).

``observed != published`` means the language still has work to publish, and
``git diff published observed`` names it. Languages are registered when they
are first used and are never removed; an inactive language's refs are not
touched. Each language has its own Git index (a stat cache), so languages
record and publish at the same time; refs move by compare-and-swap.

The repository is read through ``--git-dir``/``--work-tree`` with the
sanitized environment of :mod:`git_commands`; the checkout's own ``.git``
is never opened. The text difference says which files and hunks changed;
the semantic compiler still decides what a change means.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from enum import StrEnum
import fcntl
import os
from pathlib import Path
import re
import shutil
from stat import S_ISDIR, S_ISREG
import tempfile
import time
import uuid

from common.constants import LOCK_SUFFIX, MS_PER_SECOND
from common.scratch import parse_process_id, process_exists
from translations.git_commands import GIT_TIMEOUT_SECONDS, run_git
from translations.private_git import (
    KEY, OID, PRIVATE_DIRECTORY_MODE, ZERO, create_owned_parents, file_identity, fsync_path, owned_directory,
    owned_lock, short_key,
)


OBSERVED = 'refs/sources/observed/'
PUBLISHED = 'refs/sources/published/'
LANGUAGE = re.compile(r'[a-z][a-z0-9_-]*')
# Repacking stores catalogue versions as deltas (four 20 MB versions: 4.4 MB),
# but delta search over whole catalogues costs 1.2-2.7 s of CPU (Reduced
# Manual, P42 run 2), so it must not run between saves. Each snapshot adds
# about 8 loose objects, one of them the whole catalogue (about 6 MB).
# COMPACT_LOOSE: at the start and end of a session. SESSION_COMPACT_LOOSE: the
# in-session safety limit (about 250 catalogue snapshots, about 1.5 GB loose).
COMPACT_LOOSE = 16
SESSION_COMPACT_LOOSE = 2048
GLOB_MAGIC = ':(glob)'
EXCLUDE_MAGIC = ':(exclude,glob)'
# Snapshot commands read the checkout's files byte for byte.
SNAPSHOT_CONFIG = ('core.autocrlf=false', 'core.safecrlf=false', 'core.quotePath=false')
# A ref is salvaged from a damaged repository only if the receiving side
# re-hashes and checks every object it reaches.
SALVAGE_CONFIG = ('protocol.file.allow=always', 'fetch.fsckObjects=true', 'transfer.fsckObjects=true')
IDENTITY = dict(GIT_AUTHOR_NAME='MIHR', GIT_AUTHOR_EMAIL='mihr@localhost',
                GIT_COMMITTER_NAME='MIHR', GIT_COMMITTER_EMAIL='mihr@localhost')
# Git may fetch from a local repository (a salvage or a migration) only over the file protocol.
FILE_PROTOCOL_ENV = {'GIT_ALLOW_PROTOCOL': 'file'}
_INDEX_FILE_ENV = 'GIT_INDEX_FILE'
# The repository and its companions under the installation's home folder.
REPOSITORY_NAME = 'mihr.git'
_INDEX_FOLDER = 'index'
_LOCK_NAME = '.mihr.lock'
_INIT_LOCK_NAME = '.mihr.init.lock'
_MAINTENANCE_LOCK_NAME = '.mihr.maintenance.lock'
_INIT_STAGE_PREFIX = '.mihr-init-'
_INDEX_COPY_SUFFIX = '.idx'
# An index copy is named for its language and the process that made it:
# .<language>.<pid>-<random>.idx (the copy outlives every lock, see stale_temporaries).
_INDEX_COPY_NAME = re.compile(r'\.[^.]+\.(?P<pid>[0-9]+)-[^/]+' + re.escape(_INDEX_COPY_SUFFIX))
# Object alternates would let another repository's objects into this one.
ALTERNATES = Path('objects', 'info', 'alternates')
_REPOSITORY_FILES = ('HEAD', 'config')
_REPOSITORY_FOLDERS = ('objects/pack', 'objects', 'refs/heads', 'refs', '.')
_PACK_FOLDER = Path('objects', 'pack')
PACK_GLOB = 'pack-*.pack'
_PACK_INDEX_GLOB = 'pack-*.idx'
# Temporary pack files Git leaves behind when a write is interrupted.
TEMPORARY_PACKS = 'tmp_*'
# Git's ref storage: one loose file per ref under refs/, or one packed-refs file
# (written through packed-refs.lock).
_REFS_FOLDER = 'refs'
_PACKED_REFS_LOCK = 'packed-refs' + LOCK_SUFFIX
_MULTI_PACK_INDEX = 'multi-pack-index'
# A regular file in a Git tree.
FILE_MODE = '100644'
_PATHSPEC_MAGIC = ':'
# ``git diff-files --quiet`` exit statuses.
_FILES_MATCH, _FILES_DIFFER = 0, 1
# Fewer than this many packs are never merged.
_MIN_MERGED_PACKS = 2
_TIMING_DECIMALS = 1


class _ObjectCount(StrEnum):
    """Fields of ``git count-objects -v``."""

    COUNT = 'count'
    SIZE_PACK = 'size-pack'


class MaintenanceMetric(StrEnum):
    """Names in the reports of object store maintenance (logged as JSON)."""

    LOOSE_BEFORE = 'loose_before'
    LOOSE_AFTER = 'loose_after'
    PACK_KIB = 'pack_kib'
    MS = 'ms'
    PACKS_BEFORE = 'packs_before'
    PACKS_AFTER = 'packs_after'
    SMALL_PACKS_MERGED = 'small_packs_merged'
    TEMPORARY_FILES_REMOVED = 'temporary_files_removed'
    LOOSE_REFS_PACKED = 'loose_refs_packed'


class SalvageReport(StrEnum):
    """Fields of :meth:`MihrRepository.salvage`'s report."""

    SAVED = 'saved'
    KEPT = 'kept'
    DROPPED = 'dropped'


def build_key(build_root: Path) -> str:
    """Stable name of a build root (its path and file identity)."""
    return short_key(file_identity(Path(build_root).resolve(strict=True)))


def valid_language(language: str) -> str:
    """*language* if it is a valid language code, else :class:`ValueError`."""
    if not isinstance(language, str) or not LANGUAGE.fullmatch(language):
        raise ValueError(f'Invalid language code: {language!r}')
    return language


def published_ref(build: str, language: str) -> str:
    """The ref naming what *build* published for *language*."""
    if not KEY.fullmatch(build or ''):
        raise ValueError('A published ref needs a build key')
    return f'{PUBLISHED}{build}/{language}'


class Conflict(RuntimeError):
    """A ref moved since it was read (another writer published first)."""


class MihrRepository:
    """The installation's private MIHR repository (``<parent>/<checkout>-<hash>/mihr.git``).

    Synchronization strategy: an advisory repository lock is taken shared by
    every operation and exclusively by compaction that deletes or rewrites
    objects (``repack -d``); operations that touch a language's index or refs
    also take that language's lock (always after the repository lock).
    Merging small packs (:meth:`maintenance`) runs beside writers under the
    shared lock, one merge at a time. Refs move by compare-and-swap, so
    concurrent processes cannot lose an update. Any thread may call any
    method.
    """

    def __init__(self, parent: Path, checkout: Path):
        self.parent = Path(parent)
        self.checkout = Path(checkout).resolve(strict=True)
        is_canonical_parent = self.parent.is_absolute() and self.parent.resolve() == self.parent
        if not is_canonical_parent:
            raise ValueError('The private Git parent must be an absolute canonical path')
        overlaps_checkout = self.parent.is_relative_to(self.checkout) or self.checkout.is_relative_to(self.parent)
        if overlaps_checkout:
            raise ValueError('The private Git parent must be separate from the checkout')
        self.home = self.parent / (self.checkout.name + '-' + short_key(file_identity(self.checkout)))
        self.repo = self.home / REPOSITORY_NAME
        self.indexes = self.home / _INDEX_FOLDER
        self.lock_file = self.home / _LOCK_NAME

    # -- process plumbing -------------------------------------------------

    def _git(self, *args, data=None, check=True, index=None):
        env = dict(IDENTITY)
        if index is not None:
            env[_INDEX_FILE_ENV] = str(index)
        return run_git(self.repo, args, work_tree=self.checkout, config=SNAPSHOT_CONFIG,
                       data=data, check=check, env=env, cwd=self.checkout)

    @contextmanager
    def locked(self, language: str | None = None, *, exclusive: bool = False) -> Iterator[None]:
        """Shared repository lock (+ the language's own lock), or exclusive."""
        if self.parent.resolve() != self.parent:
            raise ValueError('Linked private Git parent')
        create_owned_parents(self.parent)
        owned_directory(self.parent)
        for folder in (self.home, self.indexes):
            owned_directory(folder, create=True, private=True)
        with owned_lock(self.lock_file, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH):
            is_missing = not self.repo.exists() and not self.repo.is_symlink()
            if is_missing:
                with owned_lock(self.home / _INIT_LOCK_NAME, fcntl.LOCK_EX):
                    if not self.repo.exists():
                        self.initialize()
            owned_directory(self.repo, private=True)
            if os.path.lexists(self.repo / ALTERNATES):
                raise ValueError('Object alternates are invalid for the private MIHR repository')
            if language is None:
                yield
                return
            with owned_lock(self.indexes / f'.{language}{LOCK_SUFFIX}', fcntl.LOCK_EX):
                # Holding the language lock, no Git process of ours uses this
                # index, so a lock file left by a killed process is stale.
                stale = self.indexes / f'{language}{LOCK_SUFFIX}'
                is_stale_lock = stale.is_file() and not stale.is_symlink()
                if is_stale_lock:
                    stale.unlink()
                yield

    @contextmanager
    def maintenance(self) -> Iterator[None]:
        """Shared repository lock plus the single maintenance lock.

        For Git maintenance that is safe beside writers (``multi-pack-index
        repack`` and ``expire`` add a pack, then delete only packs whose
        objects all exist elsewhere) but must not run twice at once.
        """
        with self.locked(), owned_lock(self.home / _MAINTENANCE_LOCK_NAME, fcntl.LOCK_EX):
            yield

    def initialize(self) -> None:
        """Create the bare repository atomically (staged, then renamed into place)."""
        with tempfile.TemporaryDirectory(prefix=_INIT_STAGE_PREFIX, dir=self.home) as staging:
            prepared = Path(staging) / REPOSITORY_NAME
            prepared.mkdir(mode=PRIVATE_DIRECTORY_MODE)
            run_git(prepared, ('init', '--bare', '--object-format=sha1', '--initial-branch=sources',
                               '--template=', str(prepared)))
            for file in _REPOSITORY_FILES:
                fsync_path(prepared / file)
            for folder in _REPOSITORY_FOLDERS:
                fsync_path(prepared / folder, directory=True)
            os.rename(prepared, self.repo)
            fsync_path(self.home, directory=True)

    def salvage(self, *, readable: bool = True) -> dict:
        """Set the damaged repository aside and rebuild it from every ref that still validates.

        Called with the exclusive repository lock held. The damaged repository
        is renamed aside (never deleted) and a new one initialized. When
        *readable* (its layout and ownership were verified, only its contents
        failed), every ref is fetched from it one at a time with object
        checking on, so a ref is kept exactly when its whole history
        re-hashes; healthy languages, build roots and source snapshots stay
        available. A ref that fails is reported, and kept in the set-aside copy.
        The per-language indexes are reset, so the next snapshot re-hashes
        every file into the new repository.
        """
        saved = self.repo.with_name(f'.{self.repo.name}.damaged-{uuid.uuid4().hex}')
        os.rename(self.repo, saved)
        fsync_path(self.home, directory=True)
        self.initialize()
        # The per-language indexes are stat caches: they may name blobs the new
        # repository does not have, and Git would not re-hash unchanged files.
        for index in self.indexes.iterdir() if self.indexes.is_dir() else ():
            is_language_index = LANGUAGE.fullmatch(index.name) and index.is_file() and not index.is_symlink()
            if is_language_index:
                index.unlink()
        kept, dropped = [], []
        listed = run_git(saved, ('for-each-ref', '--format=%(refname)'), check=False) if readable else None
        was_listed = listed is not None and not listed.returncode
        names = listed.stdout.decode().split() if was_listed else []
        for name in names:
            fetched = run_git(self.repo, ('fetch', '--quiet', '--no-tags', '--no-write-fetch-head', '--no-auto-gc',
                                          str(saved), f'+{name}:{name}'), config=SALVAGE_CONFIG,
                              env=dict(FILE_PROTOCOL_ENV), check=False)
            (dropped if fetched.returncode else kept).append(name)
        if kept:
            fsync_path(self.packs, directory=True)
            fsync_path(self.repo / 'refs', directory=True)
        print(f'MIHR repository damaged: kept {saved}; salvaged {len(kept)} refs, '
              f'{len(dropped)} did not validate', flush=True)
        return {SalvageReport.SAVED.value: str(saved), SalvageReport.KEPT.value: kept, SalvageReport.DROPPED.value: dropped}

    @staticmethod
    def _pathspecs(paths) -> list[str]:
        """Glob pathspecs for checkout-relative *paths*.

        A path may carry the ``:(exclude,glob)`` magic; any other magic is
        refused, as are absolute paths and ``..``.
        """
        specs = []
        for path in paths:
            magic = EXCLUDE_MAGIC if path.startswith(EXCLUDE_MAGIC) else GLOB_MAGIC
            has_other_magic = path.startswith(_PATHSPEC_MAGIC) and magic == GLOB_MAGIC
            if has_other_magic:
                raise ValueError(f'Unsupported pathspec magic: {path}')
            relative = Path(path[len(magic):] if magic == EXCLUDE_MAGIC else path)
            leaves_checkout = relative.is_absolute() or os.pardir in relative.parts
            if leaves_checkout:
                raise ValueError(f'MIHR paths must be relative to the checkout: {path}')
            specs.append(magic + relative.as_posix())
        if not any(spec.startswith(GLOB_MAGIC) for spec in specs):
            raise ValueError('A MIHR snapshot needs at least one included path')
        return specs

    def _ref(self, name):
        result = self._git('rev-parse', '--verify', '--quiet', name + '^{commit}', check=False)
        if result.returncode:
            return None
        value = result.stdout.decode().strip()
        if not OID.fullmatch(value):
            raise ValueError(f'Unexpected object name for {name}')
        return value

    def _move(self, name, new, old):
        result = self._git('update-ref', name, new, old or ZERO, check=False)
        if result.returncode:
            raise Conflict(f'{name} moved: {result.stderr.decode(errors="replace").strip()}')

    # -- public interface ----------------------------------------------------

    def state(self, language: str, build: str | None = None) -> tuple[str | None, str | None]:
        """``(observed, published)`` commit names, ``None`` when absent.

        Observed is per language; published is per build and language,
        because build roots render independently.
        """
        language = valid_language(language)
        with self.locked():
            return (self._ref(OBSERVED + language),
                    self._ref(published_ref(build, language)) if build else None)

    def languages(self) -> list[str]:
        """Registered languages (those with an observed snapshot)."""
        with self.locked():
            result = self._git('for-each-ref', '--format=%(refname)', OBSERVED)
        return sorted(line[len(OBSERVED):] for line in result.stdout.decode().split())

    def stage(self, language: str, paths: list[str]) -> Path:
        """Snapshot the working files under *paths* into a private index copy.

        Call before rendering. Returns the copy's path, which
        :meth:`commit_snapshot` completes and removes. Only files whose stat
        information changed are read, so unchanged sources cost little.
        """
        language = valid_language(language)
        specs = self._pathspecs(paths)
        with self.locked(language):
            index = self.indexes / language
            self._git('add', '--all', '--force', '--', *specs, index=index)
            return self._index_copy(index.read_bytes() if index.exists() else b'', language)

    def copy_index(self, staged: Path, language: str) -> Path:
        """A private copy of the staged index copy *staged*, for *language*.

        One staging of the English sources serves every language of a batch
        (CP8 C4f): each language's snapshot completes its own copy, as one
        returned by :meth:`stage`, which :meth:`commit_snapshot` completes and
        removes. *staged* itself is left to its caller.
        """
        language = valid_language(language)
        with self.locked():
            return self._index_copy(Path(staged).read_bytes(), language)

    def _index_copy(self, data: bytes, language: str) -> Path:
        """Write *data* to a new private index copy for *language* in the index folder; its path.

        The caller holds the repository lock (which creates the folder).
        """
        fd, name = tempfile.mkstemp(prefix=f'.{language}.{os.getpid()}-', suffix=_INDEX_COPY_SUFFIX,
                                    dir=self.indexes)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
        return Path(name)

    def unchanged(self, staged: Path, paths: list[str]) -> bool:
        """True if the working files under *paths* still match *staged*."""
        specs = self._pathspecs(paths)
        with self.locked():
            self._git('update-index', '-q', '--refresh', '--ignore-missing', index=staged, check=False)
            result = self._git('diff-files', '--quiet', '--', *specs, index=staged, check=False)
            if result.returncode not in (_FILES_MATCH, _FILES_DIFFER):
                raise RuntimeError(f'Git diff-files failed: {result.stderr.decode(errors="replace").strip()}')
            return result.returncode == _FILES_MATCH

    def commit_snapshot(self, language: str, staged: Path,
                        blobs: dict[str, bytes] | None = None) -> tuple[str, bool]:
        """Commit *staged* plus exact *blobs* (``{path: bytes}``) as observed.

        Returns ``(commit, created)``; no commit is made when the tree equals
        the observed one. *staged* is removed.
        """
        language = valid_language(language)
        try:
            with self.locked(language):
                for path, data in sorted((blobs or {}).items()):
                    relative = self._pathspecs([path])[0][len(GLOB_MAGIC):]
                    oid = self._git('hash-object', '-w', '--stdin', data=data).stdout.decode().strip()
                    self._git('update-index', '--add', '--cacheinfo', f'{FILE_MODE},{oid},{relative}', index=staged)
                tree = self._git('write-tree', index=staged).stdout.decode().strip()
                observed = self._ref(OBSERVED + language)
                if observed is not None:
                    if self._git('rev-parse', observed + '^{tree}').stdout.decode().strip() == tree:
                        return observed, False
                parents = ('-p', observed) if observed else ()
                commit = self._git('commit-tree', tree, *parents, '-m', f'{language} observed').stdout.decode().strip()
                self._move(OBSERVED + language, commit, observed)
                return commit, True
        finally:
            staged.unlink(missing_ok=True)

    def record(self, language: str, paths: list[str], *, build: str | None = None) -> tuple[str, bool]:
        """Stage and commit the working files in one step (tests, tools).

        With *build*, a first snapshot is also that build's published one.
        """
        commit, created = self.commit_snapshot(language, self.stage(language, paths))
        if build is not None and self.state(language, build)[1] is None:
            self.publish(language, commit, build=build)
        return commit, created

    def publish(self, language: str, commit: str, *, build: str, expected: str | None = None) -> None:
        """Mark *commit* (a recorded snapshot) as published by *build*.

        *expected* is the published snapshot the caller last read; the ref
        moves only if it still names that snapshot.
        """
        language = valid_language(language)
        if not OID.fullmatch(commit):
            raise ValueError('Expected a complete commit SHA')
        name = published_ref(build, language)
        with self.locked(language):
            current = self._ref(name)
            if expected is not None and current != expected:
                raise Conflict(f'{name} is {current}, expected {expected}')
            base = self._git('merge-base', '--is-ancestor', commit, OBSERVED + language, check=False)
            if base.returncode:
                raise ValueError(f'{commit} is not a recorded snapshot of {language}')
            self._move(name, commit, current)

    def pending(self, language: str, build: str) -> list[str]:
        """Paths whose observed content differs from the build's published snapshot."""
        observed, published = self.state(language, build)
        if observed is None or observed == published:
            return []
        with self.locked():
            if published is None:
                result = self._git('ls-tree', '-r', '--name-only', '-z', observed)
            else:
                result = self._git('diff', '--name-only', '--no-renames', '-z', published, observed)
        return sorted(name for name in result.stdout.decode().split('\0') if name)

    def diff(self, language: str, build: str, path: str, *, context: int = 0) -> bytes:
        """The text difference of one path between published and observed."""
        observed, published = self.state(language, build)
        has_difference = observed is not None and published is not None and observed != published
        if not has_difference:
            return b''
        with self.locked():
            return self._git('diff', f'-U{int(context)}', '--no-renames', '--no-color',
                             published, observed, '--', Path(path).as_posix()).stdout

    def blob(self, revision: str, path: str) -> bytes:
        """The content of *path* in snapshot *revision*."""
        with self.locked():
            return self._git('cat-file', 'blob', f'{revision}:{Path(path).as_posix()}').stdout

    # -- object store maintenance (this class is its only owner) ----------
    #
    # Environment histories and source snapshots share one object store, so
    # every operation that packs, rewrites or deletes objects lives here, with
    # one locking policy: work is detected under the shared lock and the
    # exclusive lock is taken only when there is work.

    def _objects(self) -> dict[str, int]:
        """``git count-objects -v`` as numbers."""
        lines = self._git('count-objects', '-v').stdout.decode().splitlines()
        return {key: int(value) for key, value in (line.split(': ', 1) for line in lines)}

    def _loose(self) -> int:
        return self._objects()[_ObjectCount.COUNT]

    @property
    def packs(self) -> Path:
        """The pack directory of the object store."""
        return self.repo / _PACK_FOLDER

    def pack_files(self, *, smaller_than: int | None = None) -> list[Path]:
        """Every pack (``pack-*.pack``), or only those below *smaller_than* bytes."""
        return sorted(path for path in self.packs.glob(PACK_GLOB)
                      if smaller_than is None or path.stat().st_size < smaller_than)

    def stale_temporaries(self) -> list[Path]:
        """What killed processes left in the repository home; removed by :meth:`remove_stale_temporaries`.

        Each kind is matched by its owner's rule, never by age or name alone:

        * Git's temporary pack files and lock files (``objects/pack/tmp_*``,
          ``packed-refs.lock``, ``refs/**.lock``): regular files older than any
          Git process of ours may run (:data:`GIT_TIMEOUT_SECONDS`). They are
          removed under the exclusive lock, where no Git process of ours runs,
          but a Git child orphaned when only its Python parent was killed, or
          an outside Git command, may still hold a younger one (P44 run 3: a
          running writer's temporary pack made a run wait 1.4 s).
        * Index copies (``index/.<lang>.<pid>-*.idx``): the process that made
          the copy no longer exists. A copy lives from :meth:`stage` to
          :meth:`commit_snapshot` across a render, outside every lock.
        * Repository creation stages (``.mihr-init-*``): real folders.
          :meth:`initialize` runs inside the shared or the exclusive lock, so
          under the exclusive lock any stage is a killed creation's.
        """
        limit = time.time() - GIT_TIMEOUT_SECONDS
        found = []
        git_files = [*self.packs.glob(TEMPORARY_PACKS), self.repo / _PACKED_REFS_LOCK, *self._ref_locks()]
        for path in git_files:
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue  # its writer finished meanwhile
            if S_ISREG(info.st_mode) and info.st_mtime < limit:
                found.append(path)
        for path in self.indexes.glob('.*' + _INDEX_COPY_SUFFIX):
            named = _INDEX_COPY_NAME.fullmatch(path.name)
            owner = None if named is None else parse_process_id(named['pid'])
            if owner is None or process_exists(owner):
                continue
            try:
                is_regular = S_ISREG(path.lstat().st_mode)
            except FileNotFoundError:
                continue
            if is_regular:
                found.append(path)
        for path in self.home.glob(_INIT_STAGE_PREFIX + '*'):
            try:
                is_folder = S_ISDIR(path.lstat().st_mode)
            except FileNotFoundError:
                continue
            if is_folder:
                found.append(path)
        return found

    def _ref_locks(self) -> Iterator[Path]:
        """Git's lock files under ``refs/`` (``<ref>.lock``, left by a killed ``update-ref``)."""
        for folder, _, names in os.walk(self.repo / _REFS_FOLDER):
            yield from (Path(folder, name) for name in names if name.endswith(LOCK_SUFFIX))

    def remove_stale_temporaries(self) -> int:
        """Delete :meth:`stale_temporaries` under the exclusive lock; the count removed.

        Detected first without the lock, which is taken only when there is
        work; every entry is checked again under it. An entry already gone
        (removed by its own process meanwhile) is skipped; one whose removal
        fails otherwise is reported and kept for the next run: cleanup never
        fails an authoritative startup.
        """
        if not self.repo.is_dir():
            return 0
        if not self.stale_temporaries():
            return 0
        with self.locked(exclusive=True):
            removed, failed = [], []
            for path in self.stale_temporaries():
                try:
                    if S_ISDIR(path.lstat().st_mode):
                        shutil.rmtree(path)
                    else:
                        path.unlink()
                except FileNotFoundError:
                    continue
                except OSError as exc:
                    failed.append(f'{path}: {exc}')
                    continue
                removed.append(path)
            for folder in {path.parent for path in removed}:
                fsync_path(folder, directory=True)
            if failed:
                print(f'MIHR repository kept {len(failed)} stale temporaries it could not remove: '
                      + '; '.join(failed), flush=True)
            return len(removed)

    def compact(self, *, minimum_loose: int = COMPACT_LOOSE) -> dict | None:
        """Pack loose snapshot objects for every language (one policy).

        The loose count is read under the shared lock first: the exclusive
        lock waits for every writer, and taking it after each save only to
        find nothing to do delayed durable records by up to 1.9 s (sessions
        qualification).
        """
        started = time.perf_counter()
        with self.locked():
            if self._loose() < minimum_loose:
                return None
        with self.locked(exclusive=True):
            before = self._loose()
            if before < minimum_loose:
                return None
            self._git('repack', '--geometric=2', '-d', '-q', '--write-midx', '--no-write-bitmap-index')
            self._git('prune-packed', '-q')
            fsync_path(self.packs, directory=True)
            after = self._objects()
            return {MaintenanceMetric.LOOSE_BEFORE.value: before, MaintenanceMetric.LOOSE_AFTER.value: after[_ObjectCount.COUNT],
                    MaintenanceMetric.PACK_KIB.value: after[_ObjectCount.SIZE_PACK],
                    MaintenanceMetric.MS.value: round((time.perf_counter() - started) * MS_PER_SECOND, _TIMING_DECIMALS)}

    def merge_small_packs(self, *, minimum_packs: int, smaller_than: int) -> dict | None:
        """Merge the packs below *smaller_than* bytes once there are *minimum_packs* of them.

        Every environment save adds one small pack, and each Git process's
        cost grows with the number of packs (measured: +69 ms per save after
        1,200 saves). ``git pack-objects --stdin-packs`` copies their objects
        (deltas reused) into one new pack, and ``multi-pack-index expire``
        deletes the packs it made redundant. Large packs (catalogue snapshots)
        and loose objects are left to :meth:`compact`: rolling them up here
        took 675-957 ms per run (P44 run 1). No ref is deleted and every
        object stays in a pack; Git writes and syncs the new pack before it
        expires the ones it replaces. Runs beside writers (shared lock plus
        the maintenance lock: under the exclusive lock each run first waited
        0.7-0.95 s for the snapshot writers, P44 run 2).
        """
        with self.maintenance():
            small = [path.name for path in self.pack_files(smaller_than=smaller_than)]
            if len(small) < max(minimum_packs, _MIN_MERGED_PACKS):
                return None
            before = len(self.pack_files())
            merged = self._git('pack-objects', '--stdin-packs', '-q', '--delta-base-offset', str(self.packs / 'pack'),
                               data=('\n'.join(small) + '\n').encode()).stdout.decode().strip()
            if not OID.fullmatch(merged):
                raise RuntimeError(f'Unexpected pack name from Git: {merged!r}')
            # Objects present in several packs resolve to the merged pack, so
            # expire finds the small packs unreferenced and deletes them.
            self._git('multi-pack-index', 'write', f'--preferred-pack=pack-{merged}.pack')
            self._git('multi-pack-index', 'expire')
            fsync_path(self.packs, directory=True)
            return {MaintenanceMetric.PACKS_BEFORE.value: before, MaintenanceMetric.PACKS_AFTER.value: len(self.pack_files()),
                    MaintenanceMetric.SMALL_PACKS_MERGED.value: len(small)}

    def refresh_pack_index(self, *, minimum_packs: int) -> bool:
        """Rewrite the multi-pack index when there are *minimum_packs* packs and it is older than one of them."""
        with self.maintenance():
            pack_times = [path.stat().st_mtime_ns for path in self.packs.glob(_PACK_INDEX_GLOB)]
            if len(pack_times) < minimum_packs:
                return False
            table = self.packs / _MULTI_PACK_INDEX
            is_table_current = table.is_file() and table.stat().st_mtime_ns >= max(pack_times)
            if is_table_current:
                return False
            self._git('multi-pack-index', 'write')
            fsync_path(self.packs, directory=True)
            return True

    def _loose_refs(self) -> Iterator[Path]:
        """Loose ref files under ``refs/`` that ``pack-refs`` packs: a regular file naming one object.

        Anything else stays loose after ``pack-refs`` and must not make every
        start take the exclusive lock: Git's ``.lock`` files, names Git refuses
        as refs (a leading dot, such as ``.DS_Store``), symbolic or broken refs.
        """
        for folder, _, names in os.walk(self.repo / _REFS_FOLDER):
            for name in names:
                if name.startswith('.') or name.endswith(LOCK_SUFFIX):
                    continue
                path = Path(folder, name)
                try:
                    is_ref = path.is_file() and not path.is_symlink() and OID.fullmatch(
                        path.read_bytes().strip().decode('ascii', 'replace')) is not None
                except OSError:
                    continue  # moved or packed meanwhile
                if is_ref:
                    yield path

    def pack_refs(self) -> int:
        """Move every loose ref into Git's ``packed-refs`` file; the number of loose ref files packed.

        Every receipt pin is one loose ref file (4 KiB each, and listings slow
        down with their number: C5 inventory ``measurements.md``). Git's own
        ``pack-refs --all`` stores them in one file and deletes nothing: every
        ref keeps its name and commit, so all history stays stored (packed
        refs do not bound object storage). Run at startup by
        ``EnvironmentGit.retain``.

        Whether a loose ref exists is checked under the shared lock; the
        exclusive lock is taken only when one does. A ``packed-refs.lock``
        left by a killed process is removed beforehand by
        :meth:`remove_stale_temporaries` (``EnvironmentGit.retain`` calls it
        first). A lock still present is possibly held by a live Git process
        (an orphaned child, an outside command): packing is skipped for this
        start (returns 0) and nothing is raised, since a failure here would
        fail an authoritative startup.

        Cost (C5 L1 independent review, same hour, n = 15 per arm, two rounds,
        64 pins, shared machine): +62 to +117 ms per language on the startup
        critical path after a session with saves (each save leaves its pin and
        HEAD loose); no-op starts are unchanged.

        Durability: Git syncs the ``packed-refs`` file (``core.fsync=all``) but
        not the directory entry its rename makes, and then deletes the loose
        refs. A first ``pack-refs --no-prune`` writes the packed copy and the
        directory is synced before the second run prunes any loose file, so a
        crash at any point leaves every ref loose, durably packed, or both
        with the same commit (a loose file whose deletion is lost names the
        same commit as its packed entry).
        """
        if not self.repo.is_dir():
            return 0
        with self.locked():
            if next(self._loose_refs(), None) is None:
                return 0
        with self.locked(exclusive=True):
            loose = sum(1 for _ in self._loose_refs())
            if not loose:
                return 0
            if os.path.lexists(self.repo / _PACKED_REFS_LOCK):
                return 0  # possibly held by a live Git process: a later start packs
            self._git('pack-refs', '--all', '--no-prune')
            fsync_path(self.repo, directory=True)
            self._git('pack-refs', '--all')
            return loose

    def collect_unreachable(self) -> dict:
        """Rewrite every pack into one, dropping only objects no ref reaches.

        Objects of an interrupted save that no ref names yet are dropped. A
        staging ref left by a killed process, and the pin of a transaction
        whose receipt was never written, are refs: their objects are kept.

        Runs under the exclusive lock. Temporary pack files are not this
        method's: :meth:`remove_stale_temporaries` removes them by the one
        age rule, since an orphaned Git child may still write a young one.
        ``git repack -a -d`` writes and syncs the new pack before it deletes
        the old ones, so an interruption leaves either set readable; it also
        writes the multi-pack index, so the index never names deleted packs.
        """
        with self.locked(exclusive=True):
            before = len(self.pack_files())
            self._git('repack', '-a', '-d', '-q', '--write-midx', '--no-write-bitmap-index')
            fsync_path(self.packs, directory=True)
            return {MaintenanceMetric.PACKS_BEFORE.value: before,
                    MaintenanceMetric.PACKS_AFTER.value: len(self.pack_files())}
