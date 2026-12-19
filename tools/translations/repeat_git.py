"""REPEAT records in the private MIHR repository (REPEAT-JSON.md §4, step 2).

One language's REPEAT files for one build root are the tree of
``refs/repeat/<build>/<lang>``:

- ``manifest.json``;
- ``english/<k[:2]>/<k>.json``: a document's English occurrence file;
- ``translations/<k[:2]>/<k>.json``: its translation file;

where ``k`` is the sha256 of the document name. The files are opaque bytes
here; ``build_files/extensions/repeatable_json.py`` defines them. An English
occurrence file has the same bytes in every language whose build extracted
the same occurrences, so the languages' trees name one Git blob for it: Git
stores the English text once (requirement 15: Git's own content addressing,
no second format). A page whose extraction differs by language, such as a
title Sphinx generates in the target language ("Todo", "À faire"), keeps its
own blob, so nothing is lost and no language overwrites another.

An update writes only the files whose bytes changed. It compares Git blob
names, so unchanged files are neither read nor written. A document that no
longer exists loses both files. An update that changes nothing makes no
commit.

Synchronization strategy: every operation holds the repository lock shared
(:meth:`MihrRepository.locked`) and this store's lock
(``<home>/.repeat-<build>-<lang>.lock``), in that order. Languages have
their own refs, so they update in parallel. The ref moves last, by
compare-and-swap, after the pack and its directory are synced, so a process
killed before that leaves the previous head intact.
"""

from __future__ import annotations

from contextlib import contextmanager
import fcntl
from hashlib import sha1, sha256
from pathlib import Path
import tempfile
import time
from typing import Generator
import uuid

from translations.git_commands import run_git
from translations.mihr_repository import MihrRepository, build_key, valid_language
from translations.private_git import OID, ZERO, canonical_json, fsync_path, owned_lock

SCHEMA = 1
MANIFEST = 'manifest.json'
ENGLISH = 'english/'
TRANSLATIONS = 'translations/'


def document_key(docname: str) -> str:
    """``<k[:2]>/<k>.json`` of *docname* (the environment's freshness-record scheme)."""
    if not isinstance(docname, str) or not docname:
        raise ValueError('A REPEAT document needs a document name')
    key = sha256(docname.encode()).hexdigest()
    return f'{key[:2]}/{key}.json'


def blob_name(data: bytes) -> str:
    """The Git (SHA-1) object name of *data* as a blob, without asking Git."""
    return sha1(b'blob %d\0' % len(data) + data).hexdigest()


