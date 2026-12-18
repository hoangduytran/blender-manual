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
sanitized environment of :mod:`environment_git`; the checkout's own ``.git``
is never opened. The text difference says which files and hunks changed;
the semantic compiler still decides what a change means.
"""

from collections.abc import Iterator
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import time

from translations.private_git import (
    OID, ZERO, _create_parents, _git_env, _identity, _json, _owned_directory, _sync, timed_flock,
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
GIT_TIMEOUT_SECONDS = 120
IDENTITY = dict(GIT_AUTHOR_NAME='MIHR', GIT_AUTHOR_EMAIL='mihr@localhost',
                GIT_COMMITTER_NAME='MIHR', GIT_COMMITTER_EMAIL='mihr@localhost')


def build_key(build_root: Path) -> str:
    """Stable name of a build root (its path and file identity)."""
    return sha256(_json(_identity(Path(build_root).resolve(strict=True)))).hexdigest()[:16]


def published_ref(build: str, language: str) -> str:
    """The ref naming what *build* published for *language*."""
    if not re.fullmatch(r'[0-9a-f]{16}', build or ''):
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
        owner = _identity(self.checkout)
        self.home = self.parent / (self.checkout.name + '-' + sha256(_json(owner)).hexdigest()[:16])
        self.repo = self.home / 'mihr.git'
        self.indexes = self.home / 'index'
        self.lock_file = self.home / '.mihr.lock'

    # -- process plumbing -------------------------------------------------

    def _git(self, *args, data=None, check=True, index=None):
        env = _git_env()
        env.update(IDENTITY)
        if index is not None:
            env['GIT_INDEX_FILE'] = str(index)
        command = ('git', '--git-dir', str(self.repo), '--work-tree', str(self.checkout),
                   '-c', 'core.fsync=all', '-c', 'core.fsyncMethod=fsync',
                   '-c', 'core.logAllRefUpdates=false', '-c', 'core.hooksPath=' + os.devnull,
                   '-c', 'gc.auto=0', '-c', 'maintenance.auto=false', '-c', 'core.autocrlf=false',
                   '-c', 'core.safecrlf=false', '-c', 'core.quotePath=false', *args)
        result = subprocess.run(command, input=data, capture_output=True, env=env, timeout=GIT_TIMEOUT_SECONDS,
                                cwd=self.checkout)
        if check and result.returncode:
            raise RuntimeError(f'Git {args[0]} failed: {result.stderr.decode(errors="replace").strip()}')
        return result

    @contextmanager
    def _flock(self, path, mode):
        fd = os.open(path, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
        with os.fdopen(fd, 'rb') as handle:
            info = os.fstat(handle.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise ValueError(f'Unsafe MIHR repository lock: {path}')
            timed_flock(handle, mode, path.name)
            yield

    @contextmanager
    def locked(self, language: str | None = None, *, exclusive: bool = False) -> Iterator[None]:
        """Shared repository lock (+ the language's own lock), or exclusive."""
        if self.parent.resolve() != self.parent:
            raise ValueError('Linked private Git parent')
        _create_parents(self.parent)
        _owned_directory(self.parent)
        for folder in (self.home, self.indexes):
            _owned_directory(folder, create=True, private=True)
        with self._flock(self.lock_file, fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH):
            if not self.repo.exists() and not self.repo.is_symlink():
                with self._flock(self.home / '.mihr.init.lock', fcntl.LOCK_EX):
                    if not self.repo.exists():
                        self.initialize()
            _owned_directory(self.repo, private=True)
            if os.path.lexists(self.repo / 'objects' / 'info' / 'alternates'):
                raise ValueError('Object alternates are invalid for the private MIHR repository')
            if language is None:
                yield
                return
            with self._flock(self.indexes / f'.{language}.lock', fcntl.LOCK_EX):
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
        with self.locked(), self._flock(self.home / '.mihr.maintenance.lock', fcntl.LOCK_EX):
            yield

    def initialize(self) -> None:
        """Create the bare repository atomically (staged, then renamed into place)."""
        with tempfile.TemporaryDirectory(prefix='.mihr-init-', dir=self.home) as staging:
            prepared = Path(staging) / 'mihr.git'
            prepared.mkdir(mode=0o700)
            result = subprocess.run(
                ('git', 'init', '--bare', '--object-format=sha1', '--initial-branch=sources',
                 '--template=', str(prepared)), env=_git_env(), capture_output=True, timeout=GIT_TIMEOUT_SECONDS)
            if result.returncode:
                raise RuntimeError(result.stderr.decode(errors='replace'))
            for file in ('HEAD', 'config'):
                _sync(prepared / file)
            for folder in ('objects/pack', 'objects', 'refs/heads', 'refs', '.'):
                _sync(prepared / folder, directory=True)
            os.rename(prepared, self.repo)
            _sync(self.home, directory=True)

    @staticmethod
    def _language(language):
        if not LANGUAGE.fullmatch(language):
            raise ValueError(f'Invalid MIHR language: {language}')
        return language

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
        language = self._language(language)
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
        language = self._language(language)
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
        language = self._language(language)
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
        language = self._language(language)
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

    def _loose(self) -> int:
        counts = dict(line.split(': ', 1) for line in self._git('count-objects', '-v').stdout.decode().splitlines())
        return int(counts['count'])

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
            counts = dict(line.split(': ', 1) for line in
                          self._git('count-objects', '-v').stdout.decode().splitlines())
            if int(counts['count']) < minimum_loose:
                return None
            self._git('repack', '--geometric=2', '-d', '-q', '--write-midx', '--no-write-bitmap-index')
            self._git('prune-packed', '-q')
            _sync(self.repo / 'objects' / 'pack', directory=True)
            after = dict(line.split(': ', 1) for line in
                         self._git('count-objects', '-v').stdout.decode().splitlines())
            return dict(loose_before=int(counts['count']), loose_after=int(after['count']),
                        pack_kib=int(after['size-pack']),
                        ms=round((time.perf_counter() - started) * 1000, 1))
