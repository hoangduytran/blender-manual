"""The PO-change HTML rebuild: outcome of one rebuild, and scheduling of many.

``subprocess.run`` and the rebuild itself are replaced by recorders; threads are
coordinated with events (no sleeps) and every worker is joined through
``RebuildScheduler.wait_idle``.

Before this was fixed, each PO change started its own thread (two rebuilds of
one language ran sphinx-build on the same output at once), return codes were
ignored (Sphinx ran after a failed MO compile and a failure looked like a
success), and the targeted build left re-read pages unwritten (stale HTML).

Run: python3 -m pytest tests/incremental/test_html_rebuild.py -q
"""

from __future__ import annotations

import os
import select
import sys
import threading

import pytest

from common import shared_resources  # noqa: E402
from common.po_changes import PoChange  # noqa: E402
from incremental_fixture import Project, entry  # noqa: E402
from incremental import html_rebuild  # noqa: E402
from incremental.html_rebuild import PoHtmlRebuilder, RebuildRequest, RebuildResult, RebuildScheduler  # noqa: E402

WAIT = 5.0   # generous upper bound for event waits; never slept


class _Done:
    def __init__(self, returncode: int) -> None:
        self.returncode = returncode


def _runner(codes: dict[str, int], calls: list[tuple[str, list[str]]]):
    def run(argv, **_kw):
        kind = "mo" if "smart_mo_compile" in " ".join(map(str, argv)) else "html"
        calls.append((kind, list(map(str, argv))))
        return _Done(codes.get(kind, 0))
    return run


def _change(project: Project, *docs: str) -> PoChange:
    return PoChange("vi", project.po, frozenset(), frozenset(docs), project.config)


@pytest.fixture
def ready(project: Project) -> Project:
    project.write_po(entry("A", "x"))
    shared_resources.publish(shared_resources.shared_dir_for(project.config))   # English built earlier
    return project


# --- one rebuild -------------------------------------------------------------

def test_success_compiles_mo_then_runs_a_normal_incremental_build(ready: Project) -> None:
    calls: list = []
    result = html_rebuild.rebuild_html(RebuildRequest.from_change(_change(ready, "a")), run=_runner({}, calls))
    assert [kind for kind, _ in calls] == ["mo", "html"]
    assert not any(arg.endswith(".rst") for arg in calls[1][1]), "a targeted build leaves re-read pages stale"
    assert (result.ok, result.stage, result.documents) == (True, "html", frozenset({"a"}))


def test_failed_mo_compile_is_a_failure_and_sphinx_does_not_run(ready: Project) -> None:
    calls: list = []
    result = html_rebuild.rebuild_html(RebuildRequest.from_change(_change(ready, "a")), run=_runner({"mo": 3}, calls))
    assert [kind for kind, _ in calls] == ["mo"]
    assert (result.ok, result.stage, result.returncode) == (False, "mo", 3)


def test_failed_sphinx_build_is_a_failure(ready: Project) -> None:
    result = html_rebuild.rebuild_html(RebuildRequest.from_change(_change(ready, "a")), run=_runner({"html": 2}, []))
    assert (result.ok, result.stage, result.returncode) == (False, "html", 2)


@pytest.mark.parametrize("why", ["po-missing", "not-configured"])
def test_nothing_to_rebuild_runs_nothing(ready: Project, why: str) -> None:
    calls: list = []
    change = _change(ready, "a")
    if why == "po-missing":
        change = PoChange("vi", ready.po.with_name("gone.po"), frozenset(), frozenset(), ready.config)
    else:
        change = PoChange("vi", ready.po, frozenset(), frozenset(), None)
    result = html_rebuild.rebuild_html(RebuildRequest.from_change(change), run=_runner({}, calls))
    assert calls == [] and (result.ok, result.stage) == (True, "skipped")


def test_requests_merge_their_pages_and_keep_the_newest_configuration(ready: Project) -> None:
    first = RebuildRequest.from_change(_change(ready, "a"))
    later = RebuildRequest.from_change(PoChange("vi", ready.po, frozenset(), frozenset({"b"}), None))
    merged = first.merge(later)
    assert merged.documents == frozenset({"a", "b"}) and merged.build_config is None


# --- scheduling --------------------------------------------------------------