class RepeatGit:
    """One language's REPEAT files for one build root."""

    def __init__(self, parent: Path, checkout: Path, build_root: Path, language: str):
        self.language = valid_language(language)
        self.store = MihrRepository(parent, checkout)
        self.repo = self.store.repo
        build = build_key(build_root)
        self.head_ref = f'refs/repeat/{build}/{self.language}'
        self.staging_prefix = f'refs/mihr/{build}/{self.language}/repeat-staging-'
        self.lock_file = self.store.home / f'.repeat-{build}-{self.language}.lock'
        self.manifest = canonical_json(dict(schema=SCHEMA, build=build, language=self.language))
        # The last update: files written and removed (counts), time in ms.
        self.work: dict[str, float] = {}

    @contextmanager
    def _locked(self) -> Generator[None]:
        with self.store.locked(), owned_lock(self.lock_file, fcntl.LOCK_EX):
            yield

    def _git(self, *args, data=None, check=True):
        return run_git(self.repo, args, config=('fastimport.unpackLimit=0',), data=data, check=check)

    def _head(self) -> str | None:
        result = self._git('rev-parse', '--verify', '--quiet', self.head_ref + '^{commit}', check=False)
        if result.returncode:
            return None
        head = result.stdout.decode().strip()
        if not OID.fullmatch(head):
            raise ValueError(f'Unexpected object name for {self.head_ref}')
        return head

    def _tree(self, head: str | None) -> dict[str, str]:
        """``{path: blob name}`` of *head*, after checking its manifest and layout."""
        if head is None:
            return {}
        entries = {}
        for line in self._git('ls-tree', '-r', '-z', head).stdout.split(b'\0'):
            if not line:
                continue
            meta, path = line.decode().split('\t', 1)
            mode, kind, name = meta.split()
            if mode != '100644' or kind != 'blob' or not OID.fullmatch(name):
                raise ValueError(f'Unexpected REPEAT tree entry: {path}')
            entries[path] = name
        if entries.pop(MANIFEST, None) != blob_name(self.manifest):
            raise ValueError('Incompatible REPEAT manifest')
        if any(not path.startswith((ENGLISH, TRANSLATIONS)) for path in entries):
            raise ValueError('Unexpected file in the REPEAT tree')
        return entries

    def _read(self, entries: dict[str, str], paths: list[str]) -> dict[str, bytes]:
        request = b''.join(f'{entries[path]}\n'.encode() for path in paths)
        output = self._git('cat-file', '--batch', data=request).stdout if paths else b''
        result, offset = {}, 0
        for path in paths:
            end = output.index(b'\n', offset)
            name, kind, size = output[offset:end].decode().split()
            if name != entries[path] or kind != 'blob':
                raise ValueError(f'Missing REPEAT file: {path}')
            begin = end + 1
            offset = begin + int(size) + 1
            data = output[begin:offset - 1]
            if blob_name(data) != name:
                raise ValueError(f'Damaged REPEAT file: {path}')
            result[path] = data
        return result

    def _clear_staging(self) -> None:
        # Left by a process killed before its ref moved; under the REPEAT
        # lock no other writer of this store is running.
        listed = self._git('for-each-ref', '--format=%(refname)', self.staging_prefix + '*').stdout.decode().split()
        for name in listed:
            self._git('update-ref', '-d', name, check=False)

    def head(self) -> str | None:
        """The current REPEAT commit, or ``None`` before the first update."""
        with self._locked():
            return self._head()

    def documents(self, revision: str | None = None) -> dict[str, tuple[bytes, bytes]]:
        """``{document key: (English bytes, translation bytes)}`` at *revision* (default: the head)."""
        with self._locked():
            entries = self._tree(revision or self._head())
            keys = sorted(path.removeprefix(ENGLISH) for path in entries if path.startswith(ENGLISH))
            if sorted(path.removeprefix(TRANSLATIONS) for path in entries if path.startswith(TRANSLATIONS)) != keys:
                raise ValueError('A REPEAT document lacks its English or translation file')
            files = self._read(entries, sorted(entries))
        return {key: (files[ENGLISH + key], files[TRANSLATIONS + key]) for key in keys}

    def update(self, documents: dict[str, tuple[bytes, bytes]]) -> str | None:
        """Make the stored files equal *documents* (``{docname: (English, translation)}``, every document).

        Returns the new commit, or ``None`` when nothing changed.
        """
        started = time.perf_counter()
        wanted = {}
        for docname, (english, translation) in documents.items():
            key = document_key(docname)
            wanted[ENGLISH + key] = english
            wanted[TRANSLATIONS + key] = translation
        if len(wanted) != 2 * len(documents):
            raise ValueError('Two document names share a REPEAT key')
        with self._locked():
            self._clear_staging()
            head = self._head()
            stored = self._tree(head)
            written = sorted(path for path, data in wanted.items() if stored.get(path) != blob_name(data))
            removed = sorted(set(stored) - set(wanted))
            self.work = dict(written=len(written), removed=len(removed), documents=len(documents))
            revision = None
            if head is None or written or removed:
                revision = self._commit(head, {path: wanted[path] for path in written}, removed)
        self.work['update_ms'] = round((time.perf_counter() - started) * 1000, 1)
        return revision

    def _commit(self, head, written, removed):
        staging = self.staging_prefix + uuid.uuid4().hex
        title = f'REPEAT {self.language}: {len(written)} written, {len(removed)} removed'.encode()
        body = [f'commit {staging}\nmark :1\ncommitter MIHR <mihr@localhost> {int(time.time())} +0000\n'
                f'data {len(title)}\n'.encode(), title + b'\n']
        if head:
            body.append(f'from {head}\n'.encode())
        else:
            body.append(f'M 100644 inline {MANIFEST}\ndata {len(self.manifest)}\n'.encode() + self.manifest + b'\n')
        body.extend(f'D {path}\n'.encode() for path in removed)
        for path, data in written.items():
            body.extend([f'M 100644 inline {path}\ndata {len(data)}\n'.encode(), data, b'\n'])
        body.extend([b'\nget-mark :1\n', b'done\n'])
        with tempfile.TemporaryDirectory(prefix='.repeat-pack-', dir=self.store.home) as tmp:
            try:
                result = self._git('fast-import', '--quiet', '--done', '--depth=0',
                                   f'--export-pack-edges={Path(tmp) / "edges"}', data=b''.join(body))
                revision = result.stdout.decode().strip()
                if not OID.fullmatch(revision):
                    raise ValueError('Git fast-import did not name the REPEAT commit')
                # Git flushed the pack and its index (core.fsync=all), not their directory.
                fsync_path(self.repo / 'objects' / 'pack', directory=True)
                self._publish(revision, head)
            finally:
                self._git('update-ref', '-d', staging, check=False)
        return revision

    def _publish(self, revision: str, head: str | None) -> None:
        self._git('update-ref', '--no-deref', self.head_ref, revision, head or ZERO)
        fsync_path((self.repo / self.head_ref).parent, directory=True)
