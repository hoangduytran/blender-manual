"""Independent checks of actual HTTP serving and Find generation boundaries."""

from contextlib import contextmanager
from hashlib import sha256
from html import unescape
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier, Event, Thread
from time import monotonic, sleep
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest


_TOOLS = str(Path(__file__).resolve().parents[2] / "tools")
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)

from common.constants import SEARCH_INDEX_FILENAME  # noqa: E402
from common.semantic_identity import message_key  # noqa: E402
from search.index_builder import _strip_tones, write_index  # noqa: E402
from search.resident_index import ResidentIndex  # noqa: E402
from search.searchable_record import SearchableRecord  # noqa: E402
from livehtml.browser_http import SCRIPT_PATH, DomStreams  # noqa: E402
from serve_docs import DocsHandler, ThreadedHTTPServer  # noqa: E402
from livehtml.serving import GENERATION_HEADER, ServingState  # noqa: E402
from resources.prepared_tree import lock  # noqa: E402


class Client:
    def __init__(self, port):
        self.connection = HTTPConnection("127.0.0.1", port, timeout=8)

    def get(self, path):
        self.connection.request("GET", path)
        response = self.connection.getresponse()
        return response.status, response.getheader(GENERATION_HEADER), response.read()

    def close(self):
        self.connection.close()


def search_url(lang, query, **options):
    return "/api/search?" + urlencode({"lang": lang, "q": query, "regex": 1, **options})


def sse_events(body):
    events = [
        json.loads(line[6:]) for line in body.splitlines() if line.startswith(b"data: ")
    ]
    assert events and events[-1].get("done") is True
    assert not any("error" in event for event in events)
    return events


def html(text, section="primitive"):
    return f'<!doctype html><html><body><section id="{section}"><p>{text}</p></section></body></html>'.encode()


def record(identity, text, language, document="shapes", section="primitive"):
    return SearchableRecord(
        identity,
        text,
        _strip_tones(identity),
        _strip_tones(text),
        [(f"manual/{document}.rst", 3)],
        [f"/{language}/{document}.html"],
        [section],
        msgctxt=None,
        semantic_key=message_key(identity),
    )


def delta(identity, before, after, *docs):
    return [
        {
            "identity": message_key(identity),
            "before": before,
            "after": after,
            "documents": list(docs),
        }
    ]


def stage(root, lang, doc, body):
    part = root / ".doctrees" / lang / ".prewarmed-environment-seam" / doc / "page"
    part.parent.mkdir(parents=True, exist_ok=True)
    part.write_bytes(body)
    return str(part)


