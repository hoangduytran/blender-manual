"""Publish an English paragraph-text edit from a warm Sphinx application (owner 16:33 UTC).

The RST adapter (``mihr_rst_edit``) turns a writer's save into paragraph
patches. This module applies them to the page's cached doctree and
publishes the result the way the translated MIHR publication does, with
one difference that follows from English having no compile receipt: the
durable record is Sphinx's own rule that a source modified after the
environment's read time is read again.

Order (``ENGLISH-RST.md`` §6):

1. stage the doctree, the page (written by Sphinx's own HTML writer from
   the patched doctree), the native search index and the English Find
   index;
2. replace the doctree, then the page, then the two indexes, and fsync
   their directories;
3. replace the environment last, with the page's read time set to the new
   source capture's modification time (never a later clock).

A failure or crash before step 3 leaves the environment's read time older
than the source's modification time, so the next native build reads the
page again.

Under authoritative environment Git (a translation, ENGLISH-RST §6h-4, T2)
step 3 is a commit instead: the environment's new read time is committed
to Git before any file is replaced, the native pickle is dropped, the files
are replaced, and the receipt records the commit as an edit pin last
(:class:`EnvironmentEdit`). Until then the receipt names the parent
environment, whose read time is older than the source. Every destination is checked against the revision it had when
staging began; a change meanwhile raises and nothing later is replaced.

Anything the adapter refuses raises :class:`~translations.mihr_rst_edit.Refused`
before a file is written.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import pickle
import time

from docutils import nodes

from common.constants import DEFAULT_LANGUAGE, DOCTREE_SUFFIX, MO_SUFFIX, SEARCH_INDEX_FILENAME, ManualExtension
from common.durability import sync_directory, sync_fd
from translations import catalogue_capture
from translations.mihr_authoritative import pickle_doctree, repeat_unchanged, verified_repeat
from common.constants import MS_PER_SECOND
from translations.mihr_keys import NATIVE_INDEX, NS_PER_US, PERMISSION_BITS, TRANSLATED_ATTRIBUTE, EnglishStage
from translations.mihr_multi_render import NativeIndexUpdate
from translations.mihr_rst_edit import Refused, paragraph_patches
from translations.mihr_rst_index import resolve
from translations.private_git import fsync_path

S = EnglishStage


# Sphinx's default page template (``StandaloneHTMLBuilder.handle_page``).
_PAGE_TEMPLATE = 'page.html'
_MESSAGES_FOLDER = 'LC_MESSAGES'
# A translation carrying this marker keeps the English text on purpose.
_NOQA_MARKER = '#noqa'


def _read_time_us(identity) -> int:
    """A file identity's modification time in Sphinx's read-time unit: microseconds rounded up.

    As ``sphinx.util.osutil._last_modified_time``.
    """
    return -(identity[catalogue_capture.IdentityField.MODIFIED_NS] // -NS_PER_US)


def _has_find_index(app) -> bool:
    """Whether the build writes the English Find index (``search_index_builder``)."""
    return ManualExtension.SEARCH_INDEX_BUILDER in app.extensions


class EnvironmentEdit:
    """An English edit's environment under authoritative environment Git (T2).

    *parent* is the receipt pin the warm application's environment was
    recovered from (``None``: the native pickle it loaded). The caller holds
    the language's render lock from :meth:`check` to :meth:`acknowledge`.
    """

    def __init__(self, cfg, parent, token):
        self.cfg, self.parent, self.token = cfg, parent, token

    def check(self) -> None:
        """Refuse before anything is committed when the edit pin could not be recorded (render lock held)."""
        from translations.environment_authority import edit_pin_base_locked

        try:
            edit_pin_base_locked(self.cfg, self.token, self.parent)
        except (RuntimeError, ValueError) as exc:
            raise Refused(f'No edit pin can be recorded: {exc}') from exc

    def sources(self, source: Path) -> dict:
        """The version of *source* (``environment_authority.source_versions``), keyed by its relative name.

        Raises:
            Refused: *source* is outside the managed sources.
            RuntimeError: its relative name is not an owned source path (``source_versions``).
        """
        from translations.environment_authority import source_versions

        try:
            name = source.relative_to(self.cfg.srcdir).as_posix()
        except ValueError as exc:
            raise Refused(f'{source} is outside the managed sources') from exc
        return source_versions(self.cfg.srcdir, [name])

    def commit(self, app, doc: str, environment: Path) -> dict:
        from translations import environment_authority as authority
        from translations.environment_git import for_language, native_signature

        if self.parent is not None:
            store, signature = authority.store_for_pin(self.cfg, self.parent), None
        else:
            store, signature = for_language(self.cfg.build, self.cfg.language), native_signature(environment)
        authority.mark(environment.parent)
        revision, _ = store.commit_authoritative(self.parent, signature, {doc: app.env.all_docs[doc]},
                                                 compiler=authority.compiler_identity(self.token), serving=None,
                                                 repeat=verified_repeat(app, (doc,)))
        return authority.make_pin(store, revision, self.token)

    def acknowledge(self, pin: dict, sources: dict) -> dict:
        """Record *pin* as the receipt's edit pin with the edited page's *sources* (render lock held).

        ``environment_authority.record_edit_pin_locked`` checks the receipt
        again under the same lock as :meth:`check`, then writes it durably.
        """
        from translations.environment_authority import record_edit_pin_locked

        return record_edit_pin_locked(self.cfg, self.token, self.parent, pin, sources)


@dataclass(frozen=True)
class Published:
    """What one English edit published."""

    doc: str
    paragraphs: int
    page_bytes: int
    index_changed: bool
    milliseconds: float


def _stat(path: Path):
    try:
        return catalogue_capture.signature(path)
    except FileNotFoundError:
        return None


def _stage(path: Path, destination: Path, write) -> None:
    with path.open('xb') as stream:
        if destination.exists():
            os.fchmod(stream.fileno(), destination.stat().st_mode & PERMISSION_BITS)
        write(stream)
        stream.flush()
        sync_fd(stream.fileno())


def _replace(staged: Path, target: Path, before) -> None:
    if _stat(target) != before:
        raise RuntimeError(f'{target} changed while the English edit was staged')
    os.replace(staged, target)


def _shift_following_lines(tree, patches) -> None:
    """Move the source line of every node after a patched paragraph, as native Sphinx numbers it.

    A paragraph edit may add or remove source lines. Native Sphinx then
    numbers every later node of the same file by the shift, so the
    published doctree (and the REPEAT records extracted from it, checked
    next) must too.
    """
    moves = []
    for patch in patches:
        shift = (patch.new_lines[1] - patch.new_lines[0]) - (patch.old_lines[1] - patch.old_lines[0])
        if shift:
            # Lines are 1-based; ``old_lines`` are the paragraph's 0-based first and last.
            moves.append((patch.old_lines[1] + 1, shift, patch.node.source))
    if not moves:
        return
    patched = {id(patch.node) for patch in patches}
    for node in tree.findall(nodes.Element):
        if node.line is None or id(node) in patched:
            continue
        node.line += sum(shift for last, shift, source in moves if node.source == source and node.line > last)


def _check_repeat(app, doc: str, tree) -> None:
    if not repeat_unchanged(app, doc, tree):
        raise Refused(f'Native REPEAT output would change for {doc}')


def _included_by_others(env, doc: str, source: Path) -> bool:
    """Another page includes *doc* (``.. include::`` of a document, or a recorded dependency)."""
    if any(doc in included for other, included in env.included.items() if other != doc):
        return True
    source = source.resolve()
    return any(Path(env.srcdir, dependency).resolve() == source
               for other, dependencies in env.dependencies.items() if other != doc
               for dependency in dependencies)


def _stage_find(app, doc: str, tree, target: Path) -> bool:
    """Stage the English Find index (``search_index_builder``) with *doc*'s new records.

    Returns False when the build writes no such index.
    """
    if not _has_find_index(app):
        return False
    from search_index_builder import document_records

    records = document_records(app, doc, tree)
    if records is None:
        return False
    from search.index_builder import write_index

    write_index(records, target)
    return True


def record_publication(app, doc: str, new: catalogue_capture.Capture, tree=None) -> None:
    """Record in *app*'s environment that *doc* now holds *new*'s text.

    ``publish_edit`` runs this before it pickles the environment. A warm
    process that published through a fork (``prewarmed_sphinx``) runs it
    after the fork succeeded, so that its next publication, of any page,
    starts from what is on disk: the read time, the published doctree (read
    from its pickle) and the page's English Find records. *tree* is the
    published doctree when it is not yet on disk (inside ``publish_edit``).
    """
    env = app.env
    env.all_docs[doc] = _read_time_us(new.signature)
    env._pickled_doctree_cache.pop(doc, None)
    env._write_doc_doctree_cache.pop(doc, None)
    if _has_find_index(app):
        from search_index_builder import document_records

        document_records(app, doc, env.get_doctree(doc) if tree is None else tree)


def _write_page(app, doc: str, tree, target: Path) -> None:
    """Sphinx's own writer, from *tree*, into *target* instead of the page."""
    from sphinx.util.docutils import LoggingReporter

    builder, env = app.builder, app.env
    # A doctree loaded from its pickle, as Sphinx's own get_doctree prepares it.
    tree.settings.env = env
    tree.reporter = LoggingReporter(str(env.doc2path(doc)))
    resolved = env.get_and_resolve_doctree(doc, builder, tags=builder.tags, doctree=tree)
    handle_page = builder.handle_page

    def staged(pagename, addctx, templatename=_PAGE_TEMPLATE, *, outfilename=None, event_arg=None):  # noqa: ARG001
        if pagename != doc:
            raise RuntimeError(f'Unexpected page {pagename} written for {doc}')
        return handle_page(pagename, addctx, templatename, outfilename=str(target), event_arg=event_arg)

    builder.handle_page = staged
    try:
        builder.prepare_writing({doc})
        builder.write_doc_serialized(doc, resolved)
        builder.write_doc(doc, resolved)
    finally:
        builder.handle_page = handle_page
    if not target.is_file():
        raise RuntimeError(f'Sphinx did not write the page of {doc}')


