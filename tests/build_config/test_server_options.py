"""serve_docs.py options: in-place reload (--live) is separate from HTML rebuild.

Run: python3 -m pytest tests/build_config/test_server_options.py -q
"""

from __future__ import annotations

import os
import signal

import pytest

import serve_docs  # noqa: E402


@pytest.mark.parametrize("argv, live, html_rebuild, find", [
    ([], False, True, True),                                             # make serve
    (["--no-search-html-rebuild"], True, False, True),                   # old liveall / current serve commands
    (["--no-search-html-rebuild", "--no-live"], False, False, True),     # index refresh only, no reload
    (["--live"], True, True, True),
    (["--no-live"], False, True, True),
    (["--live", "--no-search-html-rebuild"], True, False, True),         # liveall now
    (["--live", "--no-search-html-rebuild", "--no-find"], True, False, False),  # liveall --no-find
])
def test_option_combinations(argv: list[str], live: bool, html_rebuild: bool, find: bool) -> None:
    args = serve_docs.build_parser().parse_args(argv)
    assert serve_docs.live_mode(args.live, args.no_search_html_rebuild) is live
    assert (not args.no_search_html_rebuild) is html_rebuild
    assert (not args.no_find) is find


def test_live_and_no_live_are_exclusive_last_wins() -> None:
    assert serve_docs.build_parser().parse_args(["--live", "--no-live"]).live is False


class _Stoppable:
    def __init__(self) -> None:
        self.stopped = 0

    def po_listener(self):
        return None

    def stop(self) -> None:
        self.stopped += 1


class _Server:
    def __init__(self, exc: BaseException) -> None:
        self.exc = exc

    def serve_forever(self) -> None:
        raise self.exc

    def server_close(self) -> None:
        pass


@pytest.mark.parametrize("exc", [KeyboardInterrupt(), serve_docs._ReloadServer()], ids=["ctrl-c", "reload"])
def test_shutdown_and_reload_stop_incremental_rebuilds_first(tmp_path, monkeypatch, exc) -> None:
    """No rebuild child may outlive the server and overlap the next server's rebuild."""
    incremental = _Stoppable()
    monkeypatch.setattr(serve_docs.DocsHandler, "incremental", incremental)
    monkeypatch.setattr(serve_docs.os, "execv", lambda *a: None)
    serve_docs._serve_until_stopped(_Server(exc), tmp_path / "marker", live=False)
    assert incremental.stopped == 1


class _Terminated(_Server):
    def __init__(self) -> None:
        super().__init__(RuntimeError("unused"))

    def serve_forever(self) -> None:
        os.kill(os.getpid(), signal.SIGTERM)     # what `serve_docs.py --kill` / make stop sends


def test_sigterm_stops_incremental_before_the_server_exits(tmp_path, monkeypatch) -> None:
    incremental = _Stoppable()
    monkeypatch.setattr(serve_docs.DocsHandler, "incremental", incremental)
    before = signal.getsignal(signal.SIGTERM)
    serve_docs._serve_until_stopped(_Terminated(), tmp_path / "marker", live=False)
    assert incremental.stopped == 1
    assert signal.getsignal(signal.SIGTERM) is before       # the handler is restored