@contextmanager
def server(tmp_path, fixture, *, dom=False):
    outputs = {}
    for lang, records in fixture.items():
        output = tmp_path / lang
        output.mkdir()
        outputs[lang] = output
        for entry in records:
            relative = entry.html_pages[0][len(lang) + 2 :]
            page = output / relative
            page.parent.mkdir(parents=True, exist_ok=True)
            page.write_bytes(html(entry.msgstr, entry.section_keys[0]))
        write_index(records, output / SEARCH_INDEX_FILENAME)
    state = ServingState(tmp_path, outputs, dom=dom)
    handler = type(
        "TestHandler",
        (DocsHandler,),
        {
            "build_dir": str(tmp_path),
            "lang_dirs": {code: str(path) for code, path in outputs.items()},
            "available_langs": list(outputs),
            "quiet": True,
            "serving": state,
        },
    )
    listener = ThreadedHTTPServer(("127.0.0.1", 0), handler, max_workers=6)
    if dom:
        listener.dom_streams = DomStreams(state)
        listener.dom_script = (Path(_TOOLS) / "live_dom.js").read_bytes()
        listener.dom_worker = (Path(_TOOLS) / "live_dom_worker.js").read_bytes()
    worker = Thread(
        target=listener.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    worker.start()
    client = Client(listener.server_port)
    try:
        yield state, client, listener.server_port
    finally:
        client.close()
        listener.shutdown()
        worker.join(4)
        listener.server_close()
        state.close()


def find(client, lang, text):
    response, token, body = client.get(search_url(lang, text, field="msgid"))
    assert response == 200
    rows = sse_events(body)
    assert rows and {row["generation"] for row in rows} == {token}
    return token, [hit for row in rows for hit in row.get("hits", [])]


def page(client, path, text):
    status, token, body = client.get(path)
    assert status == 200 and body.count(f"<p>{text}</p>".encode()) == 1
    return token


def test_find_stream_pins_old_view_while_page_and_find_switch_together(
    tmp_path, monkeypatch
):
    old, new = "Nội dung cũ.", "Nội dung mới."
    docs = {"vi": [record("Visible message.", old, "vi")]}
    entered, released = Event(), Event()
    ordinary_search = ResidentIndex.search

    def block_old_stream(index, request):
        if request.field.value == "msgid" and request.case_sensitive:
            entered.set()
            assert released.wait(5)
        yield from ordinary_search(index, request)

    monkeypatch.setattr(ResidentIndex, "search", block_old_stream)
    with server(tmp_path, docs) as (state, client, port):
        original = page(client, "/vi/shapes.html", old)
        arrived = {}

        def pinned_request():
            other = Client(port)
            try:
                arrived["response"] = other.get(
                    search_url("vi", "Visible message.", field="msgid", cs=1)
                )
            except Exception as error:
                arrived["exception"] = error
            finally:
                other.close()

        thread = Thread(target=pinned_request, daemon=True)
        thread.start()
        try:
            assert entered.wait(5)
            key = ("epoch", 1)
            state.prepare("vi", key, delta("Visible message.", old, new, "shapes"))
            assert page(client, "/vi/shapes.html", old) == original
            old_find, old_hits = find(client, "vi", "Visible message.")
            assert old_find == original and [item["msgstr"] for item in old_hits] == [
                old
            ]
            after = state.commit(
                "vi", key, {"shapes": stage(tmp_path, "vi", "shapes", html(new))}
            )
            assert after != original
            assert (tmp_path / "vi/shapes.html").read_bytes() == html(old)
            assert page(client, "/vi/shapes.html", new) == after
            new_find, new_hits = find(client, "vi", "Visible message.")
            assert new_find == after and [item["msgstr"] for item in new_hits] == [new]
            assert parse_qs(urlsplit(new_hits[0]["fragment_url"]).query)[
                "generation"
            ] == [after]
        finally:
            released.set()
            thread.join(6)
        assert "exception" not in arrived, arrived
        status, generation, body = arrived["response"]
        old_stream = sse_events(body)
        assert status == 200 and generation == original
        assert {frame["generation"] for frame in old_stream} == {original}
        assert [
            hit["msgstr"] for frame in old_stream for hit in frame.get("hits", ())
        ] == [old]
        gone, _, refresh = client.get(f"/vi/shapes.html?generation={original}")
        assert (
            gone == 409
            and b"Refresh Find results" in refresh
            and b'href="/vi/?' in refresh
        )
        expired, _, body = client.get(search_url(
            "vi", "Visible message.", regex=0, cs=1, ww=1, limit=17, field="msgid", generation=original,
        ))
        assert expired == 409
        href = unescape(body.decode().split('href="', 1)[1].split('"', 1)[0])
        restored = parse_qs(urlsplit(href).query)
        assert restored["ls-q"] == ["Visible message."]
        assert parse_qs(restored["ls-options"][0]) == {
            "regex": ["0"], "cs": ["1"], "ww": ["1"], "field": ["msgid"], "limit": ["17"],
        }


@pytest.mark.parametrize(
    "step",
    [
        "before-find",
        "before-html",
        "missing-page",
        "stale-commit",
        "missing-anchor",
        "stale-digest",
    ],
)
def test_failed_preparation_never_exposes_a_new_revision(tmp_path, step):
    old, new = "Cũ.", "Đã đổi."
    docs = {"vi": [record("Visible message.", old, "vi")]}
    with server(tmp_path, docs) as (state, client, _port):
        initial = page(client, "/vi/shapes.html", old)
        operation = ("epoch", 8)
        if step == "before-find":
            with pytest.raises(ValueError):
                state.prepare(
                    "vi",
                    operation,
                    delta("Visible message.", "Wrong baseline", new, "shapes"),
                )
        else:
            state.prepare(
                "vi", operation, delta("Visible message.", old, new, "shapes")
            )
            if step == "missing-page":
                missing = stage(tmp_path, "vi", "shapes", html(new))
                Path(missing).unlink()
                with pytest.raises(FileNotFoundError):
                    state.commit("vi", operation, {"shapes": missing})
            elif step == "stale-commit":
                state.prepare(
                    "vi",
                    ("epoch", 9),
                    delta("Visible message.", old, "Mới hơn.", "shapes"),
                )
                with pytest.raises(ValueError):
                    state.commit(
                        "vi",
                        operation,
                        {"shapes": stage(tmp_path, "vi", "shapes", html(new))},
                    )
            elif step == "missing-anchor":
                staged = stage(tmp_path, "vi", "shapes", html(new, "different-anchor"))
                with pytest.raises(ValueError, match="anchor"):
                    state.commit("vi", operation, {"shapes": staged})
            elif step == "stale-digest":
                staged = stage(tmp_path, "vi", "shapes", html(new))
                with pytest.raises(ValueError, match="renderer proof"):
                    state.commit(
                        "vi",
                        operation,
                        {"shapes": staged},
                        {"shapes": sha256(html(old)).hexdigest()},
                    )
        assert page(client, "/vi/shapes.html", old) == initial
        token, hits = find(client, "vi", "Visible message.")
        assert token == initial and [item["msgstr"] for item in hits] == [old]


def test_failed_durable_completion_keeps_complete_overlay_until_native_recovery(
    tmp_path,
):
    old, new = "Cũ.", "Đã đổi."
    docs = {
        "vi": [
            record("Visible message.", old, "vi"),
            record("Other message.", old, "vi", "other"),
        ]
    }
    with server(tmp_path, docs) as (state, client, _port):
        key = ("epoch", 1)
        state.prepare(
            "vi",
            key,
            delta("Visible message.", old, new, "shapes")
            + delta("Other message.", old, new, "other"),
        )
        active = state.commit(
            "vi",
            key,
            {
                "shapes": stage(tmp_path, "vi", "shapes", html(new)),
                "other": stage(tmp_path, "vi", "other", html(new)),
            },
        )
        (tmp_path / "vi/shapes.html").write_bytes(html(new))
        assert (tmp_path / "vi/other.html").read_bytes() == html(old)
        assert (
            page(client, "/vi/shapes.html", new)
            == page(client, "/vi/other.html", new)
            == active
        )
        assert find(client, "vi", "message.")[0] == active
        with pytest.raises(ValueError):
            state.settle("vi", ("epoch", 0))
        state.native_begin("vi")
        (tmp_path / "vi/other.html").write_bytes(html(new))
        write_index(
            [
                record("Visible message.", new, "vi"),
                record("Other message.", new, "vi", "other"),
            ],
            tmp_path / "vi" / SEARCH_INDEX_FILENAME,
        )
        assert page(client, "/vi/other.html", new) == active
        committed = state.native_commit("vi")
        assert (
            committed != active
            and page(client, "/vi/other.html", new)
            == find(client, "vi", "message.")[0]
            == committed
        )
        assert client.get(f"/vi/shapes.html?generation={active}")[0] == 409


def test_native_replace_retires_html_route_and_find_hit_together(tmp_path):
    prior = record("Old route text.", "Đường dẫn cũ.", "vi", "old", "old-anchor")
    upcoming = record("New route text.", "Đường dẫn mới.", "vi", "new", "new-anchor")
    separate = record("Separate page.", "Trang phụ.", "vi", "separate")
    changed = record("Separate page.", "Trang khác.", "vi", "separate")
    with server(
        tmp_path,
        {"vi": [prior, separate], "fr": [record("French text.", "Texte français.", "fr")]},
    ) as (state, client, _port):
        key = ("epoch", 1)
        separate_html = tmp_path / "vi/separate.html"
        body = html(changed.msgstr)
        state.prepare("vi", key, delta(separate.msgid, separate.msgstr, changed.msgstr, "separate"))
        state.commit("vi", key, {"separate": stage(tmp_path, "vi", "separate", body)})
        keep_token = state.page_token("vi", separate_html)
        separate_html.write_bytes(body)
        state.settle("vi", key)
        initial = page(client, "/vi/old.html", prior.msgstr)
        french = page(client, "/fr/shapes.html", "Texte français.")
        state.native_begin("vi")
        (tmp_path / "vi/old.html").unlink()
        (tmp_path / "vi/new.html").write_bytes(html(upcoming.msgstr, "new-anchor"))
        write_index([upcoming, changed], tmp_path / "vi" / SEARCH_INDEX_FILENAME)
        assert page(client, "/vi/old.html", prior.msgstr) == initial
        assert find(client, "vi", "New route text.") == (initial, [])
        assert client.get("/vi/new.html")[0] == 404
        now = state.native_commit("vi")
        status, retired, _body = client.get("/vi/old.html")
        assert status == 404 and retired == now
        assert find(client, "vi", "Old route text.") == (now, [])
        assert page(client, "/vi/new.html", upcoming.msgstr) == now
        new_index, rows = find(client, "vi", "New route text.")
        assert new_index == now and rows[0]["section_key"] == "#new-anchor"
        assert page(client, "/fr/shapes.html", "Texte français.") == french
        assert page(client, "/vi/separate.html", changed.msgstr) == now
        assert state.page_token("vi", separate_html) == keep_token


def test_concurrent_language_generations_and_another_root_are_independent(tmp_path):
    one, two = tmp_path / "one", tmp_path / "two"
    one.mkdir()
    two.mkdir()
    both = {
        "vi": [record("Language message.", "Tiếng Việt cũ.", "vi")],
        "fr": [record("Language message.", "Ancien français.", "fr")],
    }
    alone = {"vi": [record("Language message.", "Văn bản tại thư mục thứ hai.", "vi")]}
    with (
        server(one, both) as (state, client, _port),
        server(two, alone) as (isolated, other, _other_port),
    ):
        barrier = Barrier(3)
        initial = {code: find(client, code, "Language message.")[0] for code in both}
        retained = find(other, "vi", "Language message.")[0]
        updates = {"vi": "Tiếng Việt mới.", "fr": "Nouveau français."}
        committed, errors = {}, []

        def update(code, key):
            try:
                state.prepare(
                    code,
                    key,
                    delta(
                        "Language message.",
                        both[code][0].msgstr,
                        updates[code],
                        "shapes",
                    ),
                )
                staged = stage(one, code, "shapes", html(updates[code]))
                barrier.wait(5)
                committed[code] = state.commit(code, key, {"shapes": staged})
            except Exception as error:
                errors.append(error)

        workers = [
            Thread(target=update, args=(code, ("epoch-" + code, 1)), daemon=True)
            for code in both
        ]
        for worker in workers:
            worker.start()
        barrier.wait(5)
        for worker in workers:
            worker.join(6)
        assert not errors, errors
        assert len(set((*initial.values(), *committed.values(), retained))) == 5
        for code, value in updates.items():
            token, hits = find(client, code, "Language message.")
            assert (
                token == committed[code] == page(client, f"/{code}/shapes.html", value)
            )
            assert [hit["msgstr"] for hit in hits] == [value]
        assert page(other, "/vi/shapes.html", alone["vi"][0].msgstr) == retained
        assert other.get(f"/vi/shapes.html?generation={committed['vi']}")[0] == 409
        assert isolated.search_view("vi").revision == retained


def test_cancelled_http_search_does_not_block_next_coherent_revision(
    tmp_path, monkeypatch
):
    old, new = "Cũ.", "Mới."
    records = {"vi": [record("Language message.", old, "vi")]}
    entered, released, finished = Event(), Event(), Event()
    normal = ResidentIndex.search

    def blocked(index, request):
        if request.case_sensitive:
            entered.set()
            try:
                assert released.wait(5)
                yield from normal(index, request)
            finally:
                finished.set()
        else:
            yield from normal(index, request)

    monkeypatch.setattr(ResidentIndex, "search", blocked)
    with server(tmp_path, records) as (state, client, port):
        stalled = Client(port)
        try:
            stalled.connection.request(
                "GET", search_url("vi", "Language message.", field="msgid", cs=1)
            )
            response = stalled.connection.getresponse()
            assert response.status == 200 and response.getheader(
                GENERATION_HEADER
            ) == page(client, "/vi/shapes.html", old)
            assert entered.wait(5)
            response.close()
            stalled.close()
            key = ("epoch", 1)
            state.prepare("vi", key, delta("Language message.", old, new, "shapes"))
            committed = state.commit(
                "vi", key, {"shapes": stage(tmp_path, "vi", "shapes", html(new))}
            )
            assert (
                find(client, "vi", "Language message.")[0]
                == page(client, "/vi/shapes.html", new)
                == committed
            )
        finally:
            stalled.close()
            released.set()
        assert finished.wait(5)



@pytest.mark.skipif(not hasattr(signal, "SIGHUP"), reason="Requires the managed Unix listener")
def test_listener_preserves_view_on_reload_and_closes_when_watcher_dies(tmp_path):
    output = tmp_path / "en"
    output.mkdir()
    (output / "shapes.html").write_bytes(html("Resident page."))
    write_index([record("Resident page.", "", "en")], output / SEARCH_INDEX_FILENAME)
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]

    owner_script = """
import os, subprocess, sys
pid = subprocess.Popen([*sys.argv[1:], '--serving-owner', str(os.getpid())],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).pid
print(pid, flush=True)
os.waitpid(pid, 0)
"""
    with TemporaryDirectory(prefix="view-test-", dir="/tmp") as private:
        endpoint = str(Path(private) / "control")
        owner = subprocess.Popen(
            [sys.executable, "-c", owner_script, sys.executable, str(Path(_TOOLS) / "serve_docs.py"),
             "--build-dir", str(tmp_path), "--langs", "en", "--port", str(port),
             "--stage6-external-watch", "--no-search-html-rebuild", "--serving-socket", endpoint],
            stdout=subprocess.PIPE, text=True,
        )
        server_pid = None
        client = Client(port)
        try:
            server_pid = int(owner.stdout.readline())
            deadline = monotonic() + 10
            while not Path(endpoint).is_socket():
                assert owner.poll() is None and monotonic() < deadline
                sleep(0.02)
            original = page(client, "/en/shapes.html", "Resident page.")
            # CP8 C5c: live DOM updates are part of synchronized serving, with no switch of their own.
            status, _, script = client.get(SCRIPT_PATH)
            assert status == 200 and script
            os.kill(server_pid, signal.SIGHUP)
            assert page(client, f"/en/shapes.html?generation={original}", "Resident page.") == original
            assert find(client, "en", "Resident page.")[0] == original
            owner.kill()
            owner.wait(timeout=5)
            deadline = monotonic() + 5
            while Path(endpoint).exists():
                try:
                    status, _, _ = client.get("/en/shapes.html")
                except OSError:
                    client.close()
                    break
                assert status == 503
                assert monotonic() < deadline
                sleep(0.01)
            with pytest.raises(OSError):
                client.get("/en/shapes.html")
        finally:
            client.close()
            if owner.poll() is None:
                owner.kill()
                owner.wait(timeout=5)
            if server_pid is not None and Path(endpoint).exists():
                try:
                    os.kill(server_pid, signal.SIGTERM)
                except ProcessLookupError:
                    pass
            owner.stdout.close()



