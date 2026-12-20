"""LiveHTML's use of the single private MIHR repository.

Captures each language's exact inputs before it renders and records them
durably after the generation is visible (see :class:`LiveSnapshots`). The
repository itself is :mod:`translations.mihr_repository`.
"""

from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass
from pathlib import Path
import threading
import time
from typing import TYPE_CHECKING

from common.constants import DEFAULT_LANGUAGE, MS_PER_SECOND
from translations import catalogue_capture
from translations.mihr_repository import COMPACT_LOOSE, SESSION_COMPACT_LOOSE, MihrRepository, build_key

if TYPE_CHECKING:
    from common.build_config import MultiLanguageBuildConfig


# Source folders and binary suffixes left to the resource watcher.
EXCLUDED_SOURCE_FOLDERS = ('images', '__pycache__')
BINARY_SUFFIXES = ('png', 'jpg', 'jpeg', 'gif', 'webp', 'svg', 'mp4', 'webm', 'ogg', 'blend', 'pyc', 'zip')
CAPTURE_WORKERS = 4
# Abbreviated commit name in log lines.
SHORT_COMMIT_LENGTH = 12
# Position of the published commit in ``MihrRepository.state`` (observed, published).
STATE_PUBLISHED = 1


def source_paths(config: 'MultiLanguageBuildConfig') -> list[str]:
    """Checkout-relative pathspecs of the English sources every language renders from.

    Every text input under the source directory (RST, includes, ``conf.py``,
    fragments and other non-binary dependencies). Images and other binary
    resources stay with the resource watcher and are never imported.
    """
    root = Path(config.project_root)
    source = Path(config.source_dir).relative_to(root).as_posix()
    excluded = [f':(exclude,glob){source}/{folder}/**' for folder in EXCLUDED_SOURCE_FOLDERS]
    excluded += [f':(exclude,glob){source}/**/*.{suffix}' for suffix in BINARY_SUFFIXES]
    return [f'{source}/**', *excluded]


def catalogue_path(config: 'MultiLanguageBuildConfig', code: str) -> str | None:
    """Checkout-relative path of *code*'s catalogue, ``None`` for English."""
    record = config.for_language(code)
    if not record.is_translated:
        return None
    return Path(record.po_path).relative_to(Path(config.project_root)).as_posix()


@dataclass(frozen=True)
class Staged:
    """The exact inputs of one language's render, captured before it starts.

    ``index`` holds the English sources (this language's private copy of the
    batch's one English staging); ``data`` is the catalogue's exact bytes and
    ``signature`` the file identity they were read under. They stay in memory
    until the snapshot is durably recorded. ``started`` is when the capture
    began (``time.perf_counter``); ``read_ns`` the wall-clock time
    (``time.time_ns``) taken just *before* the English sources were staged:
    a lower bound of every read Git made of them. A source saved after Git
    read it, during the staging, therefore has a time not visibly older than
    ``read_ns``, so a capture with this read time is racy and is refused
    (review of 3a760471a, B1).
    """

    code: str
    index: Path
    catalogue: str | None
    data: bytes | None
    signature: tuple[int, ...] | None
    started: float
    read_ns: int


