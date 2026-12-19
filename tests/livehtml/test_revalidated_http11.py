"""Revalidated responses as HTTP/1.1 with ``Connection: close`` (CP8 C4p-2 review B2; owner 18:04).

The LiveHTML handler speaks HTTP/1.0. Chromium never sent ``If-None-Match`` on an
HTTP/1.0 response, so ``reading_hints.json`` and ``get_config`` were downloaded in
full on every navigation. ``reload_response.send_revalidatable_status`` answers
the ETag-validated responses (``serve_revalidated_asset`` and ``/api/get_config``)
as HTTP/1.1 and closes the connection after each. These tests qualify that change
on the wire, through the production server class ``serve_docs.ThreadedHTTPServer``:
framing, connection closure, keep-alive clients, 304 without a body, the routes that
stay HTTP/1.0 (pages, the livereload poll, errors, the SSE stream), HTTP/1.0
clients, concurrency, interrupted connections, and socket, thread and descriptor
cleanup. The browser side is tests/repeatable/test_reading_hints_browser.py.
"""

from __future__ import annotations

import http.client
import os
import socket
import stat
import sys
import threading
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
for _path in (_REPO_ROOT / "build_files" / "extensions", _REPO_ROOT / "tools"):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

import serve_docs  # type: ignore[import-not-found]  # noqa: E402
from common.build_config import MultiLanguageBuildConfig  # type: ignore[import-not-found]  # noqa: E402
from common.constants import SEARCH_INDEX_FILENAME  # type: ignore[import-not-found]  # noqa: E402
from common.utils import canonical_json  # type: ignore[import-not-found]  # noqa: E402
from livehtml import serving  # type: ignore[attr-defined]  # noqa: E402
from livehtml.browser_http import EVENTS_PATH, DomStreams  # type: ignore[import-not-found]  # noqa: E402
from search.index_builder import write_index  # type: ignore[import-not-found]  # noqa: E402

LANG = "vi"
HINTS = f"/{LANG}/reading_hints.json"
SCRIPT = f"/{LANG}/_static/js/reading_hints.js"
CONFIG = "/api/get_config"
PAGE = f"/{LANG}/doc.html"
HINTS_BODY = b'{"schema":1,"language":"vi"}\n'
SCRIPT_BODY = b"(() => {})();\n"
LARGE = f"/{LANG}/large.json"
LARGE_SIZE = 8 * 1024 * 1024       # larger than the socket buffers, so a closing reader interrupts the write
TIMEOUT_S = 5
WORKERS = 6
STATUS_11_OK = b"HTTP/1.1 200 OK"
STATUS_11_NOT_MODIFIED = b"HTTP/1.1 304 Not Modified"
SETTLE_S = 0.5
CLIENTS = 32


def _config(tmp_path: Path) -> MultiLanguageBuildConfig:
    root = tmp_path / "project"
    (root / "manual").mkdir(parents=True, exist_ok=True)
    (root / "manual" / "conf.py").write_text('project = "fixture"\n', encoding="utf-8")
    catalogue = root / "locale" / LANG / "LC_MESSAGES"
    catalogue.mkdir(parents=True, exist_ok=True)
    (catalogue / "blender_manual.po").write_text("", encoding="utf-8")
    return MultiLanguageBuildConfig.from_inputs(root, languages=("en", LANG), pilling_repeatable=True)


def _site(tmp_path: Path) -> Path:
    root = tmp_path / "build"
    language = root / LANG
    (language / "_static" / "js").mkdir(parents=True)
    (language / "reading_hints.json").write_bytes(HINTS_BODY)
    (language / "_static" / "js" / "reading_hints.js").write_bytes(SCRIPT_BODY)
    (language / "doc.html").write_text("<html><body><p>x</p></body></html>", encoding="utf-8")
    (language / "large.json").write_bytes(b"x" * LARGE_SIZE)
    return root