@pytest.mark.parametrize("render_proof", [False, True])
def test_native_writer_fences_restart_after_watcher_death(tmp_path, render_proof):
    lease = tmp_path / "session.lock"
    ready = tmp_path / "ready"
    release = tmp_path / "release"
    writer = """
from pathlib import Path
import sys, time
ready, release = map(Path, sys.argv[1:])
ready.touch()
deadline = time.monotonic() + 10
while not release.exists() and time.monotonic() < deadline:
    time.sleep(0.01)
"""
    coordinator = """
import os, sys
from pathlib import Path
import launcher
from resources.prepared_tree import lock
from translations.render_acknowledgement import RENDER_PROOF_ENV
lease, ready, release, writer, render_proof = sys.argv[1:]
env = dict(os.environ)
if render_proof == 'True':
    env[RENDER_PROOF_ENV] = 'test-proof'
with lock(Path(lease), nonblocking=True) as descriptor:
    launcher.run([sys.executable, '-c', writer, ready, release], env, pass_fds=(descriptor,))
"""
    environment = dict(os.environ)
    environment["PYTHONPATH"] = _TOOLS + os.pathsep + environment.get("PYTHONPATH", "")
    owner = subprocess.Popen(
        [sys.executable, "-c", coordinator, str(lease), str(ready), str(release), writer, str(render_proof)],
        env=environment,
    )
    try:
        deadline = monotonic() + 10
        while not ready.exists():
            assert owner.poll() is None and monotonic() < deadline
            sleep(0.01)
        owner.kill()
        owner.wait(timeout=5)
        with pytest.raises(RuntimeError, match="session is active"), lock(lease, nonblocking=True):
            pytest.fail("The native writer lost the session fence")
        release.touch()
        deadline = monotonic() + 5
        while True:
            try:
                with lock(lease, nonblocking=True):
                    break
            except RuntimeError:
                assert monotonic() < deadline
                sleep(0.01)
    finally:
        release.touch(exist_ok=True)
        if owner.poll() is None:
            owner.terminate()
            owner.wait(timeout=5)


