"""Document gettext domains for PO references to included source fragments."""

from collections import defaultdict
from os.path import normpath
from pathlib import Path
import json
import re

from translations.compiler_receipt import durable_json


FILENAME = ".included-source-owners.json"
INCLUDE = re.compile(r"^\s*\.\.\s+include::\s+([^\n]+?)\s*$", re.MULTILINE)


def read(doctree_dir):
    try:
        state = json.loads((doctree_dir / FILENAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if isinstance(state, dict) and all(
        isinstance(owners, list) and all(isinstance(owner, str) for owner in owners)
        for owners in state.values()
    ):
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
            if path.suffix == ".rst":
                continue
            try:
                relative = Path(normpath(srcdir / path)).relative_to(srcdir)
            except ValueError:
                continue
            if relative.suffix in {".frag", ".inc", ".txt"}:
                owners[relative.as_posix()].add(doc)
    state = {path: sorted(documents) for path, documents in owners.items()}
    doctree_dir = Path(app.doctreedir)
    previous = read(doctree_dir)
    # A failed include open can make Docutils forget the dependency. Keep
    # its previous owners while it is absent so restoration rereads them.
    for path, documents in (previous or {}).items():
        if path in state or Path(path).is_absolute() or '..' in Path(path).parts:
            continue
        source = srcdir / path
        remaining = sorted(set(documents) & app.env.found_docs)
        if remaining and not source.exists():
            state[path] = remaining
    if previous != state:
        durable_json(doctree_dir / FILENAME, state)


def discover(srcdir):
    """Find include owners for a cold standalone translated build."""
    parents = defaultdict(set)
    visited = set()

    def scan(path):
        if path in visited or not path.is_file():
            return
        visited.add(path)
        for name in INCLUDE.findall(path.read_text(encoding="utf-8")):
            # Sphinx treats absolute include arguments as source-root-relative.
            target = ((srcdir / name.lstrip("/")) if name.startswith("/") else (path.parent / name)).resolve()
            if target.is_relative_to(srcdir):
                parents[target].add(path)
                scan(target)

    for source in srcdir.rglob("*.rst"):
        scan(source)

    def domains(path):
        seen = {path}
        queue = list(parents[path])
        while queue:
            owner = queue.pop()
            if owner in seen:
                continue
            seen.add(owner)
            if owner.suffix == ".rst":
                yield owner.relative_to(srcdir).with_suffix("").as_posix()
            queue.extend(parents.get(owner, ()))

    return {path.relative_to(srcdir).as_posix(): sorted(set(domains(path)))
            for path in parents if path.suffix != ".rst"}