@contextmanager
def _serve(tmp_path: Path, *, dom: bool = False) -> Iterator[int]:
    """The production server class with DocsHandler (poll mode, or DOM mode with its streams); yields the port."""
    root = _site(tmp_path)
    config = _config(tmp_path)
    attributes = {"build_dir": str(root), "available_langs": ["en", LANG], "quiet": True,
                  "client_config": canonical_json(config.client_document()),
                  "client_fingerprint": config.client_fingerprint()}
    state = None
    if dom:
        write_index([], root / LANG / SEARCH_INDEX_FILENAME)
        state = serving.ServingState(root, {LANG: root / LANG}, dom=True)
        attributes |= {"serving": state, "lang_dirs": {LANG: str(root / LANG)}}
    handler = type("FixtureHandler", (serve_docs.DocsHandler,), attributes)
    server = serve_docs.ThreadedHTTPServer(("127.0.0.1", 0), handler, max_workers=WORKERS)
    if dom:
        server.dom_streams = DomStreams(state)
        server.dom_script = server.dom_worker = b""
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        thread.join(timeout=TIMEOUT_S)
        server.server_close()
        if state is not None:
            state.close()
        assert not thread.is_alive()


def _exchange(port: int, raw: bytes) -> bytes:
    """Send *raw* and read until the server closes the connection (a timeout fails the test)."""
    with socket.create_connection(("127.0.0.1", port), timeout=TIMEOUT_S) as connection:
        connection.sendall(raw)
        chunks = []
        while chunk := connection.recv(65536):
            chunks.append(chunk)
    return b"".join(chunks)


def _request(path: str, *headers: str, version: str = "HTTP/1.1", connection: str = "keep-alive") -> bytes:
    lines = [f"GET {path} {version}", "Host: 127.0.0.1", f"Connection: {connection}", *headers]
    return ("\r\n".join(lines) + "\r\n\r\n").encode("ascii")


def _parse(response: bytes) -> tuple[bytes, dict[str, str], bytes]:
    """``(status line, headers, everything after the header block)``."""
    head, separator, rest = response.partition(b"\r\n\r\n")
    assert separator, response[:200]
    status, *lines = head.split(b"\r\n")
    headers = {}
    for line in lines:
        name, _, value = line.decode("latin-1").partition(":")
        headers[name.strip().lower()] = value.strip()
    return status, headers, rest


class Http10Connection(http.client.HTTPConnection):
    """http.client sending HTTP/1.0 requests (its own version attributes)."""

    _http_vsn = 10
    _http_vsn_str = "HTTP/1.0"


def _etag(port: int, path: str) -> str:
    return _parse(_exchange(port, _request(path)))[1]["etag"]


def _sockets() -> int:
    """Open socket descriptors of this process (other descriptors belong to other tests' machinery)."""
    count = 0
    for name in os.listdir("/dev/fd"):
        try:
            count += stat.S_ISSOCK(os.fstat(int(name)).st_mode)
        except OSError:
            pass
    return count


def _new_threads(before: set[int | None]) -> list[threading.Thread]:
    return [thread for thread in threading.enumerate() if thread.ident not in before]


def _settled(read, expected: int) -> int:
    """*read()* once it equals *expected* or after a short wait (threads and sockets close asynchronously)."""
    deadline = time.monotonic() + TIMEOUT_S
    while (value := read()) != expected and time.monotonic() < deadline:
        time.sleep(0.05)
    return value


# ---------------------------------------------------------------------------
# Framing, closure, keep-alive and 304
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path, body", [(HINTS, HINTS_BODY), (SCRIPT, SCRIPT_BODY), (CONFIG, None)])
def test_a_revalidated_response_is_http11_framed_by_its_length_and_closed(tmp_path, path, body):
    """A keep-alive client gets "HTTP/1.1 200", Connection: close, a Content-Length equal to the body, the
    exact body, then the end of the connection (_exchange reads to EOF; a kept-open socket times out)."""
    with _serve(tmp_path) as port:
        status, headers, rest = _parse(_exchange(port, _request(path)))
        assert status == STATUS_11_OK and headers["connection"] == "close"
        assert int(headers["content-length"]) == len(rest) and headers["etag"].startswith('W/"')
        if body is not None:
            assert rest == body
        else:
            assert rest == canonical_json(_config(tmp_path).client_document())