def test_dom_events_use_the_published_html_find_generation_and_compose_bursts(tmp_path):
    identity, old = "A native paragraph.", "Bản dịch cũ."
    fixture = {
        "vi": [record(identity, old, "vi"), record("Other", "Khác", "vi", "other")],
        "fr": [record(identity, "Traduction", "fr")],
    }
    language, route = "vi", "/vi/shapes.html"
    with server(tmp_path, fixture, dom=True) as (state, http, port):
        first = state.search_view(language).revision
        french = state.search_view("fr").revision
        path = tmp_path / language / "shapes.html"
        events = HTTPConnection("127.0.0.1", port, timeout=3)
        shared = HTTPConnection("127.0.0.1", port, timeout=3)
        try:
            events.request("GET", "/__manual_dom_events?" + urlencode({
                "lang": language, "generation": first,
            }))
            stream = events.getresponse()
            assert stream.status == 200
            assert stream.readline().startswith(b"retry:")
            assert stream.readline() == b": connected\n"
            assert stream.readline() == b"\n"

            shared.request("GET", "/__manual_dom_events?lang=*")
            multiplexed = shared.getresponse()
            assert multiplexed.status == 200
            for _ in range(3):
                multiplexed.readline()

            def snapshots():
                assert multiplexed.readline() == b"event: generations\n"
                payload = json.loads(multiplexed.readline()[6:])
                assert multiplexed.readline() == b"\n"
                return payload["generations"]

            assert snapshots() == {"vi": first, "fr": french}

            def publish(sequence, before, after):
                body = html(after)
                key = ("epoch", sequence)
                state.prepare(language, key, delta(identity, before, after, "shapes"))
                fragment = f"<p>{after}</p>"
                generation = state.commit(
                    language, key, {"shapes": stage(tmp_path, language, "shapes", body)},
                    {"shapes": sha256(body).hexdigest()},
                    {"shapes": {"count": 1, "patches": [
                        {"ordinal": 0, "before": before, "html": fragment,
                         "offset": body.index(fragment.encode())},
                    ]}},
                )
                assert stream.readline() == f"id: {generation}\n".encode()
                assert stream.readline() == b"event: generation\n"
                assert json.loads(stream.readline()[6:]) == {"generation": generation}
                assert stream.readline() == b"\n"
                assert snapshots() == {"vi": generation, "fr": french}
                path.write_bytes(body)
                state.settle(language, key)
                return generation

            resource_baseline = state.resource_versions([language])
            middle = publish(1, old, "Bản chuyển tiếp.")
            latest = publish(2, "Bản chuyển tiếp.", "Bản dịch mới.")

            def fetch(source, target, page=route):
                status, token, body = http.get("/__manual_dom_fragment?" + urlencode({
                    "lang": language, "route": page, "from": source, "to": target,
                }))
                return status, token, json.loads(body)

            assert fetch(first, middle) == (409, latest, {"generation": latest})
            assert fetch(first, latest) == (
                200, latest, {"from": first, "to": latest, "route": route, "count": 1,
                              "patches": [{"ordinal": 0, "before": old, "html": "<p>Bản dịch mới.</p>"}]},
            )
            assert fetch(first, latest, "/vi/other.html")[2]["patches"] == []
            assert state.search_view("fr").revision == french
            assert http.get(route)[1] == latest
            response, token, body = http.get(search_url(language, "dịch m[ớo]i", generation=latest))
            assert response == 200 and token == latest
            assert sse_events(body)[0]["hits"][0]["msgstr"] == "Bản dịch mới."
            assert http.get("/__manual_dom.js")[0] == 200

            # Compatible PO edges do not consume a pending resource reset.
            state.resource_commit([language], baseline=resource_baseline)
            reset = state.search_view(language).revision
            assert fetch(latest, reset) == (409, reset, {"generation": reset, "reload": True})
            state.resource_commit([language], baseline=resource_baseline)
            assert state.search_view(language).revision == reset
        finally:
            events.close()
            shared.close()


