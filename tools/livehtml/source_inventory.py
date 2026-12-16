"""Classify touched source paths against the last successful native build."""

from hashlib import sha256
import os
from pathlib import Path
from stat import S_ISREG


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
            if name in self.files and directory.is_dir():
                raise ValueError(f'A source file was replaced by a directory: {name}')
            if not name.endswith('/') and name not in structural:
                # An editor can touch a parent directory as well as the file.
                if directory.is_dir():
                    continue
                if directory.exists() or name in self.files or name in pending:
                    candidates.add(name)
                    continue
            prefix = name.rstrip('/') + '/'
            known = self.files.keys() | pending.keys() | self.missing_includes
            descendants = {path for path in known if path.startswith(prefix)}
            candidates.update(descendants)
            if not directory.is_dir():
                if not name.endswith('/'):
                    candidates.add(name)
                continue
            if directory.is_symlink():
                raise ValueError(f'Linked source directory: {name}')
            for folder, dirs, files in os.walk(directory, onerror=_raise):
                dirs[:] = [item for item in dirs if not item.startswith('.')]
                if any((Path(folder) / item).is_symlink() for item in dirs):
                    raise ValueError(f'Linked directory below source event: {name}')
                for file in files:
                    if file.startswith('.'):
                        continue
                    path = Path(folder) / file
                    relative = path.relative_to(self.root).as_posix()
                    if path.suffix in {'.rst', '.inc', '.frag', '.txt'} or relative in known:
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
            if (path.suffix not in {'.rst', '.inc', '.frag', '.txt'}
                    and prior is None and name not in self.missing_includes):
                # An unowned editor file has no independent document lifecycle.
                # A changed RST in the same batch discovers any new include.
                continue
            if not S_ISREG(info.st_mode) or path.resolve(strict=True) != path:
                raise ValueError(f'Linked or non-regular source: {name}')
            version = _version(info)
            if prior is not None and version == prior[0]:
                continue
            with path.open('rb') as stream:
                before = _version(os.fstat(stream.fileno()))
                digest = sha256()
                while chunk := stream.read(65536):
                    digest.update(chunk)
                after = _version(os.fstat(stream.fileno()))
            if version != before or before != after or after != _version(path.lstat()):
                raise ValueError(f'Source changed while classifying: {name}')
            value = digest.digest()
            updates[name] = (version, value)
            if prior is None or prior[1] != value:
                effective.add(name)
        return effective, updates

    def verify(self, updates):
        for name, expected in updates.items():
            path = self.root / name
            try:
                version = _version(path.lstat())
            except (FileNotFoundError, NotADirectoryError):
                version = None
            if version != (expected[0] if expected is not None else None):
                raise ValueError(f'Source changed before reconciliation completed: {name}')

    def commit(self, updates):
        for name, value in updates.items():
            if value is None:
                if name in self.files and not name.endswith('.rst'):
                    self.missing_includes.add(name)
                self.files.pop(name, None)
            else:
                self.files[name] = value
                self.missing_includes.discard(name)


def _raise(error):
    raise error