def _own_messages(node) -> list[str]:
    """The messages Sphinx extracts from *node* itself (not from its descendants)."""
    from sphinx.util.nodes import extract_messages

    return [message for owner, message in extract_messages(node) if owner is node]


def page_catalogue(app, doc: str) -> tuple[dict[str, str], tuple[Path, ...]]:
    """The messages Sphinx's Locale transform looks up for *doc*, and the files they come from.

    The same domain and the same precedence as ``sphinx.transforms.i18n.Locale``
    (the first locale directory wins), read from the files as they are now:
    no gettext cache of this process is consulted.
    """
    import gettext
    from sphinx.util.i18n import docname_to_domain

    domain = docname_to_domain(doc, app.config.gettext_compact)
    merged, files = {}, []
    for directory in app.config.locale_dirs:
        for found in gettext.find(domain, str(Path(app.srcdir) / directory), [app.config.language], all=True):
            with open(found, 'rb') as stream:
                files.append(Path(found))
                merged = gettext.GNUTranslations(stream)._catalog | merged
    return merged, tuple(files)


def catalogue_candidates(app, doc: str) -> tuple[Path, ...]:
    """Every file *doc*'s catalogue is or could be read from: the existing ones and each directory's own.

    A catalogue that appears while an edit is published changes the page's
    translation as surely as one that is replaced.
    """
    from sphinx.util.i18n import docname_to_domain

    domain = docname_to_domain(doc, app.config.gettext_compact)
    own = [Path(app.srcdir) / directory / app.config.language / _MESSAGES_FOLDER / f'{domain}{MO_SUFFIX}'
           for directory in app.config.locale_dirs]
    return tuple(dict.fromkeys([*page_catalogue(app, doc)[1], *own]))