def test_dom_fragment_proof_uses_native_ordinal_and_exact_staged_bytes():
    from translations.fragments import native_patches, verified_patches

    marker = b'<article role="main" id="furo-main-content">'
    old = b"<p>Old &amp; title.</p>\n"
    new = b"<p>New &amp; title.</p>\n"
    page = b"<p>Header.</p>" + marker + b'<p class="example">Other.</p>' + old * 2 + b"</article>"
    start = page.index(old)
    end = start + len(old)
    table = {"title": [[None, None, "Old & title.", start, end],
                       [None, None, "Old & title.", end, end + len(old)]]}
    proof = native_patches(page, table, table, {"title": ("New & title.", old, new)})
    assert proof["count"] == 3
    assert [item["ordinal"] for item in proof["patches"]] == [1, 2]
    assert [item["before"] for item in proof["patches"]] == ["Old & title."] * 2
    assert verified_patches(proof, page) is None
    assert verified_patches(proof, page.replace(old, new))[1][2] == (
        "Old & title.", new.decode(), "New & title.",
    )



def test_dom_history_is_bounded_and_cannot_cross_a_native_transition():
    from translations.fragments import FragmentHistory, MAX_TRANSITIONS

    history = FragmentHistory()
    for number in range(MAX_TRANSITIONS + 1):
        history.append(str(number), str(number + 1), {})
    assert history.patches("0", str(MAX_TRANSITIONS + 1), "page.html") is None
    assert history.patches("1", str(MAX_TRANSITIONS + 1), "page.html") == {
        "count": None, "patches": [],
    }
    history.append(str(MAX_TRANSITIONS + 1), "native")
    assert history.patches("1", "native", "page.html") is None



