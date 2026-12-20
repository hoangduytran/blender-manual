"""Bounded publication of deferred compiler and search work for LiveHTML."""
from concurrent.futures import Future, ThreadPoolExecutor, wait
import logging
from typing import NamedTuple

_logger = logging.getLogger(__name__)


class ActivePublication(NamedTuple):
    """The one publication in flight: its language, the update it took, its future."""

    language: str
    update: object
    future: Future


class SearchMaintenance:
    """One worker and one coalesced pending update per configured language.

    *pending* is the caller's ``{language: update}`` dict (the watcher's pending search updates),
    shared by reference: the caller replaces a language's update to coalesce newer work, and this
    class deletes the entry once its publication succeeded. *publish(language, update)* runs on a
    single background thread, one language at a time, so publications never overlap. All other
    methods, and every access to *pending*, must come from the one owning (watcher) thread; the
    class takes no locks.
    """

    def __init__(self, pending, languages, publish):
        self.pending = pending
        self.languages = languages
        self.publish = publish
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='livehtml-maintenance')
        self.active = None
        self.blocked = set()

    def step(self, *, retry=False, schedule=True):
        """Collect a finished publication and, if idle, start the next one; never blocks.

        When the active publication has finished: if the pending update for its language is still
        the one it published (identity check), a success removes it from *pending*, a result of
        ``False`` (logged as a WARNING) or an exception blocks the language until a retry; a superseded
        update is simply left for the next publication. *retry* clears every blocked language first. With
        *schedule*, the first configured language that has a pending, unblocked update is
        submitted to the worker.

        Returns the exceptions of failed publications collected by this call, so that the caller
        can report them with their tracebacks (an exception of a superseded update is dropped).
        """
        errors = []
        if self.active is not None:
            language, update, future = self.active
            if not future.done():
                return errors
            self.active = None
            try:
                completed = future.result()
            except Exception as exc:
                if self.pending.get(language) is update:
                    errors.append(exc)
                    self.blocked.add(language)
            else:
                is_still_pending = self.pending.get(language) is update
                if is_still_pending:
                    if completed is False:
                        # Not a failed batch (those raise), so no failed-batch line. publish_search returns False
                        # when its input was superseded: the compiler cache's persist() no longer owns the receipt
                        # or its PO changed, or the PO changed under the index. Only a compact-mode replay error is
                        # a real failure; I/O errors raise (logging L3g, L3d review N3, L3g review S-1).
                        _logger.warning('Search publication for %s did not complete (superseded or not current); its '
                                        'update is held until the next batch retries it', language)
                        self.blocked.add(language)
                    else:
                        del self.pending[language]
        if retry:
            self.blocked.clear()
        if schedule and self.active is None:
            for language in self.languages:
                is_publishable = language in self.pending and language not in self.blocked
                if is_publishable:
                    update = self.pending[language]
                    future = self.executor.submit(self.publish, language, update)
                    self.active = ActivePublication(language, update, future)
                    break
        return errors

    def barrier(self):
        """Drain work already in flight before source or resource topology changes."""
        if self.active is not None:
            wait([self.active.future])
        return self.step(schedule=False)

    def close(self):
        """Wait for the publication in flight, collect it, and shut the worker down.

        Errors collected here are discarded; callers that need them call :meth:`barrier` first.
        """
        self.barrier()
        self.executor.shutdown(wait=True)