def catalogue_versions(paths) -> tuple:
    """The identity of each file, or None for one that does not exist."""
    versions = []
    for path in paths:
        try:
            versions.append(catalogue_capture.signature(path))
        except FileNotFoundError:
            versions.append(None)
    return tuple(versions)


def translate_patches(app, doc: str, tree, patches: list) -> list:
    """What a translated build's Locale transform makes of each English patch (ENGLISH-RST.md §6g).

    - The message is unchanged (a re-wrap): native Sphinx keeps the cached
      translated paragraph; only its raw source and line move.
    - The new message has no translation in this page's catalogue: the
      English paragraph, marked ``translated=False``; identical to its
      message: marked ``translated=True``.
    - Otherwise (a translation to apply) the edit is refused: native Sphinx
      renders it.

    Returns the patches to apply.
    """
    from dataclasses import replace

    catalogue, _ = page_catalogue(app, doc)
    translated = []
    for patch in patches:
        node = patch.node
        messages = _own_messages(node)
        has_one_message = len(messages) == 1 and all(owner is node for owner, _ in _extracted(node))
        if not has_one_message:
            raise Refused(f'A changed paragraph of {doc} has more than one message')
        cached = resolve(tree, patch.path)
        translation = catalogue.get(messages[0], '')
        if _NOQA_MARKER in translation:
            raise Refused(f'A changed paragraph of {doc} has a translation marked noqa')
        if not translation.strip():
            node[TRANSLATED_ATTRIBUTE] = False
        elif translation == messages[0]:
            node[TRANSLATED_ATTRIBUTE] = True
        elif _keeps_cached_translation(cached, messages):
            kept = cached.deepcopy()
            kept.rawsource, kept.source, kept.line = node.rawsource, node.source, node.line
            patch = replace(patch, node=kept)
        else:
            raise Refused(f'A changed paragraph of {doc} has a translation')
        translated.append(patch)
    return translated