def test_dom_endpoints_are_absent_without_opt_in(tmp_path):
    fixture = {"vi": [record("Source", "Translation", "vi")]}
    with server(tmp_path, fixture) as (_, client, _port):
        for path in ("/__manual_dom.js", "/__manual_dom_worker.js",
                     "/__manual_dom_events?lang=vi", "/__manual_dom_fragment?lang=vi"):
            assert client.get(path)[0] == 404
        status, generation, body = client.get("/vi/shapes.html")
        assert status == 200 and generation and b"/__livereload" in body
        assert b"__manual_dom" not in body


def test_the_same_records_write_the_same_bytes(tmp_path):
    """No gzip header timestamp: a rewritten index equals a clean build's byte for byte (run40)."""
    records = [record("Resident page.", "Trang thường trú.", "vi")]
    first, second = tmp_path / "a" / SEARCH_INDEX_FILENAME, tmp_path / "b" / SEARCH_INDEX_FILENAME
    write_index(records, first)
    sleep(1.1)  # gzip header times have a one-second resolution
    write_index(records, second)
    assert first.read_bytes() == second.read_bytes()


# ---------------------------------------------------------------------------
# C4p-2b: generation resources (reading_hints.json) switch with the native HTML
# ---------------------------------------------------------------------------

HINTS = "reading_hints.json"


