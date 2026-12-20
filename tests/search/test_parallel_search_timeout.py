"""The pool-backed Find search (``index_searcher.run_parallel_search``) is bounded in time (CP8 D-2).

Without the resident index, ``serve_docs`` runs each Find request in the shared worker pool. A regular
expression that backtracks catastrophically must not hold the pool's workers for good: the search fails
with ``TimeoutError`` within ``REGEX_TIMEOUT_SECONDS``, its pool is stopped, and the next search starts a
new pool.
"""
import multiprocessing
import threading
import time

import pytest

from common.constants import FIELD_MSGSTR
from search import index_searcher
from search.index_loader import LoadedIndex
from search.searchable_record import SearchableRecord, SearchRequest

# Short enough for a unit test, long enough for a plain search to finish on a loaded machine.
LIMIT_SECONDS = 1.0
# Slack for stopping the pool after the deadline.
MARGIN_SECONDS = 5.0
# Nested quantifiers against text that ends in a non-matching character: exponential backtracking.
CATASTROPHIC = "^(a+)+$"
STALLING_TEXT = "a" * 32 + "!"


def _index(texts):
    """A loaded index with one batch per pool worker, so a stalling search occupies every worker."""
    records = [SearchableRecord(f"m{number}", text, f"m{number}", text, [("manual/a.rst", 1)], ["/vi/a.html"],
                                ["section"]) for number, text in enumerate(texts)]
    workers = index_searcher.get_pool()._processes
    batches = [records[number::workers] for number in range(workers)]
    return LoadedIndex(records=records, batches=[batch for batch in batches if batch], lang="vi", pkl_path=None)


def _request(query, limit):
    return SearchRequest(query=query, field=FIELD_MSGSTR, lang="vi", regex=True, limit=limit)


def _search(index, query, limit=200):
    request = _request(query, limit)
    return [hit for batch in index_searcher.run_parallel_search(index, request) for hit in batch]


@pytest.fixture
def bounded(monkeypatch):
    monkeypatch.setattr(index_searcher, "REGEX_TIMEOUT_SECONDS", LIMIT_SECONDS)
    yield
    index_searcher.shutdown_pool()


def test_catastrophic_regex_times_out_and_later_searches_work(bounded):
    index = _index([STALLING_TEXT] * 64 + ["plain text"])
    stalled_pool = index_searcher.get_pool()
    started = time.monotonic()
    with pytest.raises(TimeoutError, match="time limit"):
        _search(index, CATASTROPHIC)
    assert time.monotonic() - started < LIMIT_SECONDS + MARGIN_SECONDS
    # The stalled pool is stopped; the next search starts a new one and finds its hit.
    assert index_searcher._pool is None
    assert [hit.msgstr for hit in _search(index, "plain")] == ["plain text"]
    assert index_searcher._pool is not stalled_pool


def test_search_sharing_a_stopped_pool_fails_within_the_bound(bounded):
    """Stopping a stalled pool aborts the other searches on it: each fails at its own deadline, none hangs.

    This is the accepted cost of the shared pool (D-2 architecture review): the innocent search reports an
    error once, and the search after it works.
    """
    index = _index([STALLING_TEXT] * 64 + ["plain text"])
    errors = {}

    def run(name, query):
        try:
            errors[name] = _search(index, query)
        except TimeoutError as exc:
            errors[name] = exc

    stalling = threading.Thread(target=run, args=("stalling", CATASTROPHIC))
    started = time.monotonic()
    stalling.start()
    time.sleep(0.2)   # the stalling batches are queued first and hold every worker
    innocent = threading.Thread(target=run, args=("innocent", "plain"))
    innocent.start()
    for thread in (stalling, innocent):
        thread.join(LIMIT_SECONDS + MARGIN_SECONDS)
        assert not thread.is_alive()
    assert time.monotonic() - started < LIMIT_SECONDS + MARGIN_SECONDS + 0.2
    assert isinstance(errors["stalling"], TimeoutError)
    assert isinstance(errors["innocent"], TimeoutError)
    assert [hit.msgstr for hit in _search(index, "plain")] == ["plain text"]


