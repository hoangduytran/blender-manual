"""Bounded publication of deferred compiler and search work for LiveHTML."""
from concurrent.futures import ThreadPoolExecutor, wait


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
                if self.pending.get(language) is update:
                    if completed is False:
                        self.blocked.add(language)
                    else:
                        del self.pending[language]
        if retry:
            self.blocked.clear()
        if schedule and self.active is None:
            for language in self.languages:
                if language in self.pending and language not in self.blocked:
                    update = self.pending[language]
                    self.active = language, update, self.executor.submit(self.publish, language, update)
                    break
        return errors

    def barrier(self):
        """Drain work already in flight before source or resource topology changes."""
        if self.active is not None:
            wait([self.active[2]])
        return self.step(schedule=False)

    def close(self):
        self.barrier()
        self.executor.shutdown(wait=True)