def _keeps_cached_translation(cached, messages) -> bool:
    """Whether the cached paragraph is the translated form of the same message (a re-wrap)."""
    return _own_messages(cached) == messages and bool(cached.get(TRANSLATED_ATTRIBUTE))


def _extracted(node):
    from sphinx.util.nodes import extract_messages

    return list(extract_messages(node))


def _cached_doctree_is_capture(old: catalogue_capture.Capture, read_us, *, clock_floor: bool) -> bool:
    """Whether Sphinx read the page no earlier than *old*'s modification (checked in turn).

    Sphinx's own rule (``_last_modified_time``: microseconds rounded up):
    the cached doctree is current only if the old source is not newer than
    the read time *read_us*. The last test: on a whole-second volume a save
    in the same tick as Sphinx's read is not later than the read time.

    *clock_floor* is True for an *observed* capture: one the watcher read
    while native Sphinx, in another process, read the page at its own
    clock. A save within one clock tick of that read could keep a time that
    is not later, so such a capture must not be racy and its modification
    time must be older than the read by more than the tick, with the clock
    floor (``catalogue_capture.CLOCK_TICK_FLOOR_NS``; review of 2b59f799b).
    A capture this language *published* (False) set the read time itself
    to its own modification time, so the comparison has no floor, as
    Sphinx's own outdated check has none.
    """
    if read_us is None or _read_time_us(old.signature) > read_us:
        return False
    if clock_floor and old.racy():
        return False
    return not old.ambiguous_at(read_us * NS_PER_US, change_time=False, clock_floor=clock_floor)