class _GatedRebuild:
    """A rebuild that blocks until released and records overlap."""

    def __init__(self, outcomes=()) -> None:
        self.started, self.release = threading.Event(), threading.Event()
        self.seen: list[frozenset[str]] = []
        self.outcomes = list(outcomes)
        self._lock, self._active, self.peak = threading.Lock(), 0, 0

    def __call__(self, request: RebuildRequest) -> RebuildResult:
        with self._lock:
            self._active += 1
            self.peak = max(self.peak, self._active)
            self.seen.append(request.documents)
        self.started.set()
        self.release.wait(WAIT)
        with self._lock:
            self._active -= 1
        outcome = self.outcomes.pop(0) if self.outcomes else True
        if isinstance(outcome, BaseException):
            raise outcome
        return RebuildResult(request.language, outcome, "html", request.documents, 0 if outcome else 1)


def test_changes_during_a_rebuild_are_coalesced_into_one_follow_up(ready: Project) -> None:
    rebuild = _GatedRebuild()
    scheduler = RebuildScheduler(rebuild)
    scheduler.submit(_change(ready, "a"))
    assert rebuild.started.wait(WAIT)
    scheduler.submit(_change(ready, "b"))
    scheduler.submit(_change(ready, "c"))
    rebuild.release.set()
    assert scheduler.wait_idle(WAIT)
    assert rebuild.seen == [frozenset({"a"}), frozenset({"b", "c"})]   # nothing lost, nothing repeated
    assert rebuild.peak == 1                                            # never two builds of one language
    assert [r.ok for r in scheduler.results] == [True, True]


@pytest.mark.parametrize("outcome", [False, RuntimeError("boom")], ids=["build-failed", "rebuild-raised"])
def test_a_failure_is_recorded_as_failed_and_retried_with_the_next_change(ready: Project, outcome) -> None:
    rebuild = _GatedRebuild([outcome, True])
    rebuild.release.set()
    scheduler = RebuildScheduler(rebuild)
    scheduler.submit(_change(ready, "a"))
    assert scheduler.wait_idle(WAIT)
    assert [(r.ok, r.documents) for r in scheduler.results] == [(False, frozenset({"a"}))]
    scheduler.submit(_change(ready, "b"))
    assert scheduler.wait_idle(WAIT)
    assert rebuild.seen[-1] == frozenset({"a", "b"})                  # the failed pages are not forgotten
    assert [r.ok for r in scheduler.results] == [False, True]


def test_rebuilder_hands_every_change_to_its_scheduler(ready: Project) -> None:
    rebuild = _GatedRebuild()
    rebuild.release.set()
    rebuilder = PoHtmlRebuilder(RebuildScheduler(rebuild))
    rebuilder.on_po_change(_change(ready, "a"))
    assert rebuilder.scheduler.wait_idle(WAIT)
    assert rebuild.seen == [frozenset({"a"})]
    assert rebuilder.needs_initial_refresh("vi", ready.po) is False


def test_two_languages_never_build_at_once(ready: Project) -> None:
    """Different outputs, but shared assets (build/shared): one worker for all languages."""
    rebuild = _GatedRebuild()
    scheduler = RebuildScheduler(rebuild)
    scheduler.submit(_change(ready, "a"))
    assert rebuild.started.wait(WAIT)
    scheduler.submit(PoChange("ru", ready.po, frozenset(), frozenset({"r"}), ready.config))
    rebuild.release.set()
    assert scheduler.wait_idle(WAIT)
    assert rebuild.seen == [frozenset({"a"}), frozenset({"r"})] and rebuild.peak == 1
    assert [r.language for r in scheduler.results] == ["vi", "ru"]


def test_the_follow_up_reads_the_po_as_it_is_when_it_runs(ready: Project) -> None:
    contents: list[str] = []
    gate = _GatedRebuild()

    def rebuild(request: RebuildRequest) -> RebuildResult:
        contents.append(request.po_path.read_text(encoding="utf-8"))
        return gate(request)

    scheduler = RebuildScheduler(rebuild)
    scheduler.submit(_change(ready, "a"))
    assert gate.started.wait(WAIT)
    for value in ("v2", "v3"):
        ready.write_po(entry("A", value))
        scheduler.submit(_change(ready, "a"))
    gate.release.set()
    assert scheduler.wait_idle(WAIT)
    assert len(contents) == 2 and '"v3"' in contents[1]


def _same(project: Project) -> PoChange:
    return PoChange("vi", project.po, frozenset(), frozenset(), project.config, compared=True)


