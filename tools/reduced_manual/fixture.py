#!/usr/bin/env python3
"""Prepare, refresh and verify a Reduced Manual test project.

The Reduced Manual is a separate project directory that runs the production
implementation (Makefile, tools/, build_files/, conf.py) on one real RST
subtree with complete, independent copies of the translation catalogues::

    <target>/
      config.py                 TEST_MODE = True and the TEST_* layout
      Makefile, tools/, build_files/, pyproject.toml, requirements.txt
      tests/manual/             selected RST + direct supporting documents,
                                their images, conf.py, a generated index.rst
      tests/locale/<code>/      complete copies of locale/<code>/
      build/tests/              build root (en, vi, fr, shared, caches)
      fixture_manifest.json     what was selected and copied, with checksums
      sync_from_production.py   brings changed implementation files over

Commands::

    fixture.py prepare --production DIR --target DIR [--catalogue fr=DIR ...]
    fixture.py sync    --target DIR [--production DIR]   implementation + RST only
    fixture.py verify  --target DIR                       checksums, completeness
    fixture.py status  --target DIR
    fixture.py restore-catalogues --target DIR            put the copied catalogues back

Rules: production files are only read. ``sync`` copies a file only when its
bytes differ (keeping the production mtime) so unchanged files keep warm
caches valid; it never touches ``tests/locale``. Files that disappeared from
production are moved to ``.sync-removed/<time>/``, never deleted. Nothing here
deletes anything.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from enum import StrEnum
from pathlib import Path

from sphinx_intl.catalog import load_po

ENCODING = "utf-8"
RST_SUFFIX = ".rst"
HASH_BLOCK_BYTES = 1 << 20
SYNC_TEMP_SUFFIX = ".sync-tmp"
SYNC_REMOVED_DIR = ".sync-removed"
HOLDING_STAMP = "%Y%m%dT%H%M%S"
UTC_STAMP = "%Y-%m-%dT%H:%M:%SZ"
MANIFEST_SCHEMA = 1
JSON_INDENT = 2
MANUAL_DIR = "manual"
LOCALE_DIR = "locale"
TEST_MANUAL_DIR = Path("tests", "manual")
TEST_LOCALE_DIR = Path("tests", "locale")
CATALOGUE = Path("LC_MESSAGES", "blender_manual.po")
CONF_PY = "conf.py"
INDEX_RST = "index.rst"
CONFIG_FILENAME = "config.py"
SYNC_WRAPPER_FILENAME = "sync_from_production.py"
DEFAULT_LANGUAGES = ["vi", "fr"]
SELF_TOCTREE_ENTRY = "self"
URL_PREFIXES = ("http://", "https://")
GLOB_CHARACTERS = "*?["
DOC_SEPARATOR = "/"
# The generated root index.rst, counted with the selected and supporting documents.
ROOT_INDEX_DOCUMENTS = 1
MANIFEST = "fixture_manifest.json"
MARKER = ".reduced-manual-owned"
IMPLEMENTATION_FILES = ("Makefile", "pyproject.toml", "requirements.txt")
IMPLEMENTATION_TREES = ("tools", "build_files")
SKIP_NAMES = {"__pycache__", ".DS_Store", ".pytest_cache"}
ROOT_DOCUMENTS = ("copyright", "versions", "glossary/index")
SOURCE_DIRS = ("addons",)
BUILD_DIR = "build/tests"
SETTINGS = f'''"""Reduced Manual project settings (read by tools/common/build_config.py with ast)."""

TEST_MODE = True
TEST_DATA_DIR = "tests/manual"
TEST_SOURCE_DIRS = {SOURCE_DIRS!r}
TEST_BUILD_DIR = "{BUILD_DIR}"
TEST_LOCALE_DIR = "tests/locale"
'''


class Command(StrEnum):
    """Sub-commands of this tool."""

    PREPARE = "prepare"
    SYNC = "sync"
    VERIFY = "verify"
    STATUS = "status"
    RESTORE_CATALOGUES = "restore-catalogues"


class Selection(StrEnum):
    """Keys of the selection record (stored in the manifest)."""

    SELECTED = "selected"
    DOCUMENTS = "documents"
    SUPPORTING = "supporting"
    INCLUDES = "includes"
    IMAGES = "images"
    PRUNED_TOCTREE_ENTRIES = "pruned_toctree_entries"


class Manifest(StrEnum):
    """Manifest keys read back by ``sync``, ``verify``, ``status`` and ``restore-catalogues``."""

    PREPARED = "prepared"
    SYNCED = "synced"
    PRODUCTION = "production"
    PRODUCTION_COMMIT = "production_commit"
    COUNTS = "counts"
    DOCUMENTS = "documents"
    SOURCE_DIRS = "source_dirs"
    SELECTION = "selection"
    CATALOGUES = "catalogues"


class CatalogueFact(StrEnum):
    """Keys of :func:`catalogue_facts` and of each recorded catalogue."""

    ENTRIES = "entries"
    SHA256 = "sha256"
    ORIGIN = "origin"


class Restored(StrEnum):
    """Per-language outcome of ``restore-catalogues``."""

    UNCHANGED = "unchanged"
    FROM_ORIGIN = "restored from origin"


STATUS_KEYS = (Manifest.PREPARED, Manifest.SYNCED, Manifest.PRODUCTION, Manifest.PRODUCTION_COMMIT, Manifest.COUNTS)
VERIFIED_PROJECT_FILES = (CONFIG_FILENAME, "Makefile", "tools/common/build_config.py", "tests/manual/conf.py")


def _rst(doc: str) -> str:
    return doc + RST_SUFFIX


def _utc_now() -> str:
    return time.strftime(UTC_STAMP, time.gmtime())


def _selection_counts(selection) -> dict:
    """Selected, supporting and total document counts, plus images."""
    selected, supporting = len(selection[Selection.SELECTED]), len(selection[Selection.SUPPORTING])
    return dict(selected=selected, supporting=supporting, total_rst=selected + supporting + ROOT_INDEX_DOCUMENTS,
                images=len(selection[Selection.IMAGES]))


def _selection_files(selection) -> list[str]:
    """Source files of the selected and supporting documents."""
    return [_rst(d) for d in selection[Selection.SELECTED] + selection[Selection.SUPPORTING]]


SYNC_WRAPPER = '''#!/usr/bin/env python3
"""Bring changed implementation files over from the production checkout.

