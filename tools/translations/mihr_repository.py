"""One private MIHR Git repository per Blender Manual installation.

The repository records snapshots of the files each language renders from:
the English sources and, for a translation, its catalogue, at their
relative paths in the checkout. Every language has two refs:

``refs/sources/observed/<lang>``
    the latest snapshot recorded for the language;
``refs/sources/published/<lang>``
    the snapshot the current HTML, doctrees and Find records correspond to.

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

from translations.environment_git import (
    OID, ZERO, _create_parents, _git_env, _identity, _json, _owned_directory, _sync,
)


OBSERVED = 'refs/sources/observed/'
PUBLISHED = 'refs/sources/published/'
LANGUAGE = re.compile(r'[a-z][a-z0-9_-]*')
# Loose objects that trigger repacking during a session: each catalogue
# snapshot adds one loose blob of the whole catalogue (about 6 MB compressed
# for 20 MB); repacking stores later versions as deltas.
COMPACT_LOOSE = 16
IDENTITY = dict(GIT_AUTHOR_NAME='MIHR', GIT_AUTHOR_EMAIL='mihr@localhost',
                GIT_COMMITTER_NAME='MIHR', GIT_COMMITTER_EMAIL='mihr@localhost')


class Conflict(RuntimeError):
    """A ref moved since it was read (another writer published first)."""


class MihrRepository:
    def __init__(self, parent, checkout):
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
        result = subprocess.run(command, input=data, capture_output=True, env=env, timeout=120,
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
            fcntl.flock(handle, mode)
            yield

    @contextmanager
    def _locked(self, language=None, *, exclusive=False):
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
                        self._initialize()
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

    def _initialize(self):
        with tempfile.TemporaryDirectory(prefix='.mihr-init-', dir=self.home) as staging:
            prepared = Path(staging) / 'mihr.git'
            prepared.mkdir(mode=0o700)
            result = subprocess.run(
                ('git', 'init', '--bare', '--object-format=sha1', '--initial-branch=sources',
                 '--template=', str(prepared)), env=_git_env(), capture_output=True, timeout=90)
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

    def _pathspecs(self, paths):
        specs = []
        for path in paths:
            relative = Path(path)
            if relative.is_absolute() or '..' in relative.parts:
                raise ValueError(f'MIHR paths must be relative to the checkout: {path}')
            specs.append(':(glob)' + relative.as_posix())
        if not specs:
            raise ValueError('A MIHR snapshot needs at least one path')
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

    def state(self, language):
        """``(observed, published)`` commit names, ``None`` when unregistered."""
        language = self._language(language)
        with self._locked():
            return self._ref(OBSERVED + language), self._ref(PUBLISHED + language)

    def languages(self):
        with self._locked():
            result = self._git('for-each-ref', '--format=%(refname)', OBSERVED)
        return sorted(line[len(OBSERVED):] for line in result.stdout.decode().split())

    def record(self, language, paths, *, published=False):
        """Record the files under *paths* as the language's observed snapshot.

        Registers the language on first use; a first snapshot is also its
        published one when *published* is true (the native build that
        registers it). Returns ``(commit, created)``: no commit is made when
        the tree is unchanged.
        """
        language = self._language(language)
        specs = self._pathspecs(paths)
        started = time.perf_counter()
        with self._locked(language):
            index = self.indexes / language
            self._git('add', '--all', '--force', '--', *specs, index=index)
            tree = self._git('write-tree', index=index).stdout.decode().strip()
            observed = self._ref(OBSERVED + language)
            if observed is not None:
                current = self._git('rev-parse', observed + '^{tree}').stdout.decode().strip()
                if current == tree:
                    self.last_ms = round((time.perf_counter() - started) * 1000, 1)
                    return observed, False
            parents = ('-p', observed) if observed else ()
            commit = self._git('commit-tree', tree, *parents, '-m', f'{language} observed').stdout.decode().strip()
            self._move(OBSERVED + language, commit, observed)
            if observed is None and published:
                self._move(PUBLISHED + language, commit, None)
            self.last_ms = round((time.perf_counter() - started) * 1000, 1)
            return commit, True

    def publish(self, language, commit, *, expected=None):
        """Mark *commit* (a recorded snapshot) as published for the language.

        *expected* is the published snapshot the caller rendered from; the ref
        moves only if it still names that snapshot.
        """
        language = self._language(language)
        if not OID.fullmatch(commit):
            raise ValueError('Expected a complete commit SHA')
        with self._locked(language):
            current = self._ref(PUBLISHED + language)
            if expected is not None and current != expected:
                raise Conflict(f'{PUBLISHED + language} is {current}, expected {expected}')
            base = self._git('merge-base', '--is-ancestor', commit, OBSERVED + language, check=False)
            if base.returncode:
                raise ValueError(f'{commit} is not a recorded snapshot of {language}')
            self._move(PUBLISHED + language, commit, current)

    def pending(self, language):
        """Paths whose observed content differs from the published snapshot."""
        observed, published = self.state(language)
        if observed is None or observed == published:
            return []
        with self._locked():
            if published is None:
                result = self._git('ls-tree', '-r', '--name-only', '-z', observed)
            else:
                result = self._git('diff', '--name-only', '--no-renames', '-z', published, observed)
        return sorted(name for name in result.stdout.decode().split('\0') if name)

    def diff(self, language, path, *, context=0):
        """The text difference of one path between published and observed."""
        observed, published = self.state(language)
        if observed is None or published is None or observed == published:
            return b''
        with self._locked():
            return self._git('diff', f'-U{int(context)}', '--no-renames', '--no-color',
                             published, observed, '--', Path(path).as_posix()).stdout

    def blob(self, revision, path):
        with self._locked():
            return self._git('cat-file', 'blob', f'{revision}:{Path(path).as_posix()}').stdout

    def compact(self, *, minimum_loose=COMPACT_LOOSE):
        """Pack loose snapshot objects for every language (one policy)."""
        started = time.perf_counter()
        with self._locked(exclusive=True):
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


def for_config(config):
    return MihrRepository(config.path_for_private_git_livehtml, config.project_root)
