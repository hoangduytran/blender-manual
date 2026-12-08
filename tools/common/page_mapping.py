"""Which PO entries changed, and which Manual pages they appear on.

Feature-neutral and shared: the server's PO watcher (common.po_changes) and
Incremental LiveHTML's shard compiler (tools/incremental) both read PO entries
through this module, so there is one definition of an entry's identity, of an
effective translation, and of the page a ``#:`` source reference names.

Entry identity
    ``entry_key(message)``: the msgid, plural forms joined with ``\\x01``,
    prefixed by ``msgctxt\\x04`` when the entry has a context (the MO key
    convention). An entry without context keys as its bare msgid, so caches
    written before contexts were distinguished stay valid.

Change
    :func:`changed_entries`: the effective translation was added, changed or
    removed (removing ``fuzzy`` adds it; clearing it or adding ``fuzzy``
    removes it), or an effective translation moved to other pages. Editing a
    fuzzy or empty entry, or adding an untranslated one, is no change: the
    rendered pages are the same.

Affected pages
    :func:`affected_documents`: every page a changed entry appears on, before
    or after the change (a moved translation leaves one page and reaches
    another).

Effective translation
    What a compiled MO installs, matching Babel ``write_mo(use_fuzzy=False)``
    and ``gettext_allow_fuzzy_translations = False`` in manual/conf.py: not the
    header, not fuzzy, non-empty ``msgstr``. Obsolete (``#~``) entries never
    appear, because Babel keeps them out of catalogue iteration.

Pages
    A ``#:`` location is resolved to an existing ``.rst`` under the source
    directory (:func:`resolve_location`) and named by its Sphinx docname
    (:func:`doc_slug`): ``modeling/meshes/intro`` for
    ``manual/modeling/meshes/intro.rst``.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass, field
import hashlib
import re
import stat
from pathlib import Path, PurePosixPath

RST_SUFFIX = ".rst"
FRAGMENT_SUFFIX = ".rst.frag"
INCLUDE_PATTERN = re.compile(r"\.\. +include::[ \t]+(?P<target>.+)")
LITERAL_DIRECTIVE_PATTERN = re.compile(
    r"\.\. +(?P<directive>code|code-block|sourcecode|parsed-literal|literalinclude|raw)::"
)
INCLUDE_OPTION_PATTERN = re.compile(r":(?P<option>[\w-]+):")
NON_TRANSLATABLE_INCLUDE_OPTIONS = frozenset({"literal", "code"})


def include_source_stamp(srcdir: Path) -> str:
    """Invalidate cached routing when a possible include source changes."""
    paths = [path for path in srcdir.rglob("*.rst*")
             if path.name.endswith((RST_SUFFIX, FRAGMENT_SUFFIX))]
    digest = hashlib.sha256(b"rst-includes-v2\0")
    for path in sorted(paths):
        try:
            info = path.stat()
        except FileNotFoundError:
            continue
        if stat.S_ISREG(info.st_mode):
            digest.update(f"{path.relative_to(srcdir)}\0{info.st_size}\0{info.st_mtime_ns}\0"
                          f"{info.st_ctime_ns}\0".encode("utf-8"))
    return digest.hexdigest()


def _include_targets(text: str) -> Iterable[str]:
    """Find text includes, ignoring indented literal bodies and code includes."""
    lines = text.expandtabs().splitlines()
    literal_indent = None
    for index, line in enumerate(lines):
        content = line.lstrip()
        if not content:
            continue
        indent = len(line) - len(content)
        if literal_indent is not None:
            if indent > literal_indent:
                continue
            literal_indent = None
        match = INCLUDE_PATTERN.fullmatch(content)
        if match:
            rendered = True
            for option_index in range(index + 1, len(lines)):
                option_line = lines[option_index]
                stripped = option_line.lstrip()
                if not stripped or len(option_line) - len(stripped) <= indent:
                    break
                option = INCLUDE_OPTION_PATTERN.match(stripped)
                if option and option.group("option") in NON_TRANSLATABLE_INCLUDE_OPTIONS:
                    rendered = False
                    break
            if rendered:
                yield match.group("target").strip()
        elif (LITERAL_DIRECTIVE_PATTERN.match(content)
              or (content.rstrip().endswith("::") and not content.startswith(".. "))):
            literal_indent = indent


def _include_parents(srcdir: Path) -> dict[Path, set[Path]]:
    parents: dict[Path, set[Path]] = {}
    for path in (*srcdir.rglob("*.rst"), *srcdir.rglob(f"*{FRAGMENT_SUFFIX}")):
        if not path.is_file():
            continue
        for name in _include_targets(path.read_text(encoding="utf-8")):
            if not name.endswith((RST_SUFFIX, FRAGMENT_SUFFIX)):
                continue
            target = (srcdir / name.lstrip("/") if name.startswith("/") else path.parent / name).resolve()
            if target.is_relative_to(srcdir):
                parents.setdefault(target, set()).add(path.resolve())
    return parents


def _including_documents(source: Path, parents: Mapping[Path, set[Path]]) -> set[Path]:
    pending = [source]
    seen: set[Path] = set()
    documents: set[Path] = set()
    while pending:
        path = pending.pop()
        if path in seen:
            continue
        seen.add(path)
        if path.name.endswith(RST_SUFFIX):
            documents.add(path)
        pending.extend(parents.get(path, ()))
    return documents


def msgstr_text(message) -> str:
    """``message.string`` as one string: plural forms joined with ``\\x01``, None as ``""``."""
    s = message.string
    if s is None:
        return ""
    return s if isinstance(s, str) else "\x01".join(s)


def entry_key(message) -> str:
    """The identity of *message*: ``[msgctxt\\x04]msgid``, plural forms joined with ``\\x01``."""
    i = message.id
    msgid = i if isinstance(i, str) else "\x01".join(i)
    return msgid if message.context is None else f"{message.context}\x04{msgid}"


def is_effective_translation(message) -> bool:
    """True iff *message* contributes a translation to a compiled MO.

    The header, fuzzy entries and empty translations are left out by Babel's
    ``write_mo(use_fuzzy=False)`` and by Sphinx (``gettext_allow_fuzzy_translations
    = False``); filtering identically is what makes a PO/MO comparison converge.
    """
    if not message.id:
        return False
    if "fuzzy" in (message.flags or set()):
        return False
    s = message.string
    if isinstance(s, (tuple, list)):
        return any(s)          # a plural entry with every form empty is untranslated
    return bool(s)


def effective_translations(catalog) -> dict[str, str]:
    """``{entry key: msgstr}`` for the effective translations of *catalog*."""
    return {entry_key(m): msgstr_text(m) for m in catalog if is_effective_translation(m)}


def translation_changes(current: dict[str, str], old: dict[str, str]) -> set[str]:
    """Entries whose effective translation was added, changed or removed.

    Clearing a msgstr or marking it fuzzy removes it from the effective map, so
    it appears here as a removal; removing fuzzy from a translation adds it.
    """
    changed = {key for key, msgstr in current.items() if old.get(key) != msgstr}
    changed.update(key for key in old if key not in current)
    return changed


def resolve_location(filename: str, srcdir: Path, po_dir: Path) -> Path | None:
    """Resolve a ``#:`` location to an existing file under *srcdir*, or None.

    sphinx-build's gettext builder writes ``#:`` paths relative to
    ``build/gettext/`` (``../../manual/foo.rst``) and sphinx-intl copies them
    verbatim into ``locale/<lang>/LC_MESSAGES/blender_manual.po``, where they
    no longer resolve relative to the PO. So the leading ``..`` segments are
    ignored and ``srcdir.name`` (``manual``) is looked for among the path
    components; what follows it is the path from *srcdir*. A document path may
    repeat that name (``manual/contribute/manual/...``), so a candidate is made
    for every occurrence, left to right, and the first existing file wins.
    Candidates outside *srcdir* are rejected.
    """
    p = Path(filename)
    parts = p.parts

    if p.is_absolute():
        try:
            r = p.resolve(strict=True)
        except (OSError, FileNotFoundError):
            return None
        try:
            r.relative_to(srcdir)
        except ValueError:
            return None
        return r if r.is_file() else None

    candidates: list[Path] = []
    for i, part in enumerate(parts):
        if part == srcdir.name:
            tail = parts[i + 1:]
            if tail:
                candidates.append(srcdir.joinpath(*tail))
    # Fallbacks for unusual layouts (a hand-edited PO, etc.).
    candidates.append(po_dir / p)
    candidates.append(srcdir / p)
    candidates.append(srcdir.parent / p)

    for cand in candidates:
        try:
            cand_r = cand.resolve()
        except OSError:
            continue
        if not cand_r.is_file():
            continue
        try:
            cand_r.relative_to(srcdir)
        except ValueError:
            continue
        return cand_r
    return None


def doc_source(srcdir: Path, slug: str) -> Path:
    """The RST of docname *slug* (inverse of :func:`doc_slug`; dots in the name are kept)."""
    return srcdir.joinpath(*f"{slug}{RST_SUFFIX}".split("/"))


def doc_slug(resolved_rst: Path, srcdir: Path) -> str | None:
    """The Sphinx docname of a resolved RST under a resolved *srcdir*, or None outside it.

    Mirrors ``sphinx.util.i18n.docname_to_domain`` with ``gettext_compact =
    False``: POSIX separators, suffix stripped.
    """
    try:
        rel = resolved_rst.relative_to(srcdir)
    except ValueError:
        return None
    return PurePosixPath(rel.with_suffix("").as_posix()).as_posix()


def entry_sources(catalog, srcdir: Path, po_dir: Path,
                  only: Collection[str] | None = None) -> dict[str, set[Path]]:
    """``{entry key: {rst path, ...}}`` for entries with at least one resolvable location.

    Every entry is considered, effective or not: an emptied or fuzzy entry still
    names the page that must lose its translation. *only* restricts the result
    to those keys.
    """
    out: dict[str, set[Path]] = {}
    resolved_by_filename: dict[str, Path | None] = {}
    for message in catalog:
        if not message.id:
            continue
        key = entry_key(message)
        if only is not None and key not in only:
            continue
        paths: set[Path] = set()
        for filename, _lineno in message.locations or ():
            if filename not in resolved_by_filename:
                resolved_by_filename[filename] = resolve_location(filename, srcdir, po_dir)
            resolved = resolved_by_filename[filename]
            if resolved is not None:
                paths.add(resolved)
        if paths:
            out[key] = paths
    return out


def entry_documents(catalog, srcdir: Path, po_dir: Path,
                    only: Collection[str] | None = None) -> dict[str, set[str]]:
    """``{entry key: {docname, ...}}``: :func:`entry_sources` named by docname."""
    out: dict[str, set[str]] = {}
    parents = _include_parents(srcdir)
    slugs_by_path: dict[Path, set[str]] = {}
    for key, paths in entry_sources(catalog, srcdir, po_dir, only).items():
        slugs: set[str] = set()
        for path in paths:
            if path not in slugs_by_path:
                slugs_by_path[path] = {
                    slug for doc in _including_documents(path, parents)
                    if (slug := doc_slug(doc, srcdir)) is not None
                }
            slugs.update(slugs_by_path[path])
        if slugs:
            out[key] = slugs
    return out


def documents_to_entries(entry_docs: Mapping[str, Iterable[str]]) -> dict[str, set[str]]:
    """Invert ``{entry key: docnames}`` into ``{docname: entry keys}``."""
    out: dict[str, set[str]] = {}
    for key, slugs in entry_docs.items():
        for slug in slugs:
            out.setdefault(slug, set()).add(key)
    return out


@dataclass(frozen=True)
class CatalogEntries:
    """What a PO says about its pages: effective translations and where every entry appears."""

    translations: Mapping[str, str] = field(default_factory=dict)        # effective entries only
    documents: Mapping[str, frozenset[str]] = field(default_factory=dict)  # every located entry


def catalog_entries(catalog, srcdir: Path, po_dir: Path) -> CatalogEntries:
    """Read *catalog* into :class:`CatalogEntries`."""
    return CatalogEntries(
        translations=effective_translations(catalog),
        documents={key: frozenset(slugs) for key, slugs in entry_documents(catalog, srcdir, po_dir).items()},
    )


def changed_entries(old: CatalogEntries, new: CatalogEntries) -> frozenset[str]:
    """Entries whose rendered effect changed: translation added/changed/removed, or moved."""
    changed = translation_changes(dict(new.translations), dict(old.translations))
    changed.update(key for key in new.translations.keys() & old.translations.keys()
                   if new.documents.get(key, frozenset()) != old.documents.get(key, frozenset()))
    return frozenset(changed)


def affected_documents(keys: Iterable[str], old: CatalogEntries, new: CatalogEntries) -> frozenset[str]:
    """Every docname the entries *keys* appear on, before or after the change."""
    docs: set[str] = set()
    for key in keys:
        docs.update(old.documents.get(key, ()))
        docs.update(new.documents.get(key, ()))
    return frozenset(docs)
