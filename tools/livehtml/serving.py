"""One HTTP-owned serving view for verified pages and resident Find."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import StrEnum
import json
from hashlib import sha256
from html import escape
import os
from pathlib import Path
import shutil
import socket
import stat
import sys
from socketserver import StreamRequestHandler
from tempfile import TemporaryDirectory
from threading import Condition, RLock, Thread
from time import monotonic_ns, perf_counter, time
from typing import BinaryIO, NamedTuple
from uuid import uuid4

from common.constants import HTML_SUFFIX, MS_PER_SECOND, READING_HINTS_FILENAME, SEARCH_INDEX_FILENAME
from common.durability import FileStamp, file_stamp
from livehtml import serving_trace
from livehtml.fragments import FragmentHistory, verified_patches
from common.constants import COMPACT_JSON_SEPARATORS
from livehtml.http_names import DomPayloadKey, HttpHeader
from resources.prepared_tree import MARKER as RESOURCE_ONLY_MARKER
from search.search_keys import DeltaField, SearchAckField
from translations.mihr_keys import ENVIRONMENT_STAGE_PREFIX


BYTES_PER_MIB = 1024 * 1024
PROTOCOL_LIMIT = 2 * BYTES_PER_MIB
PAGE_LIMIT = 64 * BYTES_PER_MIB
GENERATION_HEADER = HttpHeader.MANUAL_GENERATION
# Seconds one control request may block on the private serving socket.
CONTROL_TIMEOUT_SECONDS = 45
# Seconds between shutdown checks of the control listener.
CONTROL_POLL_SECONDS = 0.05
# Permission bits for group and others: a private path has none of them.
GROUP_OTHER_PERMISSIONS = 0o077
PROTOCOL_LINE_END = b"\n"
PAGE_GLOB = "*" + HTML_SUFFIX
# Files beside the pages that a native render rewrites and that describe the
# pages it publishes: kept in the native snapshot and switched with the HTML
# (CP8 C4p-2b). MIHR publications cannot change them (MIHR refuses REPEAT
# record changes), so only the native path needs them.
GENERATION_RESOURCES = (READING_HINTS_FILENAME,)
PARENT_DIRECTORY = ".."
# Native backups and their owner lock (cleanup of abandoned sessions).
NATIVE_SNAPSHOT_PREFIX = ".find-native-"
NATIVE_SNAPSHOT_OWNER = ".serving-owner"
# Private staged pages written by the prewarmed renderer.
DOCTREES_DIRECTORY = ".doctrees"
STAGED_PAGE_NAME = "page"
DARWIN_PLATFORM = "darwin"
# HTTP status of a DOM fragment reply.
FRAGMENT_OK = 200
FRAGMENT_CONFLICT = 409


class ServingOperation(StrEnum):
    """Operations of the private watch-session control socket."""

    READY = "ready"
    PREPARE = "prepare"
    COMMIT = "commit"
    SETTLE = "settle"
    NATIVE_BEGIN = "native_begin"
    NATIVE_COMMIT = "native_commit"
    RESOURCE_VERSIONS = "resource_versions"
    RESOURCE_COMMIT = "resource_commit"


class ControlField(StrEnum):
    """JSON keys of control requests and replies."""

    OPERATION = "operation"
    RESULT = "result"
    ERROR = "error"
    DIGESTS = "digests"


class PreparedPublication(NamedTuple):
    """Find prepared for one compiler generation, awaiting its pages."""

    key: tuple
    revision: str
    index: object
    expected: set
    anchors: dict


class ExpiredGeneration(ValueError):
    """The caller must refresh the result against the current serving view."""


class PublishedResource(NamedTuple):
    """An open generation resource of the visible view and the version stamp that names it.

    The stamp is the live file's ``file_stamp`` when it was published, also
    for its snapshot copy, so an unchanged resource keeps its ETag while a
    native render is unpublished. The caller closes the stream.
    """

    stream: BinaryIO
    stamp: FileStamp


def serving_call(endpoint, operation, **fields):
    """Send a bounded control request over the private watch-session socket."""
    request = json.dumps({ControlField.OPERATION: operation, **fields},
                         separators=COMPACT_JSON_SEPARATORS).encode() + PROTOCOL_LINE_END
    if len(request) > PROTOCOL_LIMIT:
        raise ValueError("Serving generation request is too large")
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(CONTROL_TIMEOUT_SECONDS)
        connection.connect(endpoint)
        connection.sendall(request)
        with connection.makefile("rb") as stream:
            reply = json.loads(stream.readline(PROTOCOL_LIMIT + 1))
    if ControlField.ERROR in reply:
        raise RuntimeError(reply[ControlField.ERROR])
    return reply.get(ControlField.RESULT)


@dataclass(frozen=True)
class PublishedView:
    revision: str
    index: object
    key: tuple = ()
    pages: dict = field(default_factory=dict)


@dataclass
class LanguageView:
    output: Path
    visible: PublishedView
    prepared: PreparedPublication | None = None
    fallback: NativeSnapshot | None = None
    tokens: dict = field(default_factory=dict)
    fragments: FragmentHistory | None = None
    incompatible_revision: str | None = None


def _resident_index(output, language):
    from search.index_loader import invalidate_cache, load_index
    from search.resident_index import ResidentIndex

    path = output / SEARCH_INDEX_FILENAME
    if not _is_real_file(path):
        raise ValueError(f"No verified Find baseline for {language}")
    invalidate_cache(language)
    try:
        return ResidentIndex(load_index(path, language).records, language)
    finally:
        invalidate_cache(language)


def _page_name(output, path):
    path = Path(path)
    relative = path.relative_to(output)
    is_inside_language = PARENT_DIRECTORY not in relative.parts
    is_page = relative.suffix == HTML_SUFFIX
    if not (is_inside_language and is_page):
        raise ValueError("Expected a page inside the managed language")
    return relative.as_posix()


def _document_name(document):
    from translations.compiler_receipt import safe_slug

    if not safe_slug(document):
        raise ValueError("Invalid serving document")
    return document + HTML_SUFFIX


def _is_real_file(path):
    """A regular file reached without any symbolic link on its path."""
    return path.is_file() and path.resolve() == path


def _is_private_to_user(info):
    """Owned by this user, with no group or other permission bits."""
    return info.st_uid == os.getuid() and not info.st_mode & GROUP_OTHER_PERMISSIONS


def _page_copy():
    if sys.platform != DARWIN_PLATFORM:
        return shutil.copy2

    # APFS can retain old file contents across native in-place writes without
    # reading the full HTML corpus. Other filesystems use independent copies.
    from ctypes import CDLL, c_char_p, c_int

    clonefile = getattr(CDLL(None, use_errno=True), "clonefile", None)
    if clonefile is None:
        return shutil.copy2
    clonefile.argtypes = (c_char_p, c_char_p, c_int)
    clonefile.restype = c_int

    def clone_or_copy(source, destination):
        is_cloned = clonefile(os.fsencode(source), os.fsencode(destination), 0) == 0
        if not is_cloned:
            shutil.copy2(source, destination)

    return clone_or_copy


class NativeSnapshot:
    """Keep one independent native backup while this language has unfinished work.

    ``resources`` maps each :data:`GENERATION_RESOURCES` name to the
    ``file_stamp`` of the live file its copy was taken from, or ``None``
    when the published view had no such file.
    """

    def __init__(self, root):
        import fcntl

        self.directory = TemporaryDirectory(prefix=NATIVE_SNAPSHOT_PREFIX, dir=root)
        self.name = self.directory.name
        self.owner = open(Path(self.name) / NATIVE_SNAPSHOT_OWNER, "xb")
        fcntl.flock(self.owner, fcntl.LOCK_EX)
        self.resources: dict[str, FileStamp | None] = {}

    def cleanup(self):
        try:
            self.directory.cleanup()
        finally:
            self.owner.close()


def _snapshot_resource(live: Path, copy: Path, copy_file) -> FileStamp | None:
    """Copy the generation resource *live* to *copy*; the live file's stamp, or ``None`` when it is absent.

    The stamp must be the same before and after the copy: the single control
    writer starts the native render only after ``native_begin`` returns.
    A link (or anything but a regular file) counts as absent: the render
    never writes one, :meth:`ServingState.generation_resource` serves none
    (404) outside the window either, and an optional resource must not stop
    the native publication of the pages.

    :raises ValueError: the resource changed during the copy.
    """
    if not _is_real_file(live):
        return None
    before = file_stamp(live.stat())
    copy_file(live, copy)
    if file_stamp(live.stat()) != before:
        raise ValueError(f"Generation resource changed during the native snapshot: {live.name}")
    return before


def _advances_generation(key, visible_key):
    """Same compiler session as the visible view, with a newer generation."""
    return key[0] == visible_key[0] and key[1] > visible_key[1]


def _is_staged_page(path, staging):
    """A private page staged by the prewarmed renderer for this language."""
    if not path.is_relative_to(staging) or path.resolve() != path:
        return False
    is_prewarmed_stage = path.relative_to(staging).parts[0].startswith(ENVIRONMENT_STAGE_PREFIX)
    return is_prewarmed_stage and path.name == STAGED_PAGE_NAME


def _anchor_marker(anchor):
    """The bytes an HTML page contains when it defines *anchor*."""
    return f'id="{escape(anchor, quote=True)}"'.encode()


def _cleanup_abandoned_snapshots(root):
    import fcntl

    marker = root / RESOURCE_ONLY_MARKER
    is_managed_root = marker.is_file() and not marker.is_symlink()
    if not is_managed_root:
        return
    for directory in root.glob(NATIVE_SNAPSHOT_PREFIX + "*"):
        is_real_directory = directory.is_dir() and not directory.is_symlink()
        if not is_real_directory:
            continue
        info = directory.stat()
        if not _is_private_to_user(info):
            continue
        owner = directory / NATIVE_SNAPSHOT_OWNER
        try:
            fd = os.open(owner, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except OSError:
            continue
        with os.fdopen(fd, "rb") as stream:
            if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                continue
            try:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                continue
            current = directory.lstat()
            is_same_directory = (current.st_dev, current.st_ino) == (info.st_dev, info.st_ino)
            if is_same_directory:
                shutil.rmtree(directory)


class ServingState:
    """Serialize commits, while readers pin immutable records or complete page bytes."""

    def __init__(self, root, outputs, *, dom=False):
        self.root = Path(root).resolve()
        _cleanup_abandoned_snapshots(self.root)
        self.prefix = uuid4().hex
        self.lock = RLock()
        self.dom = dom
        self.dom_changed = Condition(self.lock)
        self.dom_stopping = False
        self.sequence = 0
        self.languages = {}
        for code, value in outputs.items():
            output = Path(value)
            is_managed_output = output.resolve() == output and output.is_relative_to(self.root)
            if not is_managed_output:
                raise ValueError("Invalid managed language output")
            self.languages[code] = LanguageView(
                output, self._view(_resident_index(output, code)),
                fragments=FragmentHistory() if dom else None,
            )

    def _view(self, index, key=(), pages=None):
        self.sequence += 1
        return PublishedView(f"{self.prefix}-{self.sequence}", index, key, pages or {})

    @staticmethod
    def _check(view, requested):
        is_expired = bool(requested) and view.revision != requested
        if is_expired:
            raise ExpiredGeneration("The Find results have expired")

    def search_view(self, language, requested=None):
        with self.lock:
            view = self.languages[language].visible
            serving_trace.select(language, view.revision)
            self._check(view, requested)
            return view

    def _page(self, language, path, requested, read):
        with self.lock:
            state = self.languages[language]
            view = state.visible
            if read:
                serving_trace.select(language, view.revision)
            self._check(view, requested)
            name = _page_name(state.output, path)
            token = state.tokens.get(name)
            if name in view.pages:
                return view.revision, token, view.pages[name] if read else None
            target = Path(state.fallback.name) / name if state.fallback is not None else state.output / name
            if target.resolve() != target:
                return view.revision, 0, None
            try:
                if read:
                    with target.open("rb") as stream:
                        return view.revision, token or os.fstat(stream.fileno()).st_mtime, stream.read()
                return view.revision, token or target.stat().st_mtime, None
            except (FileNotFoundError, IsADirectoryError, NotADirectoryError):
                return view.revision, token or 0, None

    def page(self, language, path, requested=None):
        return self._page(language, path, requested, True)

    def generation_resource(self, language: str, path: str | os.PathLike[str]) -> PublishedResource | None:
        """Open the visible generation's copy of a :data:`GENERATION_RESOURCES` file.

        While a native render is unpublished (``native_begin`` until
        ``native_commit``) that is the snapshot copy, named by the live
        file's stamp when it was copied; otherwise the live file. It is
        opened under the serving lock, so ``native_commit`` cannot remove
        the copy between the choice and the read.

        :param language: a managed language.
        :param path: the requested file inside the language's output.
        :returns: the open resource, or ``None`` when *path* is not a
            generation resource (it is then served as any other file).
        :raises FileNotFoundError: the visible generation has no such file.
        """
        with self.lock:
            state = self.languages[language]
            try:
                name = Path(path).relative_to(state.output).as_posix()
            except ValueError:
                return None
            if name not in GENERATION_RESOURCES:
                return None
            fallback = state.fallback
            if fallback is None:
                if not _is_real_file(state.output / name):   # absent or linked: as the snapshot sees it
                    raise FileNotFoundError(name)
                stream = open(state.output / name, "rb")
                return PublishedResource(stream, file_stamp(os.fstat(stream.fileno())))
            stamp = fallback.resources.get(name)
            if stamp is None:
                raise FileNotFoundError(name)
            return PublishedResource(open(Path(fallback.name) / name, "rb"), stamp)

    def page_token(self, language, path):
        return self._page(language, path, None, False)[1]

    def _publish_view(self, state, view, patches=None):
        """Advance HTML, Find and the browser journal under the same lock."""
        if state.fragments is not None:
            state.fragments.append(state.visible.revision, view.revision, patches)
            if patches is None:
                state.incompatible_revision = view.revision
        if serving_trace.enabled():
            language = next(code for code, item in self.languages.items() if item is state)
            serving_trace.publish(language, state.visible.revision, view.revision)
        state.visible = view
        if state.fragments is not None:
            self.dom_changed.notify_all()

    def wait_dom_generation(self, language, previous, timeout):
        with self.dom_changed:
            state = self.languages[language]
            self.dom_changed.wait_for(
                lambda: self.dom_stopping or state.visible.revision != previous, timeout)
            return None if self.dom_stopping else state.visible.revision

    def wait_dom_generations(self, previous, timeout):
        # Every instant state change is visible through one condition and lock
        # even when one browser connection multiplexes several languages.
        with self.dom_changed:
            def changed():
                return self.dom_stopping or any(
                    state.visible.revision != previous.get(language)
                    for language, state in self.languages.items())

            self.dom_changed.wait_for(changed, timeout)
            if self.dom_stopping:
                return None
            return {language: state.visible.revision for language, state in self.languages.items()}

    def stop_dom_streams(self):
        with self.dom_changed:
            self.dom_stopping = True
            self.dom_changed.notify_all()

    def dom_fragment(self, language, path, previous, requested):
        with self.lock:
            state = self.languages[language]
            name = _page_name(state.output, path)
            current = state.visible.revision
            if requested != current:
                return FRAGMENT_CONFLICT, {DomPayloadKey.GENERATION: current}
            data = state.fragments.patches(previous, current, name)
            if data is None:
                return FRAGMENT_CONFLICT, {DomPayloadKey.GENERATION: current, DomPayloadKey.RELOAD: True}
            return FRAGMENT_OK, {DomPayloadKey.FROM: previous, DomPayloadKey.TO: current, **data}

    def resource_versions(self, languages):
        with self.lock:
            return {language: self.languages[language].incompatible_revision for language in languages}

    def resource_commit(self, languages, baseline=None):
        with self.lock:
            for language in languages:
                state = self.languages[language]
                reset_published = baseline is not None and state.incompatible_revision != baseline[language]
                has_browser_journal = state.fragments is not None
                if not has_browser_journal or reset_published:
                    continue
                has_unfinished_publication = state.fallback is not None or state.prepared is not None
                if has_unfinished_publication:
                    raise ValueError("Wait for the pending HTML and Find publication before resetting resources")
                view = state.visible
                self._publish_view(state, self._view(view.index, view.key, view.pages))

    def prepare(self, language, key, changes):
        state = self.languages[language]
        key = tuple(key)
        view = self.search_view(language)
        has_incomplete_update = state.fallback is not None or bool(view.pages)
        if has_incomplete_update:
            raise ValueError("An incomplete serving update requires native recovery")
        if view.key and not _advances_generation(key, view.key):
            raise ValueError("Stale serving generation")
        expected = {_document_name(doc) for change in changes for doc in change[DeltaField.DOCUMENTS]}
        started = perf_counter()
        index = view.index.updated(changes)
        anchors = {_document_name(doc): values for doc, values in index.changed_anchors(changes).items()}
        with self.lock:
            if state.visible is not view:
                raise ValueError("Find baseline changed during preparation")
            state.prepared = PreparedPublication(key, view.revision, index, expected, anchors)
        print(f"MIHR synchronized Find prepared {language} compiler generation {key[1]} "
              f"at {monotonic_ns()} ({(perf_counter() - started) * MS_PER_SECOND:.3f} ms)", flush=True)

    def commit(self, language, key, files, digests=None, patches=None):
        state = self.languages[language]
        key = tuple(key)
        with self.lock:
            prepared = state.prepared
            is_current_preparation = (prepared is not None
                                      and (prepared.key, prepared.revision) == (key, state.visible.revision))
            if not is_current_preparation or state.fallback is not None:
                raise ValueError("Stale HTML and Find preparation")
        if {_document_name(doc) for doc in files} != prepared.expected:
            raise ValueError("The staged page set differs from Find ownership")
        pages = {}
        browser = {} if self.dom else None
        remaining = PAGE_LIMIT
        for document, file in files.items():
            name = _document_name(document)
            path = Path(file)
            staging = self.root / DOCTREES_DIRECTORY / language
            if not _is_staged_page(path, staging):
                raise ValueError("Invalid private staged page")
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
                info = os.fstat(stream.fileno())
                fits_remaining_budget = 0 < info.st_size <= remaining
                if not (stat.S_ISREG(info.st_mode) and fits_remaining_budget):
                    raise ValueError("Invalid or oversized staged page set")
                body = stream.read(info.st_size + 1)
                if len(body) != info.st_size:
                    raise ValueError("Staged page changed during publication")
            differs_from_proof = digests is not None and sha256(body).hexdigest() != digests.get(document)
            if differs_from_proof:
                raise ValueError("Staged HTML differs from the renderer proof")
            remaining -= len(body)
            for anchor in prepared.anchors.get(name, ()):
                if anchor and _anchor_marker(anchor) not in body:
                    raise ValueError(f"Missing Find anchor in the staged page: {name}#{anchor}")
            pages[name] = body
            if browser is not None:
                browser[name] = verified_patches((patches or {}).get(document), body)
        with self.lock:
            is_superseded = state.prepared is not prepared or state.visible.revision != prepared.revision
            if is_superseded:
                raise ValueError("Serving generation was superseded")
            token = time()
            state.tokens.update(dict.fromkeys(pages, token))
            # This assignment is the only visibility point for both views.
            self._publish_view(state, self._view(prepared.index, key, pages), browser)
            published_at = monotonic_ns()
            state.prepared = None
            revision = state.visible.revision
        print(f"MIHR synchronized publication {language} generation {revision} "
              f"at {published_at}", flush=True)
        return revision

    def settle(self, language, key):
        state = self.languages[language]
        with self.lock:
            if state.visible.key != tuple(key):
                raise ValueError("Cannot settle an unrelated serving generation")
            view = state.visible
        for name, body in view.pages.items():
            if (state.output / name).read_bytes() != body:
                raise ValueError("Canonical HTML differs from the committed serving page")
        with self.lock:
            if state.visible is not view:
                raise ValueError("Serving view changed before durable completion")
            state.visible = PublishedView(view.revision, view.index, view.key)

    def native_begin(self, language):
        """Preserve the old HTML routes before the native writer can mutate them."""
        state = self.languages[language]
        if state.fallback is not None:
            return
        # The single control writer serializes mutations. Readers can continue
        # using stable live files while the backup is being constructed.
        snapshot = NativeSnapshot(self.root)
        started = perf_counter()
        page_count = 0
        try:
            directory = Path(snapshot.name)
            snapshot_page = _page_copy()
            for path in state.output.rglob(PAGE_GLOB):
                is_real_page = path.is_file() and not path.is_symlink()
                if not is_real_page:
                    continue
                dest = directory / path.relative_to(state.output)
                dest.parent.mkdir(parents=True, exist_ok=True)
                snapshot_page(path, dest)
                page_count += 1
            for name in GENERATION_RESOURCES:
                snapshot.resources[name] = _snapshot_resource(state.output / name, directory / name, snapshot_page)
            with self.lock:
                state.fallback = snapshot
                state.prepared = None
        except BaseException:
            snapshot.cleanup()
            raise
        print(f"MIHR synchronized native snapshot {language}: {page_count} pages "
              f"in {(perf_counter() - started) * MS_PER_SECOND:.1f} ms", flush=True)

    @staticmethod
    def _same_page_version(prior, live):
        try:
            original, current = prior.stat(), live.stat()
        except (FileNotFoundError, NotADirectoryError):
            return False
        is_regular_file = stat.S_ISREG(current.st_mode)
        has_same_version = (original.st_mtime_ns, original.st_size) == (current.st_mtime_ns, current.st_size)
        return is_regular_file and has_same_version

    @staticmethod
    def _verify_native_routes(state, index, backup):
        prior_routes = state.visible.index.route_anchors()
        for doc, anchors in index.route_anchors().items():
            name = _document_name(doc)
            live = state.output / name
            prior = backup / name
            previous_anchors = prior_routes.get(doc, frozenset())
            exists = _is_real_file(live)
            if not exists:
                # A pre-existing pseudo page may come from an old Find
                # baseline. Refuse newly missing or retired routes.
                is_old_pseudo_page = (doc in prior_routes and name not in state.visible.pages
                                      and not prior.is_file())
                if not is_old_pseudo_page:
                    raise ValueError(f"Native Find points to an unavailable page: {name}")
                continue
            unchanged = (name not in state.visible.pages
                         and ServingState._same_page_version(prior, live))
            if unchanged and anchors <= previous_anchors:
                continue
            body = live.read_bytes()
            for anchor in anchors:
                marker = _anchor_marker(anchor)
                if marker in body:
                    continue
                if anchor not in previous_anchors:
                    raise ValueError(f"New native Find anchor is unavailable: {name}#{anchor}")
                old_body = state.visible.pages.get(name)
                if old_body is None and _is_real_file(prior):
                    old_body = prior.read_bytes()
                if old_body is None or marker in old_body:
                    raise ValueError(f"Native Find anchor was retired: {name}#{anchor}")

    def native_commit(self, language):
        state = self.languages[language]
        if state.fallback is None:
            raise ValueError("Native publication has no protected serving baseline")
        index = _resident_index(state.output, language)
        fallback = state.fallback
        backup = Path(fallback.name)
        self._verify_native_routes(state, index, backup)
        retired = [path.relative_to(backup).as_posix() for path in backup.rglob(PAGE_GLOB)
                   if not (state.output / path.relative_to(backup)).is_file()]
        # A direct render can expose its reload token before the file's
        # eventual mtime. Preserve that token on unrelated native edits.
        tokens = {name: token for name, token in state.tokens.items()
                  if name not in state.visible.pages
                  and self._same_page_version(backup / name, state.output / name)}
        tokens.update(dict.fromkeys(retired, time()))
        with self.lock:
            state.fallback = None
            view = self._view(index)
            self._publish_view(state, view)
            state.tokens = tokens
        fallback.cleanup()
        print(f"MIHR synchronized native publication {language} generation {view.revision}", flush=True)
        return view.revision

    def close(self):
        for state in self.languages.values():
            state.visible.index.close()
            if state.fallback is not None:
                state.fallback.cleanup()


class _Control(StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(CONTROL_TIMEOUT_SECONDS)
        try:
            line = self.rfile.readline(PROTOCOL_LIMIT + 1)
            is_complete_line = line.endswith(PROTOCOL_LINE_END) and len(line) <= PROTOCOL_LIMIT
            if not is_complete_line:
                raise ValueError("Invalid serving request size")
            request = json.loads(line)
            operation = request.pop(ControlField.OPERATION)
            is_unproved_commit = (operation == ServingOperation.COMMIT
                                  and request.get(ControlField.DIGESTS) is None)
            if is_unproved_commit:
                raise ValueError("A serving commit requires renderer page digests")
            state = self.server.state
            commands = {
                ServingOperation.READY: lambda: True,
                ServingOperation.PREPARE: state.prepare,
                ServingOperation.COMMIT: state.commit,
                ServingOperation.SETTLE: state.settle,
                ServingOperation.NATIVE_BEGIN: state.native_begin,
                ServingOperation.NATIVE_COMMIT: state.native_commit,
                ServingOperation.RESOURCE_VERSIONS: state.resource_versions,
                ServingOperation.RESOURCE_COMMIT: state.resource_commit,
            }
            reply = {ControlField.RESULT: commands[operation](**request)}
        except (KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
            reply = {ControlField.ERROR: str(exc)}
        self.wfile.write(json.dumps(reply).encode() + PROTOCOL_LINE_END)


@contextmanager
def serving_control(endpoint, state):
    """The listener lives with the existing HTTP process, never on its public port."""
    from socketserver import UnixStreamServer

    path = Path(endpoint)
    if path.parent.stat().st_mode & GROUP_OTHER_PERMISSIONS:
        raise ValueError("Expected a private serving socket directory")
    with UnixStreamServer(endpoint, _Control) as listener:
        listener.state = state
        worker = Thread(target=listener.serve_forever, kwargs={"poll_interval": CONTROL_POLL_SECONDS},
                        name="manual-serving-control", daemon=True)
        worker.start()
        try:
            yield
        finally:
            listener.shutdown()
            worker.join()
            path.unlink(missing_ok=True)
            state.close()


def render_settled(config, language):
    """No document of *language* awaits rendering (an untranslated language never does).

    A session killed in the middle of a generation leaves its documents
    pending in the receipt; until they are rendered, the pages on disk may
    mix the old and the new catalogue, so nothing may be served from them.
    No receipt (or a corrupt one) is not settled either: startup renders,
    which writes one.
    """
    # Imported here, as in verified_search_seed: the HTTP server imports this
    # module and must not load the compiler and Babel at its own startup.
    from translations.compiler_receipt import read_previous, receipt_path
    from translations.pending_invalidations import FIELD
    from translations.smart_mo_compile import ShardRunConfig

    if not config.for_language(language).is_translated:
        return True
    state, corrupt = read_previous(receipt_path(ShardRunConfig.from_build_config(config, language)), language)
    return not corrupt and state is not None and not state.get(FIELD, {}).get('pending')


def verified_search_seed(config, language):
    """A disk Find baseline must correspond to the currently compiled catalogue."""
    from translations.compiler_receipt import (
        CACHE_DEFERRED, SEARCH_ACK, SEARCH_FINGERPRINT, input_signature, read_previous, receipt_path,
    )
    from translations.compiler_recovery import REPLAY_ERRORS, verify_reference
    from translations.pending_invalidations import FIELD
    from translations.smart_mo_compile import ShardRunConfig

    record = config.for_language(language)
    target = record.output_dir / SEARCH_INDEX_FILENAME
    if not record.is_translated:
        return _is_real_file(target)
    cfg = ShardRunConfig.from_build_config(config, language)
    state, corrupt = read_previous(receipt_path(cfg), language)
    has_unfinished_compilation = (corrupt or state is None or state.get(CACHE_DEFERRED)
                                  or state.get(FIELD, {}).get('pending'))
    if has_unfinished_compilation:
        return False
    acknowledgement = state.get(SEARCH_ACK)
    try:
        verify_reference(cfg, state)
        return (state['status'] == 'compiled'
                and state.get('input_signature') == input_signature(cfg.po_path)
                and isinstance(acknowledgement, dict)
                and acknowledgement.get(SearchAckField.FINGERPRINT) == state.get(SEARCH_FINGERPRINT)
                and acknowledgement.get(SearchAckField.OUTPUT_SIGNATURE) == input_signature(target))
    except REPLAY_ERRORS:
        return False