def test_a_save_that_renders_the_same_starts_no_rebuild_unless_one_failed(ready: Project) -> None:
    rebuild = _GatedRebuild([False, True])
    rebuild.release.set()
    scheduler = RebuildScheduler(rebuild)
    scheduler.submit(_same(ready))
    assert scheduler.wait_idle(WAIT) and rebuild.seen == []            # idle server: nothing rebuilt
    scheduler.submit(_change(ready, "a"))
    assert scheduler.wait_idle(WAIT) and [r.ok for r in scheduler.results] == [False]
    scheduler.submit(_same(ready))                                     # saving again retries the failure
    assert scheduler.wait_idle(WAIT)
    assert [r.ok for r in scheduler.results] == [False, True] and rebuild.seen[-1] == frozenset({"a"})


def test_close_stops_the_running_child_drops_pending_work_and_refuses_more(ready: Project) -> None:
    started = threading.Event()
    scheduler = RebuildScheduler()

    def run(argv, **kwargs):
        started.set()
        return scheduler._run_child([sys.executable, "-c", "import threading; threading.Event().wait()"], **kwargs)

    scheduler._rebuild = lambda request: html_rebuild.rebuild_html(request, run=run)
    scheduler.submit(_change(ready, "a"))
    assert started.wait(WAIT)
    scheduler.submit(_change(ready, "b"))                              # pending behind the running one
    assert scheduler.close(WAIT)
    assert [(r.ok, r.stage, r.documents) for r in scheduler.results] == [(False, "mo", frozenset({"a"}))]
    scheduler.submit(_change(ready, "c"))
    assert scheduler.wait_idle(WAIT) and len(scheduler.results) == 1


GRANDCHILD = """
import os, subprocess, sys, threading
fd = int(sys.argv[1])
subprocess.Popen([sys.executable, "-c", "import threading; threading.Event().wait()"], pass_fds=(fd,))
os.write(fd, b"started")
threading.Event().wait()
"""


def test_close_terminates_the_whole_build_process_tree(ready: Project) -> None:
    """sphinx-build -j forks workers: none may outlive close() (each holds the pipe's write end)."""
    read_end, write_end = os.pipe()
    scheduler = RebuildScheduler()

    def run(argv, **kwargs):
        return scheduler._run_child([sys.executable, "-c", GRANDCHILD, str(write_end)], pass_fds=(write_end,), **kwargs)

    scheduler._rebuild = lambda request: html_rebuild.rebuild_html(request, run=run)
    scheduler.submit(_change(ready, "a"))
    try:
        assert select.select([read_end], [], [], WAIT)[0] and os.read(read_end, 7) == b"started"
        os.close(write_end)
        assert scheduler.close(WAIT)
        assert select.select([read_end], [], [], WAIT)[0], "a build process survived close()"
        assert os.read(read_end, 1) == b""                      # EOF: every holder has exited
    finally:
        os.close(read_end)


# --- English-first (Feature B: English is the only writer of build/shared) ----

def _english_runner(project: Project, calls: list[str], *, english_code: int = 0, publishes: bool = True):
    english_out = str(project.config.for_language("en").output_dir)

    def run(argv, **_kw):
        argv = list(map(str, argv))
        if english_out in argv:
            calls.append("en-html")
            if english_code == 0 and publishes:
                shared_resources.publish(shared_resources.shared_dir_for(project.config))
            return _Done(english_code)
        calls.append("mo" if "smart_mo_compile" in " ".join(argv) else "html")
        return _Done(0)
    return run


def _unpublished(project: Project) -> Project:
    project.write_po(entry("A", "x"))
    assert shared_resources.readiness_problems(shared_resources.shared_dir_for(project.config))
    return project


def test_unpublished_shared_builds_english_before_the_language(project: Project) -> None:
    calls: list[str] = []
    request = RebuildRequest.from_change(_change(_unpublished(project), "a"))
    result = html_rebuild.rebuild_html(request, run=_english_runner(project, calls))
    assert calls == ["en-html", "mo", "html"]
    assert (result.ok, result.stage) == (True, "html")


@pytest.mark.parametrize("english_code, publishes", [(2, False), (0, False)])
def test_failed_english_preparation_starts_no_language_build(project: Project, english_code, publishes) -> None:
    calls: list[str] = []
    request = RebuildRequest.from_change(_change(_unpublished(project), "a"))
    result = html_rebuild.rebuild_html(
        request, run=_english_runner(project, calls, english_code=english_code, publishes=publishes))
    assert calls == ["en-html"]
    assert (result.ok, result.stage) == (False, "shared")