class LiveSnapshots:
    """LiveHTML's use of the repository (opt-in with the private Git store).

    Contract (P41 review): before a language renders, :meth:`begin` captures
    its exact inputs (sources staged in a private index, catalogue bytes in
    memory). After the generation is visible, :meth:`published` queues the
    durable record: the snapshot is committed as observed and, only if the
    working inputs still match what was captured (so the render consumed
    exactly them), the build's published ref moves to it. The log line
    ``MIHR durable acknowledgement`` marks that moment. A failed batch
    (:meth:`abandon`) records the snapshot as observed only. If the process
    stops before the durable record, the published ref still names the older
    generation and the startup render re-establishes the newer one, so
    nothing is claimed that was not rendered.

    Synchronization strategy: each language has one single-thread queue, so
    its snapshots are committed in batch order; languages proceed
    concurrently and the repository's per-language locks keep their indexes
    and refs apart. ``begin``/``published``/``abandon``/``close`` are called
    from the coordinator thread only. A Git failure is logged and never fails
    a batch; the coordinator's pending state stays authoritative. The startup
    snapshots (``_startup``) are written by the queue threads, each before
    it sets its language's event (``_decided``); :meth:`exact_startup` reads
    a language's snapshot only after seeing that event set, on the main
    thread, before the coordinator starts, and :meth:`startup_source` then
    reads only those languages' snapshots, which no thread writes again.
    """

    def __init__(self, config: 'MultiLanguageBuildConfig', repository: MihrRepository,
                 log: Callable[..., None] = print):
        """Record *config*'s languages in *repository*, the composition root's one handle (CP8 C4e).

        ``print`` is this tooling's log channel: watcher output is parsed by
        the acceptance tools.
        """
        self.config = config
        self.repository = repository
        self.build = build_key(config.build_root)
        self.sources = source_paths(config)
        self.log = log
        self.capture = ThreadPoolExecutor(CAPTURE_WORKERS, thread_name_prefix='mihr-capture')
        self.queues: dict[str, ThreadPoolExecutor] = {}
        # Each language's exact startup snapshot, ``(commit, read_ns)``: written
        # by the language's queue thread (``_persist``) before it sets the
        # language's event in ``_decided``, and read only after that event.
        self._startup: dict[str, tuple[str, int]] = {}
        # One event per language whose startup record is queued, set by the
        # queue thread once its startup decision is made (before compaction).
        # Created on the coordinator thread before the record is queued.
        self._decided: dict[str, threading.Event] = {}

    def begin(self, codes: Iterable[str]) -> dict[str, Staged]:
        """Capture each language's exact inputs; call before rendering.

        The English sources are staged once for the batch, into the English
        index (``MihrRepository.stage`` of :data:`DEFAULT_LANGUAGE`), and each
        language gets its own copy of that staging (CP8 C4f); the catalogues
        are read on the capture workers meanwhile. The trees, commits and refs
        are those of staging each language's own index: every language stages
        the same pathspecs (:func:`source_paths`) of the same working files,
        and ``MihrRepository.commit_snapshot`` adds its catalogue to its copy.
        The per-language index files are no longer staged (and not deleted).

        Coordinator thread. ``MihrRepository.stage`` holds the shared
        repository lock and the English index lock, so a staging and the
        English snapshot's commit are serialized.
        """
        codes = list(codes)
        if not codes:
            return {}
        started = time.perf_counter()
        reads = {code: self.capture.submit(self._read_catalogue, code) for code in codes}
        shared = failure = None
        # Before the staging: a lower bound of Git's reads (Staged.read_ns).
        read_ns = time.time_ns()
        try:
            shared = self.repository.stage(DEFAULT_LANGUAGE, self.sources)
        except Exception as exc:  # noqa: BLE001 - a record, never a batch failure
            failure = exc
        handles = {}
        try:
            for code, future in reads.items():
                error = failure
                try:
                    catalogue, data, signature = future.result()
                    index = None if shared is None else self.repository.copy_index(shared, code)
                except Exception as exc:  # noqa: BLE001 - a record, never a batch failure
                    error, index = exc, None
                if index is None:
                    self.log(f'MIHR repository could not capture {code}: {error}', flush=True)
                    continue
                handles[code] = Staged(code, index, catalogue, data, signature, started, read_ns)
        finally:
            if shared is not None:
                shared.unlink(missing_ok=True)
        return handles

    def _read_catalogue(self, code: str) -> tuple[str | None, bytes | None, tuple[int, ...] | None]:
        """*code*'s catalogue path, exact bytes and identity; three ``None`` for English.

        Runs on a capture worker, outside any lock (the capture is a stable
        read). The process's shared capture: the incremental compiler of the
        same save reuses these bytes instead of reading again.
        """
        catalogue = catalogue_path(self.config, code)
        if catalogue is None:
            return None, None, None
        capture = catalogue_capture.read(Path(self.config.project_root) / catalogue)
        return catalogue, capture.data, capture.signature

    def published(self, handles: dict[str, Staged], codes: Iterable[str], *, startup: bool = False) -> None:
        """Queue the durable record of languages whose generation is visible.

        With *startup*, the records of the session's startup generation: each
        one that is exact is kept as the language's startup snapshot
        (:meth:`exact_startup`).
        """
        visible = time.perf_counter()
        for code in codes:
            if code in handles:
                if startup:
                    self._decided[code] = threading.Event()
                self._queue(handles.pop(code), visible, startup)

    def abandon(self, handles: dict[str, Staged]) -> None:
        """A failed batch: record its snapshots as observed, not published."""
        for staged in handles.values():
            self._queue(staged, None)
        handles.clear()

    def _queue(self, staged: Staged, visible: float | None, startup: bool = False) -> None:
        """Queue :meth:`_persist` of *staged* on its language's single-thread queue (batch order)."""
        queue = self.queues.get(staged.code)
        if queue is None:
            queue = self.queues[staged.code] = ThreadPoolExecutor(1, thread_name_prefix=f'mihr-{staged.code}')
        queue.submit(self._persist, staged, visible, startup)

    def _inputs_unchanged(self, staged: Staged) -> bool:
        if staged.catalogue is not None:
            try:
                current = catalogue_capture.signature(Path(self.config.project_root) / staged.catalogue)
            except OSError:
                return False
            if current != staged.signature:
                return False
        return self.repository.unchanged(staged.index, self.sources)

    def _persist(self, staged: Staged, visible: float | None, startup: bool = False) -> None:
        """Commit *staged* as observed; publish it only if its inputs were unchanged until *visible*.

        Runs on the language's queue thread. *visible* is ``None`` for a
        failed batch. With *startup*, an exact snapshot is also kept as the
        language's startup snapshot (:meth:`exact_startup`), and the
        language's startup decision is signalled before the compaction, so
        :meth:`exact_startup` does not wait for it; a failure or an inexact
        snapshot signals it too, with no startup snapshot. A failure is
        logged; the staged index copy is always removed.
        """
        code = staged.code
        decided = self._decided.get(code) if startup else None
        try:
            is_exact = visible is not None and self._inputs_unchanged(staged)
            blobs = {staged.catalogue: staged.data} if staged.catalogue is not None else None
            commit, created = self.repository.commit_snapshot(code, staged.index, blobs)
            if not is_exact:
                reason = 'render failed' if visible is None else 'inputs changed during render'
                self.log(f'MIHR repository observed {code} {commit[:SHORT_COMMIT_LENGTH]} created={created}; '
                         f'not published ({reason})', flush=True)
                return
            is_already_published = self.repository.state(code, self.build)[STATE_PUBLISHED] == commit
            if not is_already_published:
                self.repository.publish(code, commit, build=self.build)
            if decided is not None:
                self._startup[code] = (commit, staged.read_ns)
                decided.set()
            done = time.perf_counter()
            self.log(f'MIHR durable acknowledgement {code} {commit[:SHORT_COMMIT_LENGTH]} created={created} '
                     f'visible_to_durable_ms={(done - visible) * MS_PER_SECOND:.1f} '
                     f'capture_to_durable_ms={(done - staged.started) * MS_PER_SECOND:.1f}', flush=True)
            self._compact(SESSION_COMPACT_LOOSE)
        except Exception as exc:  # noqa: BLE001 - logged; the change stays pending
            self.log(f'MIHR repository could not record {code}: {exc}', flush=True)
        finally:
            if decided is not None:
                decided.set()
            staged.index.unlink(missing_ok=True)

    def _compact(self, minimum_loose: int) -> None:
        try:
            compacted = self.repository.compact(minimum_loose=minimum_loose)
        except Exception as exc:  # noqa: BLE001 - maintenance; history stays readable
            self.log(f'MIHR repository compaction failed: {exc}', flush=True)
            return
        if compacted is not None:
            self.log(f'MIHR repository compacted {compacted}', flush=True)

    def drain(self) -> None:
        """Wait until every queued snapshot is durably recorded."""
        for queue in list(self.queues.values()):
            queue.submit(lambda: None).result()

    def exact_startup(self, timeout: float) -> list[str]:
        """Wait up to *timeout* seconds for the startup decisions; the languages whose startup snapshot was exact.

        CP8 C4e, owner decision Q2: the watcher waits for the startup records
        before serving, so that the first English edit of each language can
        take its previous version from Git (:meth:`startup_source`). A
        startup snapshot is exact when its inputs were still the staged ones
        once the startup generation was visible (the same check that moves
        the published ref); one that was not leaves the language without a
        startup snapshot.

        The wait is on the serving critical path, so it is bounded (review
        of 3a760471a, S1): a language not decided within *timeout* (a held
        repository lock, a slow Git) is logged and left out, and its first
        English edits render natively. It does not wait for the compaction
        that follows a record (:meth:`_persist` signals before it).

        Main thread, before the coordinator starts. Each queue thread writes
        its language's startup snapshot before it sets the language's event,
        and the snapshot is read only after the event was seen set.
        """
        deadline = time.monotonic() + timeout
        exact, late = [], []
        for code, decided in sorted(self._decided.items()):
            if not decided.wait(max(0.0, deadline - time.monotonic())):
                late.append(code)
            elif code in self._startup:
                exact.append(code)
        if late:
            self.log(f'MIHR repository startup records not decided within {timeout:g} s: {",".join(late)}; '
                     f'their first English edits render natively', flush=True)
        return exact

    def startup_source(self, code: str, name: str, signature: tuple[int, ...]) -> catalogue_capture.Capture:
        """English source *name* as *code*'s exact startup snapshot holds it, captured under *signature*.

        *name* is relative to the source directory; *signature* is the
        version the caller knows these bytes had (the trusted inventory's
        startup version). The capture's read time is the snapshot's
        ``read_ns``. One Git read (``MihrRepository.blob``).

        :raises KeyError: *code* has no exact startup snapshot (:meth:`exact_startup`).
        :raises RuntimeError: Git could not read the source from the commit.
        """
        commit, read_ns = self._startup[code]
        path = (Path(self.config.source_dir).relative_to(Path(self.config.project_root)) / name).as_posix()
        return catalogue_capture.Capture(self.repository.blob(commit, path), tuple(signature), read_ns)

    def close(self, timeout: float | None = None) -> None:
        """Finish queued records, stop the workers, then compact (session end).

        *timeout*: a session stopping on a signal (F1, review N1). The queued
        records get *timeout* seconds in all, measured as :meth:`drain` does
        (a marker queued behind them). If one is unfinished then, the records
        not yet started are cancelled and ``RuntimeError`` is raised: recovery
        is that of a killed session (the published ref still names the older
        generation; the next process removes the orphaned index copies,
        ``MihrRepository`` index sweep). A record already running is not
        stopped: it finishes on its own thread (its snapshot commit, about five
        Git commands, then its publication, then a repack under the
        repository's blocking lock), each Git command bounded by
        ``GIT_TIMEOUT_SECONDS``; the interpreter's exit joins that one record
        only, not the queue. The bound covers the records, not the compaction
        that follows them when they finish in time.

        :raises RuntimeError: with *timeout*, a record still unfinished then;
            the caller's session then exits non-zero.
        """
        if timeout is None:
            self.capture.shutdown(wait=True)
            for queue in self.queues.values():
                queue.shutdown(wait=True)
            self._compact(COMPACT_LOOSE)
            return
        executors = [self.capture, *self.queues.values()]
        _, unfinished = wait([executor.submit(lambda: None) for executor in executors], timeout)
        for executor in executors:
            executor.shutdown(wait=False, cancel_futures=True)
        if unfinished:
            raise RuntimeError(f'MIHR records not finished within {timeout:g} s of the stop request; '
                               f'the rest are cancelled and recovered by the next session')
        self._compact(COMPACT_LOOSE)