@pytest.mark.parametrize("path", [HINTS, SCRIPT, CONFIG])
def test_a_304_has_no_body_and_closes(tmp_path, path):
    """Not modified: "HTTP/1.1 304", Connection: close, no Content-Length, not one byte after the headers.
    Control: another tag is answered 200 with the body."""
    with _serve(tmp_path) as port:
        tag = _etag(port, path)
        status, headers, rest = _parse(_exchange(port, _request(path, f"If-None-Match: {tag}")))
        assert (status, rest, headers["connection"]) == (STATUS_11_NOT_MODIFIED, b"", "close")
        assert "content-length" not in headers and headers["etag"] == tag
        status, _, rest = _parse(_exchange(port, _request(path, 'If-None-Match: W/"older"')))
        assert status == STATUS_11_OK and rest


def test_a_keep_alive_client_gets_one_response_per_connection(tmp_path):
    """Two pipelined requests on one keep-alive connection: one response, then the close; the client
    must reconnect. http.client does so by itself: the same connection object makes both requests."""
    with _serve(tmp_path) as port:
        response = _exchange(port, _request(HINTS) + _request(CONFIG))
        assert response.count(b"HTTP/1.") == 1
        status, headers, rest = _parse(response)
        assert status == STATUS_11_OK and rest == HINTS_BODY
        client = http.client.HTTPConnection("127.0.0.1", port, timeout=TIMEOUT_S)
        try:
            for path in (HINTS, CONFIG, HINTS):
                client.request("GET", path)
                answer = client.getresponse()
                assert answer.status == 200 and answer.version == 11 and answer.will_close
                assert answer.read()
        finally:
            client.close()


# ---------------------------------------------------------------------------
# What stays HTTP/1.0: pages, the poll, errors, the event stream
# ---------------------------------------------------------------------------


def test_pages_the_livereload_poll_and_errors_stay_http10(tmp_path):
    """Only the ETag-validated responses changed: a page, the poll fallback (with X-Manual-Config), a
    missing file, an unknown route and an unhandled method answer HTTP/1.0 and close as before."""
    with _serve(tmp_path) as port:
        status, headers, rest = _parse(_exchange(port, _request(PAGE)))
        assert status == b"HTTP/1.0 200 OK" and b"<p>x</p>" in rest and "connection" not in headers
        status, headers, _ = _parse(_exchange(port, _request(f"/__livereload?path={PAGE}")))
        assert status == b"HTTP/1.0 200 OK" and headers["x-manual-config"] == _config(tmp_path).client_fingerprint()
        assert _parse(_exchange(port, _request(f"/{LANG}/absent.json")))[0].startswith(b"HTTP/1.0 404")
        assert _parse(_exchange(port, _request("/api/unknown")))[0].startswith(b"HTTP/1.0 404")
        raw = b"POST /api/get_config HTTP/1.1\r\nHost: 127.0.0.1\r\nContent-Length: 0\r\n\r\n"
        assert _parse(_exchange(port, raw))[0].startswith(b"HTTP/1.0 501")


def test_the_event_stream_stays_http10_and_open_beside_revalidated_requests(tmp_path):
    """DOM mode: the SSE stream answers HTTP/1.0 and stays open while other connections get their
    HTTP/1.1 200 and 304; then the browser closes it. Control: a revalidated response does close."""
    with _serve(tmp_path, dom=True) as port:
        stream = socket.create_connection(("127.0.0.1", port), timeout=TIMEOUT_S)
        try:
            stream.sendall(_request(f"{EVENTS_PATH}?lang={LANG}"))
            received = b""
            while b"\r\n\r\n" not in received:
                received += stream.recv(65536)
            status, headers, _ = _parse(received)
            assert status == b"HTTP/1.0 200 OK" and headers["content-type"].startswith("text/event-stream")
            tag = _etag(port, HINTS)
            assert _parse(_exchange(port, _request(HINTS, f"If-None-Match: {tag}")))[0] == STATUS_11_NOT_MODIFIED
            assert _parse(_exchange(port, _request(CONFIG)))[0] == STATUS_11_OK
            stream.settimeout(SETTLE_S)
            try:
                while stream.recv(65536):       # the preamble and any event; never the end of the stream
                    pass
                pytest.fail("the event stream was closed")
            except TimeoutError:
                pass
        finally:
            stream.close()


# ---------------------------------------------------------------------------
# Clients: HTTP/1.0, concurrent, interrupted
# ---------------------------------------------------------------------------