def resource(port, path, validator=None):
    """``(status, ETag, body)`` of one GET, with ``If-None-Match`` when *validator* is given."""
    connection = HTTPConnection("127.0.0.1", port, timeout=8)
    try:
        connection.request("GET", path, headers={"If-None-Match": validator} if validator else {})
        response = connection.getresponse()
        return response.status, response.getheader("ETag"), response.read()
    finally:
        connection.close()


def publish_hints(output, data):
    """Replace the hints as the render does (``replace_if_changed``: a new inode for new bytes)."""
    from common.durability import OPEN_FILE_MODE, replace_if_changed

    replace_if_changed(output / HINTS, data, mode=OPEN_FILE_MODE)


@pytest.mark.parametrize("protected", [True, False], ids=["fix", "negative-control"])
def test_native_publication_switches_the_reading_hints_with_the_html(tmp_path, monkeypatch, protected):
    """Owner 15:00 R6 / 16:19 item 4: no browser pairs the old HTML with the new hints.

    Between ``native_begin`` and ``native_commit`` the native render has
    already written new pages and new hints; the served view keeps both old,
    the hints with their old ETag (a 304 for the browser that has them). At
    the commit both switch, and the old ETag gets the new document. Fails on
    dc62b87d9, which served the hints from disk. The negative control
    leaves the hints out of the snapshot: the window serves the new hints
    with the old HTML.
    """
    import livehtml.serving as serving

    if not protected:
        monkeypatch.setattr(serving, "GENERATION_RESOURCES", ())
    old, new = "Cũ [Old].", "Mới [New]."
    with server(tmp_path, {"vi": [record("Old.", old, "vi")]}) as (state, client, port):
        output = tmp_path / "vi"
        publish_hints(output, b'{"hints":"old"}\n')
        status, tag, body = resource(port, f"/vi/{HINTS}")
        assert status == 200 and body == b'{"hints":"old"}\n'
        assert resource(port, f"/vi/{HINTS}", tag)[:2] == (304, tag)
        initial = page(client, "/vi/shapes.html", old)
        state.native_begin("vi")
        (output / "shapes.html").write_bytes(html(new))
        publish_hints(output, b'{"hints":"new"}\n')
        assert page(client, "/vi/shapes.html", old) == initial
        during = resource(port, f"/vi/{HINTS}")
        if not protected:
            assert during[2] == b'{"hints":"new"}\n', "the window pairs the old HTML with the new hints"
            return
        assert during == (200, tag, b'{"hints":"old"}\n')
        assert resource(port, f"/vi/{HINTS}", tag)[:2] == (304, tag)
        committed = state.native_commit("vi")
        assert page(client, "/vi/shapes.html", new) == committed
        status, new_tag, body = resource(port, f"/vi/{HINTS}", tag)
        assert (status, body) == (200, b'{"hints":"new"}\n') and new_tag != tag
        assert resource(port, f"/vi/{HINTS}", new_tag)[:2] == (304, new_tag)


def test_unchanged_hints_keep_their_etag_through_a_native_publication(tmp_path):
    """A render that leaves the hints as they were (``replace_if_changed``) costs the browser only 304s."""
    with server(tmp_path, {"vi": [record("Old.", "Cũ.", "vi")]}) as (state, _client, port):
        publish_hints(tmp_path / "vi", b'{"hints":"same"}\n')
        _, tag, _ = resource(port, f"/vi/{HINTS}")
        state.native_begin("vi")
        publish_hints(tmp_path / "vi", b'{"hints":"same"}\n')
        assert resource(port, f"/vi/{HINTS}", tag)[:2] == (304, tag)
        state.native_commit("vi")
        assert resource(port, f"/vi/{HINTS}", tag)[:2] == (304, tag)


