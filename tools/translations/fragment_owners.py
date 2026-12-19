"""Document gettext domains for PO references to included source fragments."""

from collections import defaultdict
from os.path import normpath, pardir
from pathlib import Path
import json
import re

from common.constants import FILE_ENCODING, RST_SUFFIX
from translations.compiler_receipt import durable_json


FILENAME = ".included-source-owners.json"
INCLUDE = re.compile(r"^\s*\.\.\s+include::\s+([^\n]+?)\s*$", re.MULTILINE)
# Suffixes of included source fragments whose messages a document's PO domain owns.
FRAGMENT_SUFFIXES = frozenset({".frag", ".inc", ".txt"})
# Leading character of an include argument relative to the source root.
SOURCE_ROOT_PREFIX = "/"


def _is_owner_map(state):
    """Whether *state* maps each fragment path to a list of owner document names."""
    if not isinstance(state, dict):
        return False
    return all(isinstance(owners, list) and all(isinstance(owner, str) for owner in owners)
               for owners in state.values())


def _is_inside_source(path):
    """Whether the relative *path* stays inside the source root (not absolute, no parent step)."""
    parts = Path(path)
    return not parts.is_absolute() and pardir not in parts.parts


def read(doctree_dir):
    try:
        state = json.loads((doctree_dir / FILENAME).read_text(encoding=FILE_ENCODING))
    except (OSError, ValueError):
        return None
    if _is_owner_map(state):
        return state
    return None


def publish(app):
    """Record Sphinx's actual dependencies after a successful HTML build."""
    srcdir = Path(app.srcdir)
    owners = defaultdict(set)
    for doc, dependencies in app.env.dependencies.items():
        if doc not in app.env.found_docs:
            continue
        for dependency in dependencies:
            path = Path(dependency)
            if path.suffix == RST_SUFFIX:
                continue
            try:
                relative = Path(normpath(srcdir / path)).relative_to(srcdir)
            except ValueError:
                continue
            if relative.suffix in FRAGMENT_SUFFIXES:
                owners[relative.as_posix()].add(doc)
    state = {path: sorted(documents) for path, documents in owners.items()}
    doctree_dir = Path(app.doctreedir)
    previous = read(doctree_dir)
    # A failed include open can make Docutils forget the dependency. Keep
    # its previous owners while it is absent so restoration rereads them.
    for path, documents in (previous or {}).items():
        is_recorded = path in state
        if is_recorded or not _is_inside_source(path):
            continue
        source = srcdir / path
        remaining = sorted(set(documents) & app.env.found_docs)
        is_absent_with_owners = bool(remaining) and not source.exists()
        if is_absent_with_owners:
            state[path] = remaining
    if previous != state:
        durable_json(doctree_dir / FILENAME, state)


def discover(srcdir):
    """Find include owners for a cold standalone translated build."""
    parents = defaultdict(set)
    visited = set()

    def scan(path):
        is_scanned = path in visited
        if is_scanned or not path.is_file():
            return
        visited.add(path)
        for name in INCLUDE.findall(path.read_text(encoding=FILE_ENCODING)):
            # Sphinx treats absolute include arguments as source-root-relative.
            is_root_relative = name.startswith(SOURCE_ROOT_PREFIX)
            base = srcdir / name.lstrip(SOURCE_ROOT_PREFIX) if is_root_relative else path.parent / name
            target = base.resolve()
            if target.is_relative_to(srcdir):
                parents[target].add(path)
                scan(target)

    for source in srcdir.rglob(f"*{RST_SUFFIX}"):
        scan(source)

    def domains(path):
        seen = {path}
        queue = list(parents[path])
        while queue:
            owner = queue.pop()
            if owner in seen:
                continue
            seen.add(owner)
            if owner.suffix == RST_SUFFIX:
                yield owner.relative_to(srcdir).with_suffix("").as_posix()
            queue.extend(parents.get(owner, ()))

    return {path.relative_to(srcdir).as_posix(): sorted(set(domains(path)))
            for path in parents if path.suffix != RST_SUFFIX}