def publish_edit(app, doc: str, old: catalogue_capture.Capture, new: catalogue_capture.Capture,
                 stage: Path, environment: Path, edit: EnvironmentEdit | None = None, *,
                 old_published: bool) -> Published:
    """Publish *doc*'s change from *old* to *new* through the warm *app*.

    *old* is the capture of the source the cached doctree was read from: the
    environment's read time of *doc* must not be older than its modification
    time. *old_published* says where *old* comes from: True when this
    language published it through MIHR (the read time is its modification
    time), False when it was observed (native Sphinx read it; the clock
    floor applies, :func:`_cached_doctree_is_capture`). *new* is the current
    source. *stage* is an empty directory on the output's device;
    *environment* is the pickled environment to replace, or, with *edit*,
    the native pickle to drop once the environment is committed to Git.
    """
    started = time.perf_counter()
    env = app.env
    source = Path(env.doc2path(doc))
    read_us = env.all_docs.get(doc)
    if not _cached_doctree_is_capture(old, read_us, clock_floor=not old_published):
        raise Refused(f'The cached doctree of {doc} may not be the captured source')
    if _included_by_others(env, doc, source):
        # Pages that include this one would keep the old paragraph.
        raise Refused(f'{doc} is included by other pages')
    if catalogue_capture.signature(source) != new.signature:
        raise Refused(f'{doc} changed again')
    # Moving the read time forward would also hide a dependency (an include,
    # an image) changed after the last read: Sphinx compares dependencies
    # with the same read time. Such a page renders natively.
    from sphinx.util.osutil import _last_modified_time

    for dependency in env.dependencies.get(doc, ()):
        try:
            if _last_modified_time(Path(env.srcdir) / dependency) > read_us:
                raise Refused(f'A dependency of {doc} changed since it was read: {dependency}')
        except OSError as exc:
            raise Refused(f'A dependency of {doc} cannot be checked: {dependency}') from exc
    if new.racy():
        # A later save in the same timestamp tick would keep this
        # modification time, and the read time below would hide it.
        raise Refused(f'The modification time of {doc} is too recent to tell saves apart')
    tree = env.get_doctree(doc)
    patches = paragraph_patches(app, doc, tree, old.data, new.data)
    catalogues = ()
    if app.config.language != DEFAULT_LANGUAGE:
        catalogues = catalogue_candidates(app, doc)
        versions = catalogue_versions(catalogues)
        patches = translate_patches(app, doc, tree, patches)
    for patch in patches:
        resolve(tree, patch.path).replace_self(patch.node)
    _shift_following_lines(tree, patches)
    _check_repeat(app, doc, tree)

    out = Path(app.outdir)
    targets = {S.TREE: Path(app.doctreedir) / f'{doc}{DOCTREE_SUFFIX}', S.PAGE: Path(builder_page(app, doc)),
               S.INDEX: out / NATIVE_INDEX, S.FIND: out / SEARCH_INDEX_FILENAME, S.ENVIRONMENT: environment}
    before = {name: _stat(path) for name, path in targets.items()}
    lacks_environment = before[S.ENVIRONMENT] is None and edit is None
    if before[S.TREE] is None or lacks_environment:
        raise Refused(f'{doc} has no cached doctree or environment')
    if edit is not None:
        edit.check()

    _stage(stage / S.TREE, targets[S.TREE], lambda stream: pickle_doctree(tree, stream))
    serialized = (stage / S.TREE).read_bytes()
    _write_page(app, doc, pickle.loads(serialized), stage / S.PAGE)
    # Sphinx writes the staged page by path, unsynced: sync its data before the rename (C5h-0).
    fsync_path(stage / S.PAGE)
    index = None
    if app.builder.search and before[S.INDEX] is not None:
        index = NativeIndexUpdate(targets[S.INDEX], before[S.INDEX], {doc})
        index.add(app, doc, pickle.loads(serialized))
        if not index.stage(stage / S.INDEX, targets[S.INDEX]):
            index = None
    # The resident Find reads this index at the native commit. Staging it
    # also records the page's new Find records in the environment.
    find = before[S.FIND] is not None and _stage_find(app, doc, pickle.loads(serialized), stage / S.FIND)
    # The environment records the page as read at the new capture's
    # modification time, in Sphinx's own unit (microseconds rounded up, as
    # ``sphinx.util.osutil._last_modified_time``), never a later clock: a save
    # after the capture has a later time, so Sphinx reads the page again
    # even after a crash. It is staged last and replaced last.
    record_publication(app, doc, new, pickle.loads(serialized))
    if edit is None:
        _stage(stage / S.ENVIRONMENT, environment, lambda stream: pickle.dump(env, stream, pickle.HIGHEST_PROTOCOL))
    else:
        # Read before the last check of the source: unchanged there, these
        # are the versions of the published source.
        sources = {doc: edit.sources(source)}
    if catalogue_capture.signature(source) != new.signature:
        raise Refused(f'{doc} changed while it was published')
    if catalogues and catalogue_versions(catalogues) != versions:
        raise Refused(f'The catalogue of {doc} changed while it was published')
    if edit is not None:
        if _stat(environment) != before[S.ENVIRONMENT]:
            raise Refused(f'The environment of {doc} changed while it was published')
        pin = edit.commit(app, doc, environment)
        # A native render must never load the parent environment once a
        # page or doctree it describes has been replaced (as
        # ``mihr_multi_render._publish_files``).
        from translations.environment_authority import drop_native
        drop_native(environment)

    _replace(stage / S.TREE, targets[S.TREE], before[S.TREE])
    _replace(stage / S.PAGE, targets[S.PAGE], before[S.PAGE])
    if index is not None:
        _replace(stage / S.INDEX, targets[S.INDEX], before[S.INDEX])
    if find:
        _replace(stage / S.FIND, targets[S.FIND], before[S.FIND])
    for directory in {targets[S.TREE].parent, targets[S.PAGE].parent, out}:
        sync_directory(directory)
    if edit is None:
        _replace(stage / S.ENVIRONMENT, environment, before[S.ENVIRONMENT])
        sync_directory(environment.parent)
    else:
        (stage / S.PIN).write_text(json.dumps(edit.acknowledge(pin, sources)), encoding='utf-8')
    return Published(doc, len(patches), targets[S.PAGE].stat().st_size, index is not None,
                     (time.perf_counter() - started) * MS_PER_SECOND)


def builder_page(app, doc: str) -> str:
    """The page Sphinx's HTML builder writes for *doc*."""
    return str(app.builder.get_output_path(doc))