def test_an_http10_client_is_answered(tmp_path):
    """An HTTP/1.0 request (raw, and http.client speaking HTTP/1.0) gets the body, the 304 and the close."""
    with _serve(tmp_path) as port:
        status, headers, rest = _parse(_exchange(port, _request(HINTS, version="HTTP/1.0", connection="close")))
        assert (status, rest, headers["connection"]) == (STATUS_11_OK, HINTS_BODY, "close")
        client = Http10Connection("127.0.0.1", port, timeout=TIMEOUT_S)
        try:
            client.request("GET", HINTS)
            answer = client.getresponse()
            assert (answer.status, answer.read()) == (200, HINTS_BODY)
            client.request("GET", HINTS, headers={"If-None-Match": answer.getheader("ETag") or ""})
            answer = client.getresponse()
            assert (answer.status, answer.read()) == (304, b"")
        finally:
            client.close()


def test_concurrent_clients_each_get_their_own_answer(tmp_path):
    """Thirty-two clients at once (tabs), mixing 200 and 304 on the resource and the endpoint."""
    with _serve(tmp_path) as port:
        tags = {path: _etag(port, path) for path in (HINTS, CONFIG)}

        def one(index):
            path = (HINTS, CONFIG)[index % 2]
            conditional = (f"If-None-Match: {tags[path]}",) if index % 3 == 0 else ()
            status, headers, rest = _parse(_exchange(port, _request(path, *conditional)))
            expected = STATUS_11_NOT_MODIFIED if conditional else STATUS_11_OK
            return status == expected and headers["connection"] == "close" and (bool(rest) != bool(conditional))

        with ThreadPoolExecutor(max_workers=CLIENTS) as pool:
            assert all(pool.map(one, range(CLIENTS * 2)))


def _interrupt(port: int, kind: str) -> None:
    with socket.create_connection(("127.0.0.1", port), timeout=TIMEOUT_S) as connection:
        if kind == "half a request":
            connection.sendall(b"GET /vi/reading_hints.json HTTP/1.1\r\nHost: 1")
        elif kind == "request, then gone":
            connection.sendall(_request(LARGE))
        elif kind == "gone mid-body":
            connection.sendall(_request(LARGE))
            connection.recv(4096)
        connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, b"\x01\x00\x00\x00\x00\x00\x00\x00")


@pytest.mark.parametrize("kind", ["half a request", "request, then gone", "gone mid-body"])
def test_an_interrupted_connection_leaves_the_server_serving(tmp_path, kind):
    """A client that stops mid-request, leaves after sending, or resets the connection mid-body (the
    server's write fails): the server keeps answering every later request."""
    with _serve(tmp_path) as port:
        for _ in range(5):
            _interrupt(port, kind)
        time.sleep(SETTLE_S)
        status, _, rest = _parse(_exchange(port, _request(HINTS)))
        assert (status, rest) == (STATUS_11_OK, HINTS_BODY)


def test_sockets_threads_and_descriptors_are_released(tmp_path):
    """After a burst of 200, 304, interrupted and HTTP/1.0 requests, the process holds the sockets it
    held after a warm-up and no thread beyond the server's own (its loop and at most its pool); after the
    server stops, the sockets it held before it started and none of the threads it started. Sockets are
    counted by descriptor type and threads by identity, so other tests' machinery does not count."""
    sockets_before = _sockets()
    threads_before = {thread.ident for thread in threading.enumerate()}
    with _serve(tmp_path) as port:
        for path in (HINTS, CONFIG, PAGE):          # warm-up: the pool starts its workers
            _exchange(port, _request(path))
        for _ in range(WORKERS):
            _exchange(port, _request(HINTS))
        warm_sockets = _settled(_sockets, sockets_before + 1)        # the listening socket
        tag = _etag(port, HINTS)
        for index in range(60):
            path = (HINTS, CONFIG, PAGE, SCRIPT)[index % 4]
            _exchange(port, _request(path, *((f"If-None-Match: {tag}",) if index % 5 == 0 else ())))
            _exchange(port, _request(path, version="HTTP/1.0", connection="close"))
            if index % 10 == 0:
                _interrupt(port, "gone mid-body")
        assert warm_sockets == sockets_before + 1
        assert _settled(_sockets, warm_sockets) == warm_sockets
        assert len(_new_threads(threads_before)) <= WORKERS + 1      # the pool and serve_forever
    assert _settled(_sockets, sockets_before) == sockets_before
    assert _settled(lambda: len(_new_threads(threads_before)), 0) == 0
