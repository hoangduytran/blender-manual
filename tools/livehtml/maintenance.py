"""Bounded publication of deferred compiler and search work for LiveHTML."""
from concurrent.futures import Future, ThreadPoolExecutor, wait
from typing import NamedTuple


class ActivePublication(NamedTuple):
    """The one publication in flight: its language, the update it took, its future."""

    language: str
    update: object
    future: Future


class SearchMaintenance:
    """One worker and one coalesced pending update per configured language."""

    def __init__(self, pending, languages, publish):
        self.pending = pending
        self.languages = languages
        self.publish = publish
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix='livehtml-maintenance')
        self.active = None
        self.blocked = set()

    def step(self, *, retry=False, schedule=True):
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
                    errors.append(str(exc))
                    self.blocked.add(language)
            else:
                is_still_pending = self.pending.get(language) is update
                if is_still_pending:
                    if completed is False:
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
        self.barrier()
        self.executor.shutdown(wait=True)