def _workers_stopped(pool):
    return index_searcher._pool is not pool and not any(worker.is_alive() for worker in pool._pool)


def _one_quick_hit_among_stalling_batches():
    """One batch per worker: the first answers at once with one hit, every other one stalls."""
    workers = index_searcher.get_pool()._processes
    if workers < 2:
        pytest.skip("needs a pool of two workers or more")
    return _index(["aaaa"] + [STALLING_TEXT] * (workers - 1))


def test_a_search_that_reaches_its_limit_leaves_no_batch_running(bounded):
    """D-2 review D2-1: ``limit=1`` ends the search at its first hit; the stalling batches must not outlive it."""
    index = _one_quick_hit_among_stalling_batches()
    pool = index_searcher.get_pool()
    started = time.monotonic()
    assert [hit.msgstr for hit in _search(index, CATASTROPHIC, limit=1)] == ["aaaa"]
    assert time.monotonic() - started < LIMIT_SECONDS + MARGIN_SECONDS
    assert _workers_stopped(pool)


def test_a_closed_search_leaves_no_batch_running(bounded):
    """A consumer that closes the search after its first batch does not leave the other batches running."""
    index = _one_quick_hit_among_stalling_batches()
    pool = index_searcher.get_pool()
    search = index_searcher.run_parallel_search(index, _request(CATASTROPHIC, 100))
    assert [hit.msgstr for hit in next(search)] == ["aaaa"]
    started = time.monotonic()
    search.close()
    assert time.monotonic() - started < LIMIT_SECONDS + MARGIN_SECONDS
    assert _workers_stopped(pool)


def test_no_batch_starts_for_a_limit_below_one(monkeypatch):
    def no_pool():
        raise AssertionError("a search with no result to give started its batches")

    monkeypatch.setattr(index_searcher, "get_pool", no_pool)
    index = LoadedIndex(records=[], batches=[[]], lang="vi", pkl_path=None)
    for limit in (0, -1):
        assert list(index_searcher.run_parallel_search(index, _request(CATASTROPHIC, limit))) == []


class _FakePool:
    """A pool whose every batch answers *each* seconds after it is asked for, with no hit."""

    def __init__(self, each):
        self.each = each
        self.terminated = False

    def imap_unordered(self, function, args):
        return self

    def next(self, timeout):
        if timeout < self.each:
            time.sleep(timeout)
            raise multiprocessing.TimeoutError
        time.sleep(self.each)
        return []

    def terminate(self):
        self.terminated = True

    def join(self):
        pass


def test_the_deadline_bounds_the_whole_search_not_each_batch(monkeypatch):
    """D-2 review D2-3: three batches of 0.6 x the bound each answer within a per-batch bound; the search fails."""
    pool = _FakePool(0.6 * LIMIT_SECONDS)
    monkeypatch.setattr(index_searcher, "REGEX_TIMEOUT_SECONDS", LIMIT_SECONDS)
    monkeypatch.setattr(index_searcher, "_pool", pool)
    index = LoadedIndex(records=[], batches=[[], [], []], lang="vi", pkl_path=None)
    started = time.monotonic()
    with pytest.raises(TimeoutError, match="time limit"):
        list(index_searcher.run_parallel_search(index, _request("plain", 200)))
    assert time.monotonic() - started < LIMIT_SECONDS + 0.5
    assert pool.terminated and index_searcher._pool is None


def test_a_late_timeout_leaves_a_replaced_pool_running(monkeypatch):
    """D-2 review D2-3: a search timing out on a pool already replaced does not stop the new pool."""
    old, new = _FakePool(0), _FakePool(0)
    monkeypatch.setattr(index_searcher, "_pool", new)
    index_searcher._stop_stalled_pool(old)
    assert index_searcher._pool is new
    assert not new.terminated and not old.terminated