def test_hints_absent_from_the_published_view_stay_absent_until_the_commit(tmp_path):
    """Pages published without hints are not paired with hints a native render has just written."""
    with server(tmp_path, {"vi": [record("Old.", "Cũ.", "vi")]}) as (state, _client, port):
        assert resource(port, f"/vi/{HINTS}")[0] == 404
        state.native_begin("vi")
        publish_hints(tmp_path / "vi", b'{"hints":"new"}\n')
        assert resource(port, f"/vi/{HINTS}")[0] == 404
        state.native_commit("vi")
        assert resource(port, f"/vi/{HINTS}")[:3:2] == (200, b'{"hints":"new"}\n')


def test_hints_removed_by_a_native_render_are_served_until_the_commit(tmp_path):
    """A failed render that removed the hints (records changed) leaves the published pair served."""
    with server(tmp_path, {"vi": [record("Old.", "Cũ.", "vi")]}) as (state, _client, port):
        publish_hints(tmp_path / "vi", b'{"hints":"old"}\n')
        state.native_begin("vi")
        (tmp_path / "vi" / HINTS).unlink()
        assert resource(port, f"/vi/{HINTS}")[:3:2] == (200, b'{"hints":"old"}\n')
        state.native_commit("vi")
        assert resource(port, f"/vi/{HINTS}")[0] == 404


def test_a_restarted_server_serves_the_rendered_hints(tmp_path):
    """Restart: a new serving view over the same output has no snapshot and serves the file on disk.

    The render that left it there made it equal to the digest its
    environment records (``repeatable_builder``), so the pair on disk is
    consistent; an abandoned snapshot of the killed process is not used.
    """
    from livehtml.serving import ServingState

    with server(tmp_path, {"vi": [record("Old.", "Cũ.", "vi")]}) as (state, _client, _port):
        publish_hints(tmp_path / "vi", b'{"hints":"old"}\n')
        state.native_begin("vi")
        publish_hints(tmp_path / "vi", b'{"hints":"new"}\n')
        restarted = ServingState(tmp_path, {"vi": tmp_path / "vi"})
        try:
            published = restarted.generation_resource("vi", tmp_path / "vi" / HINTS)
            with published.stream:
                assert published.stream.read() == b'{"hints":"new"}\n'
        finally:
            restarted.close()


def test_only_generation_resources_take_the_published_path(tmp_path):
    """Other files, and paths outside the language, are left to ordinary static serving."""
    with server(tmp_path, {"vi": [record("Old.", "Cũ.", "vi")]}) as (state, _client, port):
        (tmp_path / "vi" / "other.json").write_bytes(b"{}")
        assert state.generation_resource("vi", tmp_path / "vi" / "other.json") is None
        assert state.generation_resource("vi", tmp_path / HINTS) is None
        state.native_begin("vi")
        (tmp_path / "vi" / "other.json").write_bytes(b'{"new":1}')
        assert resource(port, "/vi/other.json")[:3:2] == (200, b'{"new":1}')
        state.native_commit("vi")


def test_a_changing_resource_is_refused_by_the_snapshot(tmp_path):
    from livehtml.serving import _snapshot_resource

    live, copy = tmp_path / HINTS, tmp_path / "copy.json"
    assert _snapshot_resource(live, copy, None) is None
    live.write_bytes(b"{}")

    def copy_while_written(source, destination):
        destination.write_bytes(source.read_bytes())
        source.write_bytes(b'{"changed":1}')

    with pytest.raises(ValueError, match="changed during the native snapshot"):
        _snapshot_resource(live, copy, copy_while_written)


def test_a_linked_resource_is_absent_inside_and_outside_the_native_window(tmp_path):
    """Review-c4p2b N3: one policy for a linked hints file. It is served as absent (404) by the
    steady state and by the snapshot alike, and it does not stop the native publication."""
    with server(tmp_path, {"vi": [record("Old.", "Cũ.", "vi")]}) as (state, client, port):
        target = tmp_path / "elsewhere.json"
        target.write_bytes(b'{"hints":"linked"}\n')
        (tmp_path / "vi" / HINTS).symlink_to(target)
        assert resource(port, f"/vi/{HINTS}")[0] == 404
        state.native_begin("vi")
        (tmp_path / "vi" / "shapes.html").write_bytes(html("Mới."))
        assert resource(port, f"/vi/{HINTS}")[0] == 404
        committed = state.native_commit("vi")
        assert page(client, "/vi/shapes.html", "Mới.") == committed
        assert resource(port, f"/vi/{HINTS}")[0] == 404
