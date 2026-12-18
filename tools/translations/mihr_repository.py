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
import fcntl
import os
from pathlib import Path
import re
import tempfile
import time
import uuid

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
        if not self.parent.is_absolute() or self.parent.resolve() != self.parent:
            raise ValueError('The private Git parent must be an absolute canonical path')
        if self.parent.is_relative_to(self.checkout) or self.checkout.is_relative_to(self.parent):
            raise ValueError('The private Git parent must be separate from the checkout')
        self.home = self.parent / (self.checkout.name + '-' + short_key(file_identity(self.checkout)))
        self.repo = self.home / 'mihr.git'
        self.indexes = self.home / 'index'
        self.lock_file = self.home / '.mihr.lock'

    # -- process plumbing -------------------------------------------------

    def _git(self, *args, data=None, check=True, index=None):
        env = dict(IDENTITY)
        if index is not None:
            env['GIT_INDEX_FILE'] = str(index)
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
            if not self.repo.exists() and not self.repo.is_symlink():
                with owned_lock(self.home / '.mihr.init.lock', fcntl.LOCK_EX):
                    if not self.repo.exists():
                        self.initialize()
            owned_directory(self.repo, private=True)
            if os.path.lexists(self.repo / 'objects' / 'info' / 'alternates'):
                raise ValueError('Object alternates are invalid for the private MIHR repository')
            if language is None:
                yield
                return
            with owned_lock(self.indexes / f'.{language}.lock', fcntl.LOCK_EX):
                # Holding the language lock, no Git process of ours uses this
                # index, so a lock file left by a killed process is stale.
                stale = self.indexes / f'{language}.lock'
                if stale.is_file() and not stale.is_symlink():
                    stale.unlink()
                yield

    @contextmanager
    def maintenance(self) -> Iterator[None]:
        """Shared repository lock plus the single maintenance lock.

        For Git maintenance that is safe beside writers (``multi-pack-index
        repack`` and ``expire`` add a pack, then delete only packs whose
        objects all exist elsewhere) but must not run twice at once.
        """
        with self.locked(), owned_lock(self.home / '.mihr.maintenance.lock', fcntl.LOCK_EX):
            yield

    def initialize(self) -> None:
        """Create the bare repository atomically (staged, then renamed into place)."""
        with tempfile.TemporaryDirectory(prefix='.mihr-init-', dir=self.home) as staging:
            prepared = Path(staging) / 'mihr.git'
            prepared.mkdir(mode=PRIVATE_DIRECTORY_MODE)
            run_git(prepared, ('init', '--bare', '--object-format=sha1', '--initial-branch=sources',
                               '--template=', str(prepared)))
            for file in ('HEAD', 'config'):
                fsync_path(prepared / file)
            for folder in ('objects/pack', 'objects', 'refs/heads', 'refs', '.'):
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
            if LANGUAGE.fullmatch(index.name) and index.is_file() and not index.is_symlink():
                index.unlink()
        kept, dropped = [], []
        listed = run_git(saved, ('for-each-ref', '--format=%(refname)'), check=False) if readable else None
        names = listed.stdout.decode().split() if listed is not None and not listed.returncode else []
        for name in names:
            fetched = run_git(self.repo, ('fetch', '--quiet', '--no-tags', '--no-write-fetch-head', '--no-auto-gc',
                                          str(saved), f'+{name}:{name}'), config=SALVAGE_CONFIG,
                              env={'GIT_ALLOW_PROTOCOL': 'file'}, check=False)
            (dropped if fetched.returncode else kept).append(name)
        if kept:
            fsync_path(self.packs, directory=True)
            fsync_path(self.repo / 'refs', directory=True)
        print(f'MIHR repository damaged: kept {saved}; salvaged {len(kept)} refs, '
              f'{len(dropped)} did not validate', flush=True)
        return dict(saved=str(saved), kept=kept, dropped=dropped)

    @staticmethod
    def _pathspecs(paths) -> list[str]:
        """Glob pathspecs for checkout-relative *paths*.

        A path may carry the ``:(exclude,glob)`` magic; any other magic is
        refused, as are absolute paths and ``..``.
        """
        specs = []
        for path in paths:
            magic = EXCLUDE_MAGIC if path.startswith(EXCLUDE_MAGIC) else GLOB_MAGIC
            if path.startswith(':') and magic == GLOB_MAGIC:
                raise ValueError(f'Unsupported pathspec magic: {path}')
            relative = Path(path[len(magic):] if magic == EXCLUDE_MAGIC else path)
            if relative.is_absolute() or '..' in relative.parts:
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
            fd, name = tempfile.mkstemp(prefix=f'.{language}.', suffix='.idx', dir=self.indexes)
            with os.fdopen(fd, 'wb') as stream:
                stream.write(index.read_bytes() if index.exists() else b'')
            return Path(name)

    def unchanged(self, staged: Path, paths: list[str]) -> bool:
        """True if the working files under *paths* still match *staged*."""
        specs = self._pathspecs(paths)
        with self.locked():
            self._git('update-index', '-q', '--refresh', '--ignore-missing', index=staged, check=False)
            result = self._git('diff-files', '--quiet', '--', *specs, index=staged, check=False)
            if result.returncode not in (0, 1):
                raise RuntimeError(f'Git diff-files failed: {result.stderr.decode(errors="replace").strip()}')
            return result.returncode == 0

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
                    self._git('update-index', '--add', '--cacheinfo', f'100644,{oid},{relative}', index=staged)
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
        if observed is None or published is None or observed == published:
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
        return self._objects()['count']

    @property
    def packs(self) -> Path:
        """The pack directory of the object store."""
        return self.repo / 'objects' / 'pack'

    def pack_files(self, *, smaller_than: int | None = None) -> list[Path]:
        """Every pack (``pack-*.pack``), or only those below *smaller_than* bytes."""
        return sorted(path for path in self.packs.glob('pack-*.pack')
                      if smaller_than is None or path.stat().st_size < smaller_than)

    def stale_temporaries(self) -> list[Path]:
        """Temporary pack files older than any Git process of ours may run (left by a killed run).

        A running writer's temporary pack looks the same, so a younger file is
        never treated as debris (P44 run 3: one made a run wait 1.4 s).
        """
        limit = time.time() - GIT_TIMEOUT_SECONDS
        found = []
        for path in self.packs.glob('tmp_*'):
            try:
                if path.is_file() and path.stat().st_mtime < limit:
                    found.append(path)
            except FileNotFoundError:
                continue  # its writer finished meanwhile
        return found

    def remove_stale_temporaries(self) -> int:
        """Delete stale temporary pack files under the exclusive lock; the count removed."""
        if not self.repo.is_dir() or not self.stale_temporaries():
            return 0
        with self.locked(exclusive=True):
            temporary = self.stale_temporaries()
            for path in temporary:
                path.unlink()
            fsync_path(self.packs, directory=True)
            return len(temporary)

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
            return dict(loose_before=before, loose_after=after['count'], pack_kib=after['size-pack'],
                        ms=round((time.perf_counter() - started) * 1000, 1))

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
            if len(small) < max(minimum_packs, 2):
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
            return dict(packs_before=before, packs_after=len(self.pack_files()), small_packs_merged=len(small))

    def refresh_pack_index(self, *, minimum_packs: int) -> bool:
        """Rewrite the multi-pack index when there are *minimum_packs* packs and it is older than one of them."""
        with self.maintenance():
            pack_times = [path.stat().st_mtime_ns for path in self.packs.glob('pack-*.idx')]
            if len(pack_times) < minimum_packs:
                return False
            table = self.packs / 'multi-pack-index'
            if table.is_file() and table.stat().st_mtime_ns >= max(pack_times):
                return False
            self._git('multi-pack-index', 'write')
            fsync_path(self.packs, directory=True)
            return True

    def collect_unreachable(self) -> dict:
        """Rewrite every pack into one, dropping objects no ref reaches (after refs were retired).

        Runs under the exclusive lock, where no Git process of ours runs, so
        every temporary pack file is debris and is removed. ``git repack -a -d``
        writes and syncs the new pack before it deletes the old ones, so an
        interruption leaves either set readable; it also writes the
        multi-pack index, so the index never names deleted packs.
        """
        with self.locked(exclusive=True):
            temporary = [path for path in self.packs.glob('tmp_*') if path.is_file()]
            for path in temporary:
                path.unlink()
            before = len(self.pack_files())
            self._git('repack', '-a', '-d', '-q', '--write-midx', '--no-write-bitmap-index')
            fsync_path(self.packs, directory=True)
            return dict(packs_before=before, packs_after=len(self.pack_files()),
                        temporary_files_removed=len(temporary))