Usage: python3 sync_from_production.py [--production DIR] [--dry-run]
Never touches tests/locale (the test catalogues). See tools/reduced_manual/fixture.py.
"""
import os
import sys
from pathlib import Path

here = Path(__file__).resolve().parent
os.execv(sys.executable, [sys.executable, "-B", str(here / "tools" / "reduced_manual" / "fixture.py"),
                          "sync", "--target", str(here), *sys.argv[1:]])
'''


def sha256(path: Path) -> str:
    """Return the hexadecimal SHA-256 of a file, read in blocks of :data:`HASH_BLOCK_BYTES`."""
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(HASH_BLOCK_BYTES), b""):
            digest.update(block)
    return digest.hexdigest()


def files_under(root: Path):
    """Yield every file below *root* in sorted, deterministic order.

    Directories and files named in :data:`SKIP_NAMES` are skipped. Symbolic links
    to directories are not followed (``os.walk`` default); a missing *root*
    yields nothing.
    """
    for folder, names, files in os.walk(root):
        names[:] = sorted(n for n in names if n not in SKIP_NAMES)
        for name in sorted(files):
            if name not in SKIP_NAMES:
                yield Path(folder) / name


def _has_same_bytes(source: Path, target: Path) -> bool:
    """Whether *target* is a regular file (not a link) holding the same bytes as *source*.

    Bytes are compared only when the sizes are equal. The one comparison of
    :func:`copy_if_changed` and of a ``sync --dry-run``.
    """
    is_same_size_file = (target.is_file() and not target.is_symlink()
                         and target.stat().st_size == source.stat().st_size)
    return is_same_size_file and sha256(target) == sha256(source)


def copy_if_changed(source: Path, target: Path) -> bool:
    """Copy *source* to *target* unless *target* already holds the same bytes; return whether it copied.

    Bytes are compared only when *target* is a regular file of the same size.
    The copy keeps the source's modification time (``shutil.copy2``) and is
    published with an atomic ``os.replace`` of a ``.sync-tmp`` sibling, so a reader
    never sees a partial file. No fsync: the file is a test-project copy, not
    durable state. Parent directories are created as needed.
    """
    if _has_same_bytes(source, target):
        return False
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + SYNC_TEMP_SUFFIX)
    shutil.copy2(source, temporary)
    os.replace(temporary, target)
    return True


# --- selection --------------------------------------------------------------

def _labels(manual: Path) -> dict[str, str]:
    """Map every explicit RST label (``.. _name:``) of the Manual, lower-cased, to its document name."""
    labels = {}
    for path in manual.rglob("*" + RST_SUFFIX):
        for match in re.finditer(r"^\.\. _([^:]+):\s*$", path.read_text(encoding=ENCODING, errors="replace"), re.M):
            labels[match.group(1).strip().lower()] = path.relative_to(manual).with_suffix("").as_posix()
    return labels


def _target(text: str) -> str:
    match = re.search(r"<([^>]+)>\s*$", text)
    return (match.group(1) if match else text).strip()


def _references(manual: Path, doc: str, labels: dict[str, str]):
    """Return the direct references of one Manual document.

    Scans the document's RST text with regular expressions (no Sphinx parse) for
    ``:doc:`` and ``:ref:`` targets, ``include``/``literalinclude`` paths and
    ``figure``/``image`` paths (including substitution images). Relative names are
    resolved against the document's folder; a leading ``/`` makes them
    Manual-absolute. ``:ref:`` labels are mapped to documents through *labels*.

    Returns a tuple ``(documents, missing_labels, images, includes)`` of sets.
    """
    text = (manual / _rst(doc)).read_text(encoding=ENCODING, errors="replace")
    base = Path(doc).parent
    documents, missing, images, includes = set(), set(), set(), set()

    def resolve(name: str, relative_to: Path) -> str:
        """Resolve an RST path argument against *relative_to*, or the Manual root for a leading ``/``."""
        return name[1:] if name.startswith(DOC_SEPARATOR) else os.path.normpath((relative_to / name).as_posix())

    for match in re.finditer(r":doc:`([^`]+)`", text):
        documents.add(resolve(_target(match.group(1)), base))
    for match in re.finditer(r":ref:`([^`]+)`", text):
        label = _target(match.group(1)).lower()
        (documents.add(labels[label]) if label in labels else missing.add(label))
    for match in re.finditer(r"^\s*\.\. (?:include|literalinclude)::\s*(\S+)", text, re.M):
        includes.add(resolve(match.group(1), base))
    for match in re.finditer(r"\.\. (?:figure|image)::\s*(\S+)|\|[^|]+\| image::\s*(\S+)", text):
        images.add(resolve(match.group(1) or match.group(2), base))
    return documents, missing, images, includes


def select(manual: Path, source_dirs=SOURCE_DIRS, documents=()) -> dict:
    """The selected subtrees plus their direct semantic dependencies.

    *documents* adds individual Manual documents to the selection (with the
    same dependency closure), e.g. the smallest set of real pages that share
    a message, for cases the selected subtrees do not contain.
    Direct ``:doc:`` and ``:ref:`` targets of the selected documents are kept
    as supporting documents; their own references are deliberately out of
    scope (Sphinx reports them as unresolved in those supporting pages only).
    The returned ``documents`` entry is the sorted *documents* argument.
    """
    labels = _labels(manual)
    missing_documents = [doc for doc in documents if not (manual / _rst(doc)).is_file()]
    if missing_documents:
        raise SystemExit(f"documents not in the Manual: {missing_documents}")
    selected = sorted({p.relative_to(manual).with_suffix("").as_posix()
                       for d in source_dirs for p in (manual / d).rglob("*" + RST_SUFFIX)} | set(documents))
    supporting, missing, images, includes = set(), set(), set(), set()
    for doc in selected:
        referenced, unresolved, pictures, included = _references(manual, doc, labels)
        supporting |= {d for d in referenced if d not in selected}
        missing |= unresolved
        images |= pictures
        includes |= included
    supporting |= set(ROOT_DOCUMENTS)
    out_of_scope = set()
    for doc in sorted(supporting):
        if not (manual / _rst(doc)).is_file():
            missing.add(f"doc:{doc}")
            continue
        referenced, _, pictures, included = _references(manual, doc, labels)
        images |= pictures
        includes |= included
        out_of_scope |= {d for d in referenced if d not in selected and d not in supporting}
    supporting = {d for d in supporting if (manual / _rst(d)).is_file()}
    return dict(selected=selected, documents=sorted(documents), supporting=sorted(supporting),
                includes=sorted(includes),
                images=sorted(i for i in images if (manual / i).is_file()),
                missing_images=sorted(i for i in images if not (manual / i).is_file()),
                unresolved_in_selection=sorted(missing), out_of_scope_references=sorted(out_of_scope))


TOCTREE = re.compile(r"^(?P<indent>[ \t]*)\.\. toctree::.*$")


def prune_toctrees(text: str, doc: str, scope: set[str]) -> tuple[str, list[str]]:
    """Drop toctree entries of a *supporting* document that name documents
    outside the Reduced Manual.

    Sphinx marks a document whose toctree names a missing document as
    "reread always" (``env.note_reread()``), which makes every later build
    re-read it and disables LiveHTML's tracked-document path for the whole
    project. Selected documents are never changed; the removed entries are
    recorded in the manifest.
    """
    lines, out, removed = text.split("\n"), [], []
    base = Path(doc).parent
    index = 0
    while index < len(lines):
        line = lines[index]
        out.append(line)
        match = TOCTREE.match(line)
        index += 1
        if not match:
            continue
        indent = len(match["indent"].expandtabs())
        glob = False
        while index < len(lines):
            entry = lines[index]
            stripped = entry.strip()
            if stripped and len(entry) - len(entry.lstrip()) <= indent:
                break
            index += 1
            if stripped.startswith(":"):
                glob = glob or stripped.startswith(":glob:")
                out.append(entry)
                continue
            if not stripped:
                out.append(entry)
                continue
            target = re.sub(r".*<([^>]+)>\s*$", r"\1", stripped).removesuffix(RST_SUFFIX)
            name = target[1:] if target.startswith(DOC_SEPARATOR) else os.path.normpath((base / target).as_posix())
            if target.startswith(URL_PREFIXES) or name == SELF_TOCTREE_ENTRY:
                out.append(entry)
            elif glob and any(ch in name for ch in GLOB_CHARACTERS):
                out.append(entry)
            elif name in scope:
                out.append(entry)
            else:
                removed.append(name)
    return "\n".join(out), removed


def root_index(selection: dict) -> str:
    """Return the text of the generated root ``index.rst``.

    The visible toctree lists the top-level ``<folder>/index`` documents of the
    selection; a hidden toctree lists the supporting documents and the
    selection's ``documents`` entry, so Sphinx does not report them as
    unreferenced.
    """
    title = "Blender |BLENDER_VERSION_LABEL| Reference Manual"
    bar = "%" * (len(title) + 4)
    roots = sorted({d for d in selection[Selection.SELECTED] if d.count(DOC_SEPARATOR) == 1 and d.endswith("/index")})
    lines = [bar, f"  {title}", bar, "",
             "Reduced Manual for development testing (generated by tools/reduced_manual/fixture.py).", "",
             ".. toctree::", "   :maxdepth: 1", ""]
    lines += [f"   {_rst(doc)}" for doc in roots]
    lines += ["", ".. toctree::", "   :hidden:", ""]
    hidden = set(selection[Selection.SUPPORTING]) | set(selection.get(Selection.DOCUMENTS, ()))
    lines += [f"   {_rst(doc)}" for doc in sorted(hidden)]
    return "\n".join(lines) + "\n"


# --- catalogues ---------------------------------------------------------------

def catalogue_facts(po: Path) -> dict:
    """Size, checksum and message counts of a catalogue, read with ``sphinx_intl.catalog.load_po``."""
    catalog = load_po(str(po))
    active = [message for message in catalog if message.id]
    return dict(bytes=po.stat().st_size, sha256=sha256(po), entries=len(active),
                fuzzy=sum(message.fuzzy for message in active), obsolete=len(catalog.obsolete),
                plural=sum(message.pluralizable for message in active),
                context=sum(message.context is not None for message in active))


# --- commands -----------------------------------------------------------------

def _commit(production: Path) -> str | None:
    """Return the ``HEAD`` commit of the production checkout, or ``None`` if Git reports none."""
    result = subprocess.run(["git", "-C", str(production), "rev-parse", "HEAD"], capture_output=True, text=True)
    return result.stdout.strip() or None


def _sync_implementation(production: Path, target: Path, dry_run=False) -> dict:
    """Mirror the implementation files and trees from *production* into *target*.

    Copies :data:`IMPLEMENTATION_FILES` and every file of :data:`IMPLEMENTATION_TREES`
    with :func:`copy_if_changed`. Files under those trees in *target* that no
    longer exist in production are moved (never deleted) to
    ``.sync-removed/<time>/``. With *dry_run* nothing is written or moved: the
    same files are compared (:func:`_has_same_bytes`) and the ones a sync would
    copy or move are reported.

    Returns ``{"changed": [...], "moved_aside": [...]}`` with posix relative paths.
    """
    changed, removed = [], []
    expected = set()
    for name in IMPLEMENTATION_FILES:
        if (production / name).is_file():
            expected.add(Path(name))
            source = production / name
            is_changed = (not _has_same_bytes(source, target / name) if dry_run
                          else copy_if_changed(source, target / name))
            if is_changed:
                changed.append(name)
    for tree in IMPLEMENTATION_TREES:
        for source in files_under(production / tree):
            relative = source.relative_to(production)
            expected.add(relative)
            is_changed = (not _has_same_bytes(source, target / relative) if dry_run
                          else copy_if_changed(source, target / relative))
            if is_changed:
                changed.append(relative.as_posix())
        for existing in files_under(target / tree):
            relative = existing.relative_to(target)
            if relative not in expected:
                removed.append(relative.as_posix())
    if removed and not dry_run:
        holding = target / SYNC_REMOVED_DIR / time.strftime(HOLDING_STAMP)
        for relative in removed:
            (holding / relative).parent.mkdir(parents=True, exist_ok=True)
            os.replace(target / relative, holding / relative)
    return dict(changed=changed, moved_aside=removed)


INVENTORY = "tests/full_source_inventory.json"  # TEST_SOURCE_INVENTORY default
INVENTORY_SUFFIXES = (".rst", ".inc", ".txt", ".frag")


def write_source_inventory(manual: Path, path: Path) -> bool:
    """Record every source file of the full Manual (relative to ``manual/``).

    Lets the compiler tell a reference the reduced scope left out from one that
    exists nowhere. Rewritten only when the file list changes.
    """
    files = sorted(source.relative_to(manual).as_posix() for source in manual.rglob("*")
                   if source.suffix in INVENTORY_SUFFIXES and source.is_file())
    text = json.dumps(dict(schema=1, source="manual", files=files), indent=1) + "\n"
    if path.is_file() and path.read_text(encoding=ENCODING) == text:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(text, encoding=ENCODING)
    os.replace(temporary, path)
    return True


def _sync_sources(production: Path, target: Path, selection: dict) -> list[str]:
    """Bring the selected RST, includes, images and ``conf.py`` into ``tests/manual``.

    Supporting documents whose toctrees name documents outside the selection are
    written with those entries removed (:func:`prune_toctrees`), keeping the
    production file's times; the removed entries are stored in
    ``selection["pruned_toctree_entries"]`` (the dict is modified in place).
    Every other file goes through :func:`copy_if_changed`. Also refreshes the
    full-Manual source inventory and the generated root ``index.rst``.

    Returns the names that changed.
    """
    manual, test_manual = production / MANUAL_DIR, target / TEST_MANUAL_DIR
    changed = []
    names = (_selection_files(selection) + selection[Selection.INCLUDES] + selection[Selection.IMAGES] + [CONF_PY])
    scope = set(selection[Selection.SELECTED]) | set(selection[Selection.SUPPORTING])
    pruned = {}
    for name in names:
        doc = name.removesuffix(RST_SUFFIX)
        if doc in selection[Selection.SUPPORTING]:
            text, removed = prune_toctrees((manual / name).read_text(encoding=ENCODING), doc, scope)
            if removed:
                pruned[name] = removed
                target_file = test_manual / name
                if not target_file.is_file() or target_file.read_text(encoding=ENCODING) != text:
                    target_file.parent.mkdir(parents=True, exist_ok=True)
                    temporary = target_file.with_name(target_file.name + SYNC_TEMP_SUFFIX)
                    temporary.write_text(text, encoding=ENCODING)
                    shutil.copystat(manual / name, temporary)
                    os.replace(temporary, target_file)
                    changed.append(name)
                continue
        if copy_if_changed(manual / name, test_manual / name):
            changed.append(name)
    selection[Selection.PRUNED_TOCTREE_ENTRIES.value] = pruned
    if write_source_inventory(manual, target / INVENTORY):
        changed.append(INVENTORY)
    index = test_manual / INDEX_RST
    text = root_index(selection)
    if not index.is_file() or index.read_text(encoding=ENCODING) != text:
        index.write_text(text, encoding=ENCODING)
        changed.append(INDEX_RST)
    return changed


def prepare(args) -> dict:
    """``prepare``: create a Reduced Manual project in ``args.target``.

    Refuses a target that overlaps the production checkout, or a non-empty
    directory without the ownership marker. Writes the marker, copies the
    implementation and selected sources, writes ``config.py`` and the sync
    wrapper, then copies each language's ``locale/<code>`` (or the
    ``--catalogue CODE=DIR`` origin) to ``tests/locale/<code>`` and checks the
    copy against its source with :func:`catalogue_facts`. Finally writes the
    manifest atomically.

    Raises ``SystemExit`` on any refusal, when test catalogues already exist for a
    language, or when a catalogue copy differs from its source. Returns a short
    summary for printing.
    """
    production, target = args.production.resolve(), args.target.resolve()
    if target == production or target.is_relative_to(production) or production.is_relative_to(target):
        raise SystemExit("the Reduced Manual must be physically separate from the production checkout")
    if target.exists() and any(target.iterdir()) and not (target / MARKER).is_file():
        raise SystemExit(f"refusing to write into a non-empty directory not prepared by this tool: {target}")
    target.mkdir(parents=True, exist_ok=True)
    (target / MARKER).write_text("Reduced Manual test project prepared by tools/reduced_manual/fixture.py\n")
    started = time.monotonic()
    implementation = _sync_implementation(production, target)
    selection = select(production / MANUAL_DIR, documents=tuple(args.add_document))
    sources = _sync_sources(production, target, selection)
    (target / CONFIG_FILENAME).write_text(SETTINGS, encoding=ENCODING)
    (target / SYNC_WRAPPER_FILENAME).write_text(SYNC_WRAPPER, encoding=ENCODING)
    catalogues = {}
    origins = dict(item.split("=", 1) for item in args.catalogue)
    for code in args.languages:
        origin = Path(origins.get(code, production / LOCALE_DIR / code)).resolve()
        destination = target / TEST_LOCALE_DIR / code
        if destination.exists():
            raise SystemExit(f"test catalogues already exist for {code}; use restore-catalogues")
        shutil.copytree(origin, destination, copy_function=shutil.copy2,
                        ignore=shutil.ignore_patterns(*SKIP_NAMES))
        po = destination / CATALOGUE
        source_facts = catalogue_facts(origin / CATALOGUE)
        copy_facts = catalogue_facts(po)
        if source_facts != copy_facts:
            raise SystemExit(f"{code}: catalogue copy differs from its source")
        catalogues[code] = dict(origin=str(origin), **copy_facts)
    manifest = dict(
        schema=MANIFEST_SCHEMA, prepared=_utc_now(),
        production=str(production), production_commit=_commit(production), target=str(target),
        settings=SETTINGS, source_dirs=list(SOURCE_DIRS), documents=list(args.add_document), build_root=BUILD_DIR,
        counts=dict(_selection_counts(selection), includes=len(selection[Selection.INCLUDES])),
        selection=selection, catalogues=catalogues,
        generated=[CONFIG_FILENAME, SYNC_WRAPPER_FILENAME, (TEST_MANUAL_DIR / INDEX_RST).as_posix(), INVENTORY,
                   MANIFEST, MARKER],
        implementation_files=len(implementation["changed"]),
        seconds=round(time.monotonic() - started, 2),
    )
    _write_manifest(target, manifest)
    return dict(counts=manifest[Manifest.COUNTS], catalogues=catalogues, seconds=manifest["seconds"],
                source_files=len(sources))


def _write_manifest(target: Path, manifest: dict):
    temporary = target / (MANIFEST + ".tmp")
    temporary.write_text(json.dumps(manifest, indent=JSON_INDENT, sort_keys=True) + "\n", encoding=ENCODING)
    os.replace(temporary, target / MANIFEST)


def _load(target: Path) -> dict:
    if not (target / MARKER).is_file():
        raise SystemExit(f"not a Reduced Manual prepared by this tool: {target}")
    return json.loads((target / MANIFEST).read_text(encoding=ENCODING))


def sync(args) -> dict:
    """``sync``: refresh the implementation and RST sources of an existing Reduced Manual.

    Reads the manifest (the target must carry the ownership marker), mirrors the
    implementation from ``--production`` or the recorded production checkout,
    re-runs the selection with the recorded source folders plus the recorded and
    ``--add-document`` documents, copies the sources and rewrites the manifest.
    The test catalogues are never touched. With ``--dry-run`` only the
    implementation comparison runs and nothing is written.
    """
    target = args.target.resolve()
    manifest = _load(target)
    production = (args.production or Path(manifest[Manifest.PRODUCTION])).resolve()
    implementation = _sync_implementation(production, target, dry_run=args.dry_run)
    if args.dry_run:
        return dict(dry_run=True, **implementation)
    documents = tuple(sorted(set(manifest.get(Manifest.DOCUMENTS, [])) | set(args.add_document)))
    selection = select(production / MANUAL_DIR, tuple(manifest[Manifest.SOURCE_DIRS]), documents)
    sources = _sync_sources(production, target, selection)
    manifest.update(selection=selection, documents=list(documents), production_commit=_commit(production),
                    synced=_utc_now())
    manifest[Manifest.COUNTS].update(_selection_counts(selection))
    _write_manifest(target, manifest)
    return dict(implementation_changed=implementation["changed"], moved_aside=implementation["moved_aside"],
                sources_changed=sources, catalogues="untouched")


def verify(args) -> dict:
    """``verify``: check catalogue completeness and the presence of the project files.

    A catalogue is a problem only when its message count differs from the
    recorded one; a changed checksum is reported as ``identical: false`` but is
    not a problem (translators edit the copies). Missing selected sources, images
    or :data:`VERIFIED_PROJECT_FILES` are problems. Returns a dict whose ``ok``
    decides the exit status of :func:`main`.
    """
    target = args.target.resolve()
    manifest = _load(target)
    problems, catalogues = [], {}
    for code, recorded in manifest[Manifest.CATALOGUES].items():
        po = target / TEST_LOCALE_DIR / code / CATALOGUE
        facts = catalogue_facts(po)
        entries, recorded_entries = facts[CatalogueFact.ENTRIES], recorded[CatalogueFact.ENTRIES]
        is_complete = entries == recorded_entries
        catalogues[code] = dict(complete=is_complete,
                                identical=facts[CatalogueFact.SHA256] == recorded[CatalogueFact.SHA256], **facts)
        if not is_complete:
            problems.append(f"{code}: {entries} messages, expected {recorded_entries}")
    manual = target / TEST_MANUAL_DIR
    selection = manifest[Manifest.SELECTION]
    for name in _selection_files(selection) + selection[Selection.IMAGES]:
        if not (manual / name).is_file():
            problems.append(f"missing {name}")
    for name in VERIFIED_PROJECT_FILES:
        if not (target / name).is_file():
            problems.append(f"missing {name}")
    return dict(ok=not problems, problems=problems, catalogues=catalogues, counts=manifest[Manifest.COUNTS])


def restore_catalogues(args) -> dict:
    """``restore-catalogues``: put each test catalogue back to the bytes recorded at prepare time.

    A catalogue whose checksum still matches is left alone; otherwise it is copied
    from its origin, but only if the origin still has the recorded checksum.

    Raises ``SystemExit`` when the origin changed since prepare (nothing is
    restored for that language or the ones after it). Returns the outcome per
    language.
    """
    target = args.target.resolve()
    manifest = _load(target)
    restored = {}
    for code, recorded in manifest[Manifest.CATALOGUES].items():
        origin = Path(recorded[CatalogueFact.ORIGIN]) / CATALOGUE
        po = target / TEST_LOCALE_DIR / code / CATALOGUE
        expected = recorded[CatalogueFact.SHA256]
        if sha256(po) == expected:
            restored[code] = Restored.UNCHANGED.value
        elif sha256(origin) == expected:
            copy_if_changed(origin, po)
            restored[code] = Restored.FROM_ORIGIN.value
        else:
            raise SystemExit(f"{code}: the origin catalogue changed since prepare; not restoring")
    return restored


def main(argv=None):
    """Command-line entry point: run one sub-command and print its result as JSON.

    Returns 1 when the result is a dict whose ``ok`` is false (``verify`` found
    problems), otherwise 0.
    """
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in Command:
        command = commands.add_parser(name.value)
        command.add_argument("--target", type=Path, required=True)
        is_source_command = name in (Command.PREPARE, Command.SYNC)
        if is_source_command:
            command.add_argument("--production", type=Path, required=name == Command.PREPARE)
        if name == Command.PREPARE:
            command.add_argument("--languages", nargs="+", default=list(DEFAULT_LANGUAGES))
            command.add_argument("--catalogue", action="append", default=[], metavar="CODE=LOCALE_DIR")
        if name == Command.SYNC:
            command.add_argument("--dry-run", action="store_true")
        if is_source_command:
            command.add_argument("--add-document", action="append", default=[], metavar="DOC",
                                 help="add one Manual document (and its direct dependencies) to the selection")
    args = parser.parse_args(argv)
    if args.command == Command.STATUS:
        manifest = _load(args.target.resolve())
        result = {key.value: manifest.get(key) for key in STATUS_KEYS}
    else:
        handlers = {Command.PREPARE: prepare, Command.SYNC: sync, Command.VERIFY: verify,
                    Command.RESTORE_CATALOGUES: restore_catalogues}
        result = handlers[args.command](args)
    print(json.dumps(result, indent=JSON_INDENT, sort_keys=True))
    return 0 if not isinstance(result, dict) or result.get("ok", True) else 1


if __name__ == "__main__":
    sys.exit(main())
