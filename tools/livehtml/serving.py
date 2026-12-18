"""One HTTP-owned serving view for verified pages and resident Find."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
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
from uuid import uuid4

from common.constants import ENV_SERVING_SOCKET, SEARCH_INDEX_FILENAME
from livehtml import serving_trace
from livehtml.fragments import FragmentHistory, verified_patches


PROTOCOL_LIMIT = 2 * 1024 * 1024
PAGE_LIMIT = 64 * 1024 * 1024
GENERATION_HEADER = "X-Manual-Generation"


class ExpiredGeneration(ValueError):
    """The caller must refresh the result against the current serving view."""


def serving_call(endpoint, operation, **fields):
    """Send a bounded control request over the private watch-session socket."""
    request = json.dumps({"operation": operation, **fields}, separators=(",", ":")).encode() + b"\n"
    if len(request) > PROTOCOL_LIMIT:
        raise ValueError("Serving generation request is too large")
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(45)
        connection.connect(endpoint)
        connection.sendall(request)
        with connection.makefile("rb") as stream:
            reply = json.loads(stream.readline(PROTOCOL_LIMIT + 1))
    if "error" in reply:
        raise RuntimeError(reply["error"])
    return reply.get("result")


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
    prepared: tuple | None = None
    fallback: NativeSnapshot | None = None
    tokens: dict = field(default_factory=dict)
    fragments: FragmentHistory | None = None
    incompatible_revision: str | None = None


def _resident_index(output, language):
    from search.index_loader import invalidate_cache, load_index
    from search.resident_index import ResidentIndex

    path = output / SEARCH_INDEX_FILENAME
    if not path.is_file() or path.resolve() != path:
        raise ValueError(f"No verified Find baseline for {language}")
    invalidate_cache(language)
    try:
        return ResidentIndex(load_index(path, language).records, language)
    finally:
        invalidate_cache(language)


def _page_name(output, path):
    path = Path(path)
    relative = path.relative_to(output)
    if ".." in relative.parts or relative.suffix != ".html":
        raise ValueError("Expected a page inside the managed language")
    return relative.as_posix()


def _document_name(document):
    from translations.compiler_receipt import safe_slug

    if not safe_slug(document):
        raise ValueError("Invalid serving document")
    return document + ".html"


def _page_copy():
    if sys.platform != "darwin":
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
        if clonefile(os.fsencode(source), os.fsencode(destination), 0) != 0:
            shutil.copy2(source, destination)

    return clone_or_copy


class NativeSnapshot:
    """Keep one independent native backup while this language has unfinished work."""

    def __init__(self, root):
        import fcntl

        self.directory = TemporaryDirectory(prefix=".find-native-", dir=root)
        self.name = self.directory.name
        self.owner = open(Path(self.name) / ".serving-owner", "xb")
        fcntl.flock(self.owner, fcntl.LOCK_EX)

    def cleanup(self):
        try:
            self.directory.cleanup()
        finally:
            self.owner.close()


def _cleanup_abandoned_snapshots(root):
    import fcntl

    marker = root / ".resource-only-v1"
    if not marker.is_file() or marker.is_symlink():
        return
    for directory in root.glob(".find-native-*"):
        if directory.is_symlink() or not directory.is_dir():
            continue
        info = directory.stat()
        if info.st_uid != os.getuid() or info.st_mode & 0o077:
            continue
        owner = directory / ".serving-owner"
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
            if (current.st_dev, current.st_ino) == (info.st_dev, info.st_ino):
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
            if output.resolve() != output or not output.is_relative_to(self.root):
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
        if requested and view.revision != requested:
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
                return 409, {"generation": current}
            data = state.fragments.patches(previous, current, name)
            if data is None:
                return 409, {"generation": current, "reload": True}
            return 200, {"from": previous, "to": current, **data}

    def resource_versions(self, languages):
        with self.lock:
            return {language: self.languages[language].incompatible_revision for language in languages}

    def resource_commit(self, languages, baseline=None):
        with self.lock:
            for language in languages:
                state = self.languages[language]
                reset_published = baseline is not None and state.incompatible_revision != baseline[language]
                if state.fragments is None or reset_published:
                    continue
                if state.fallback is not None or state.prepared is not None:
                    raise ValueError("Wait for the pending HTML and Find publication before resetting resources")
                view = state.visible
                self._publish_view(state, self._view(view.index, view.key, view.pages))

    def prepare(self, language, key, changes):
        state = self.languages[language]
        key = tuple(key)
        view = self.search_view(language)
        if state.fallback is not None or view.pages:
            raise ValueError("An incomplete serving update requires native recovery")
        if view.key and (key[0] != view.key[0] or key[1] <= view.key[1]):
            raise ValueError("Stale serving generation")
        expected = {_document_name(doc) for change in changes for doc in change["documents"]}
        started = perf_counter()
        index = view.index.updated(changes)
        anchors = {_document_name(doc): values for doc, values in index.changed_anchors(changes).items()}
        with self.lock:
            if state.visible is not view:
                raise ValueError("Find baseline changed during preparation")
            state.prepared = key, view.revision, index, expected, anchors
        print(f"MIHR synchronized Find prepared {language} compiler generation {key[1]} "
              f"at {monotonic_ns()} ({(perf_counter() - started) * 1000:.3f} ms)", flush=True)

    def commit(self, language, key, files, digests=None, patches=None):
        state = self.languages[language]
        key = tuple(key)
        with self.lock:
            prepared = state.prepared
            if (prepared is None or prepared[:2] != (key, state.visible.revision)
                    or state.fallback is not None):
                raise ValueError("Stale HTML and Find preparation")
        if {_document_name(doc) for doc in files} != prepared[3]:
            raise ValueError("The staged page set differs from Find ownership")
        pages = {}
        browser = {} if self.dom else None
        remaining = PAGE_LIMIT
        for document, file in files.items():
            name = _document_name(document)
            path = Path(file)
            staging = self.root / ".doctrees" / language
            if (not path.is_relative_to(staging) or path.resolve() != path
                    or not path.relative_to(staging).parts[0].startswith(".prewarmed-environment-")
                    or path.name != "page"):
                raise ValueError("Invalid private staged page")
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= remaining:
                    raise ValueError("Invalid or oversized staged page set")
                body = stream.read(info.st_size + 1)
                if len(body) != info.st_size:
                    raise ValueError("Staged page changed during publication")
            if digests is not None and sha256(body).hexdigest() != digests.get(document):
                raise ValueError("Staged HTML differs from the renderer proof")
            remaining -= len(body)
            for anchor in prepared[4].get(name, ()):
                if anchor and f'id="{escape(anchor, quote=True)}"'.encode() not in body:
                    raise ValueError(f"Missing Find anchor in the staged page: {name}#{anchor}")
            pages[name] = body
            if browser is not None:
                browser[name] = verified_patches((patches or {}).get(document), body)
        with self.lock:
            if state.prepared is not prepared or state.visible.revision != prepared[1]:
                raise ValueError("Serving generation was superseded")
            token = time()
            state.tokens.update(dict.fromkeys(pages, token))
            # This assignment is the only visibility point for both views.
            self._publish_view(state, self._view(prepared[2], key, pages), browser)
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
            for path in state.output.rglob("*.html"):
                if path.is_symlink() or not path.is_file():
                    continue
                dest = directory / path.relative_to(state.output)
                dest.parent.mkdir(parents=True, exist_ok=True)
                snapshot_page(path, dest)
                page_count += 1
            with self.lock:
                state.fallback = snapshot
                state.prepared = None
        except BaseException:
            snapshot.cleanup()
            raise
        print(f"MIHR synchronized native snapshot {language}: {page_count} pages "
              f"in {(perf_counter() - started) * 1000:.1f} ms", flush=True)

    @staticmethod
    def _same_page_version(prior, live):
        try:
            original, current = prior.stat(), live.stat()
        except (FileNotFoundError, NotADirectoryError):
            return False
        return (stat.S_ISREG(current.st_mode)
                and (original.st_mtime_ns, original.st_size) == (current.st_mtime_ns, current.st_size))

    @staticmethod
    def _verify_native_routes(state, index, backup):
        prior_routes = state.visible.index.route_anchors()
        for doc, anchors in index.route_anchors().items():
            name = _document_name(doc)
            live = state.output / name
            prior = backup / name
            previous_anchors = prior_routes.get(doc, frozenset())
            exists = live.is_file() and live.resolve() == live
            if not exists:
                # A pre-existing pseudo page may come from an old Find
                # baseline. Refuse newly missing or retired routes.
                if doc not in prior_routes or name in state.visible.pages or prior.is_file():
                    raise ValueError(f"Native Find points to an unavailable page: {name}")
                continue
            unchanged = (name not in state.visible.pages
                         and ServingState._same_page_version(prior, live))
            if unchanged and anchors <= previous_anchors:
                continue
            body = live.read_bytes()
            for anchor in anchors:
                marker = f'id="{escape(anchor, quote=True)}"'.encode()
                if marker in body:
                    continue
                if anchor not in previous_anchors:
                    raise ValueError(f"New native Find anchor is unavailable: {name}#{anchor}")
                old_body = state.visible.pages.get(name)
                if old_body is None and prior.is_file() and prior.resolve() == prior:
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
        retired = [path.relative_to(backup).as_posix() for path in backup.rglob("*.html")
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
        self.connection.settimeout(45)
        try:
            line = self.rfile.readline(PROTOCOL_LIMIT + 1)
            if not line.endswith(b"\n") or len(line) > PROTOCOL_LIMIT:
                raise ValueError("Invalid serving request size")
            request = json.loads(line)
            operation = request.pop("operation")
            if operation == "commit" and request.get("digests") is None:
                raise ValueError("A serving commit requires renderer page digests")
            state = self.server.state
            commands = {
                "ready": lambda: True,
                "prepare": state.prepare,
                "commit": state.commit,
                "settle": state.settle,
                "native_begin": state.native_begin,
                "native_commit": state.native_commit,
                "resource_versions": state.resource_versions,
                "resource_commit": state.resource_commit,
            }
            reply = {"result": commands[operation](**request)}
        except (KeyError, TypeError, ValueError, OSError, RuntimeError) as exc:
            reply = {"error": str(exc)}
        self.wfile.write(json.dumps(reply).encode() + b"\n")


@contextmanager
def serving_control(endpoint, state):
    """The listener lives with the existing HTTP process, never on its public port."""
    from socketserver import UnixStreamServer

    path = Path(endpoint)
    if path.parent.stat().st_mode & 0o077:
        raise ValueError("Expected a private serving socket directory")
    with UnixStreamServer(endpoint, _Control) as listener:
        listener.state = state
        worker = Thread(target=listener.serve_forever, kwargs={"poll_interval": 0.05},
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
        return target.is_file() and target.resolve() == target
    cfg = ShardRunConfig.from_build_config(config, language)
    state, corrupt = read_previous(receipt_path(cfg), language)
    if corrupt or state is None or state.get(CACHE_DEFERRED) or state.get(FIELD, {}).get('pending'):
        return False
    acknowledgement = state.get(SEARCH_ACK)
    try:
        verify_reference(cfg, state)
        return (state['status'] == 'compiled'
                and state.get('input_signature') == input_signature(cfg.po_path)
                and isinstance(acknowledgement, dict)
                and acknowledgement.get('fingerprint') == state.get(SEARCH_FINGERPRINT)
                and acknowledgement.get('output_signature') == input_signature(target))
    except REPLAY_ERRORS:
        return False
