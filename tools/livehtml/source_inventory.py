"""Classify touched source paths against the last successful native build."""

from hashlib import sha256
import os
from pathlib import Path
from stat import S_ISREG

from common.constants import RST_SUFFIX
from translations.compiler_receipt import SOURCE_SUFFIXES

DIRECTORY_SEPARATOR = '/'
HIDDEN_PREFIX = '.'
HASH_CHUNK_BYTES = 64 * 1024
# Positions in a file record (version, content digest); pending records
# arrive from the watcher as plain tuples.
RECORD_VERSION = 0
RECORD_DIGEST = 1


def _version(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns


class SourceInventory:
    """Keep the watcher's source versions in memory, with lazy content hashes."""

    def __init__(self, source_dir, signatures):
        self.root = source_dir
        self.files = {name: (signature, None) for name, signature in signatures.items()}
        self.missing_includes = set()

    def classify(self, sources, pending, structural=()):
        # Pending updates can already have been rendered in some languages.
        # A later event for one of these paths must supersede that snapshot.
        candidates = set()
        for name in sources:
            directory = self.root / name
            is_directory_event = name.endswith(DIRECTORY_SEPARATOR)
            if name in self.files and directory.is_dir():
                raise ValueError(f'A source file was replaced by a directory: {name}')
            if not is_directory_event and name not in structural:
                # An editor can touch a parent directory as well as the file.
                if directory.is_dir():
                    continue
                is_known_file = directory.exists() or name in self.files or name in pending
                if is_known_file:
                    candidates.add(name)
                    continue
            prefix = name.rstrip(DIRECTORY_SEPARATOR) + DIRECTORY_SEPARATOR
            known = self.files.keys() | pending.keys() | self.missing_includes
            descendants = {path for path in known if path.startswith(prefix)}
            candidates.update(descendants)
            if not directory.is_dir():
                if not is_directory_event:
                    candidates.add(name)
                continue
            if directory.is_symlink():
                raise ValueError(f'Linked source directory: {name}')
            for folder, dirs, files in os.walk(directory, onerror=_raise):
                dirs[:] = [item for item in dirs if not item.startswith(HIDDEN_PREFIX)]
                if any((Path(folder) / item).is_symlink() for item in dirs):
                    raise ValueError(f'Linked directory below source event: {name}')
                for file in files:
                    if file.startswith(HIDDEN_PREFIX):
                        continue
                    path = Path(folder) / file
                    relative = path.relative_to(self.root).as_posix()
                    is_tracked = path.suffix in SOURCE_SUFFIXES or relative in known
                    if is_tracked:
                        candidates.add(relative)

        effective, updates = set(), {}
        for name in sorted(candidates):
            path = self.root / name
            prior = pending.get(name, self.files.get(name))
            try:
                info = path.lstat()
            except (FileNotFoundError, NotADirectoryError):
                if prior is not None:
                    effective.add(name)
                    updates[name] = None
                continue
            is_unowned_file = (path.suffix not in SOURCE_SUFFIXES
                               and prior is None and name not in self.missing_includes)
            if is_unowned_file:
                # An unowned editor file has no independent document lifecycle.
                # A changed RST in the same batch discovers any new include.
                continue
            is_regular_unlinked = S_ISREG(info.st_mode) and path.resolve(strict=True) == path
            if not is_regular_unlinked:
                raise ValueError(f'Linked or non-regular source: {name}')
            version = _version(info)
            is_unchanged_version = prior is not None and version == prior[RECORD_VERSION]
            if is_unchanged_version:
                continue
            with path.open('rb') as stream:
                before = _version(os.fstat(stream.fileno()))
                digest = sha256()
                while chunk := stream.read(HASH_CHUNK_BYTES):
                    digest.update(chunk)
                after = _version(os.fstat(stream.fileno()))
            is_stable = version == before == after == _version(path.lstat())
            if not is_stable:
                raise ValueError(f'Source changed while classifying: {name}')
            value = digest.digest()
            updates[name] = (version, value)
            has_new_content = prior is None or prior[RECORD_DIGEST] != value
            if has_new_content:
                effective.add(name)
        return effective, updates

    def verify(self, updates):
        for name, expected in updates.items():
            path = self.root / name
            try:
                version = _version(path.lstat())
            except (FileNotFoundError, NotADirectoryError):
                version = None
            expected_version = expected[RECORD_VERSION] if expected is not None else None
            if version != expected_version:
                raise ValueError(f'Source changed before reconciliation completed: {name}')

    def commit(self, updates):
        for name, value in updates.items():
            if value is None:
                was_known_include = name in self.files and not name.endswith(RST_SUFFIX)
                if was_known_include:
                    self.missing_includes.add(name)
                self.files.pop(name, None)
            else:
                self.files[name] = value
                self.missing_includes.discard(name)


def _raise(error):
    raise error
