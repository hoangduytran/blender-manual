"""The client configuration (CP8 C4p-1a): one owner, one document, one read-only endpoint.

``MultiLanguageBuildConfig.client_projection`` is the allow-list of values a
browser may see. Its document is served by LiveHTML at ``GET /api/get_config``
(weak ETag of the client fingerprint, 304 on revalidation) and written by
static builds as ``manual_config.json``. ``IS_PILLING_REPEATABLE`` changes that
projection only. Each guard below has a negative control that plants the
prohibited pattern and shows the guard fails.
"""

from __future__ import annotations

import ast
import http.client
import json
import os
import socket
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "tools"))

from common.build_config import (  # type: ignore[import-not-found]  # noqa: E402
    ClientField,
    MultiLanguageBuildConfig,
    ServerConfig,
    diff_snapshots,
    format_diff,
)
from common.utils import canonical_json  # type: ignore[import-not-found]  # noqa: E402
import serve_docs  # type: ignore[import-not-found]  # noqa: E402
LANGS_ON_DISK = ("vi", "fr")
SHA256_HEX_LENGTH = 64
HTTP_METHODS_WITHOUT_HANDLER = ("POST", "PUT", "DELETE", "PATCH", "HEAD")
# Unique strings planted in every server-only field of the canary record.
CANARY = "zqcanary"
CANARY_PORT = 47913


@pytest.fixture()
def project(tmp_path: Path) -> Path:
    """A minimal checkout whose project root and build root carry the canary string."""
    root = (tmp_path / f"repo-{CANARY}").resolve()
    (root / "manual").mkdir(parents=True)
    (root / "manual" / "conf.py").write_text('project = "fake manual"\n', encoding="utf-8")
    for lang in LANGS_ON_DISK:
        lc_messages = root / "locale" / lang / "LC_MESSAGES"
        lc_messages.mkdir(parents=True)
        (lc_messages / "blender_manual.po").write_text("", encoding="utf-8")
    return root


def _config(root: Path, **inputs) -> MultiLanguageBuildConfig:
    """A record with the canary in every server-only path, option and port."""
    server = ServerConfig(host=f"{CANARY}.local", port=CANARY_PORT, autobuild_base_port=CANARY_PORT + 1,
                          extra_serve_opts=(f"--{CANARY}-option",))
    return MultiLanguageBuildConfig.from_inputs(
        root, languages=("en", "vi"), build_root=f"build-{CANARY}", server=server,
        path_for_private_git_livehtml=f"../{CANARY}-private-git", **inputs)


def _contract_problems(config: MultiLanguageBuildConfig) -> list[str]:
    """What breaks the client contract: unlisted keys, server values, a malformed document."""
    problems = []
    projection = config.client_projection()
    if set(projection) != {field.value for field in ClientField}:
        problems.append(f"client projection keys {sorted(projection)} are not exactly ClientField")
    text = canonical_json(config.client_document()).decode("utf-8")
    for planted in (CANARY, str(CANARY_PORT), str(config.project_root), "/"):
        if planted in text:
            problems.append(f"client document discloses {planted!r}")
    if json.loads(text) != {"config": projection, "fingerprint": config.client_fingerprint(), "schema": 1}:
        problems.append("client document is not {config, fingerprint, schema}")
    return problems


# ---------------------------------------------------------------------------
# The projection: an allow-list with no disclosure
# ---------------------------------------------------------------------------


def test_client_document_holds_exactly_the_client_fields_and_no_server_value(project: Path) -> None:
    config = _config(project, pilling_repeatable=True)
    assert _contract_problems(config) == []
    assert config.client_projection() == {
        "available_languages": ["en", "fr", "vi"], "languages": ["en", "vi"], "pilling_repeatable": True}
    assert len(config.client_fingerprint()) == SHA256_HEX_LENGTH


def test_negative_control_a_leaked_or_unlisted_field_is_detected(project: Path) -> None:
    """Planting the project root, or a field ClientField does not list, fails the contract."""

    class Leaky(MultiLanguageBuildConfig):
        __slots__ = ()

        def client_projection(self):
            """The real projection plus the project root under an unlisted key."""
            return {**super().client_projection(), "project_root": str(self.project_root)}

    config = _config(project)
    leaky = Leaky(**{field: getattr(config, field) for field in config.__dataclass_fields__})
    problems = _contract_problems(leaky)
    assert any("not exactly ClientField" in problem for problem in problems)
    assert any(CANARY in problem for problem in problems)


def test_client_document_is_canonical_and_its_fingerprint_names_its_bytes(project: Path) -> None:
    off, on = _config(project), _config(project, pilling_repeatable=True)
    assert canonical_json(off.client_document()) == canonical_json(_config(project).client_document())
    assert off.client_fingerprint() != on.client_fingerprint()
    assert on.client_document()["fingerprint"] == on.client_fingerprint()


def test_a_pilling_toggle_is_reported_in_the_client_projection_only(project: Path) -> None:
    off, on = _config(project), _config(project, pilling_repeatable=True)
    diff = diff_snapshots(off.snapshot(), on.snapshot())
    assert diff.changed == {"client": {"pilling_repeatable": (False, True)}}
    text = format_diff(diff)
    assert "CLIENT:\n    pilling_repeatable: False -> True" in text
    assert "RUNTIME fingerprint: unchanged" in text


def test_the_snapshot_round_trips_with_the_client_projection(project: Path, tmp_path: Path) -> None:
    config = _config(project, pilling_repeatable=True)
    path = config.to_json(tmp_path / "snapshot.json")
    again = MultiLanguageBuildConfig.from_json(path)
    assert again.client_document() == config.client_document()
    assert again.snapshot() == config.snapshot()


# ---------------------------------------------------------------------------
# One owner: only build_config interprets the setting and builds the document
# ---------------------------------------------------------------------------

_OWNER = Path("tools/common/build_config.py")
_NAME_OWNER = Path("tools/common/constants.py")
# CLIENT_CONFIG_FILENAME (C4p-2b): build_config.write_client_document is the one writer of
# manual_config.json, for unmanaged builds and managed renders alike.
_OWNED_NAMES = frozenset({"ENV_PILLING_REPEATABLE", "ClientField", "ClientDocumentKey",
                          "CLIENT_CONFIG_SCHEMA_VERSION", "CLIENT_CONFIG_FILENAME"})


def _owner_violations(sources: dict[Path, str]) -> list[str]:
    """Modules other than build_config (and constants, which names them) that use the owned names."""
    found = []
    for path, source in sources.items():
        if path in (_OWNER, _NAME_OWNER):
            continue
        for node in ast.walk(ast.parse(source)):
            name = node.id if isinstance(node, ast.Name) else getattr(node, "attr", None)
            if isinstance(node, ast.alias):
                name = node.name
            if name in _OWNED_NAMES:
                found.append(f"{path}:{getattr(node, 'lineno', '?')}: {name}")
    return found


def _production_sources() -> dict[Path, str]:
    paths = [REPO_ROOT / "manual" / "conf.py", *sorted((REPO_ROOT / "build_files" / "extensions").glob("*.py")),
             *sorted(path for path in (REPO_ROOT / "tools").rglob("*.py") if "__pycache__" not in path.parts)]
    return {path.relative_to(REPO_ROOT): path.read_text(encoding="utf-8") for path in paths}


def test_build_config_is_the_one_owner_of_the_client_configuration() -> None:
    assert _owner_violations(_production_sources()) == []


@pytest.mark.parametrize("builder", ["html", "latex"])
def test_publishing_the_configuration_writes_manual_config_json_without_sphinx(
        project: Path, builder: str, monkeypatch) -> None:
    """C4p-2b (review C4p-1 S4, auditor R18-1): publishing the configuration publishes the client document.

    ``write_snapshots`` (called by ``launcher.announce``: unmanaged commands,
    the non-verified managed one-shot path and the managed live start; the
    managed paths that skip it are covered in
    ``tests/resources/test_client_configuration_publication.py``) writes each language's
    ``manual_config.json`` with no Sphinx process: Sphinx is made unusable
    here. A setting toggle rewrites only that file; an unchanged one keeps
    its stamp (ETag). Non-HTML builders write none. Only existing outputs
    are written: a language never built (``en`` here) gets no output
    directory (review-c4p2b V1, N4). Fails on dc62b87d9.
    """
    import sphinx.application

    monkeypatch.setattr(sphinx.application, "Sphinx", None)
    def stamps(paths: dict) -> dict:
        return {code: (path.stat().st_ino, path.stat().st_mtime_ns) for code, path in paths.items()}

    history = []
    _config(project, builder=builder).for_language("vi").output_dir.mkdir(parents=True)
    for value in (False, True, True):
        config = _config(project, pilling_repeatable=value, builder=builder)
        snapshots = config.write_snapshots()
        assert all(path.is_file() for path in snapshots)
        assert not config.for_language("en").output_dir.exists(), "a language never built gets no output"
        paths = {"vi": config.for_language("vi").output_dir / "manual_config.json"}
        if builder != "html":
            assert not any(path.exists() for path in paths.values())
            continue
        for path in paths.values():
            assert path.read_bytes() == canonical_json(config.client_document()) + b"\n"
            assert json.loads(path.read_bytes())["config"]["pilling_repeatable"] is value
        history.append(stamps(paths))
    if builder == "html":
        assert history[1] == history[2], "an unchanged document keeps the file and its ETag"


def test_negative_control_a_second_writer_of_manual_config_json_is_detected() -> None:
    planted = {Path("tools/resources/elsewhere.py"):
               "from common.constants import CLIENT_CONFIG_FILENAME\n"
               "from common.durability import durable_json\n"
               "def write(out, document):\n    durable_json(out / CLIENT_CONFIG_FILENAME, document)\n"}
    assert len(_owner_violations(planted)) == 2


def test_negative_control_a_second_reader_of_the_setting_is_detected() -> None:
    planted = {Path("tools/livehtml/elsewhere.py"):
               "from common.constants import ENV_PILLING_REPEATABLE\n"
               "import os\nenabled = os.environ.get(ENV_PILLING_REPEATABLE)\n"}
    assert len(_owner_violations(planted)) == 2


# ---------------------------------------------------------------------------
# The endpoint: GET /api/get_config of the LiveHTML server
# ---------------------------------------------------------------------------


@contextmanager
def _serve(root: Path, config: MultiLanguageBuildConfig | None,
           handler_base: type[serve_docs.DocsHandler] = serve_docs.DocsHandler, *,
           managed: bool = False) -> Iterator[int]:
    """Serve *root* with a DocsHandler configured from *config* (none: unconfigured); yield the port."""
    handler: type[serve_docs.DocsHandler] = type("FixtureHandler", (handler_base,), {
        "build_dir": str(root), "available_langs": ["en", "vi"], "quiet": True,
        "stage6_external_watch": managed,
        "client_config": b"" if config is None else canonical_json(config.client_document()),
        "client_fingerprint": "" if config is None else config.client_fingerprint(),
    })

    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join(timeout=5)
            assert not thread.is_alive()


def _request(port: int, path: str, method: str = "GET", headers: dict | None = None):
    """``(status, headers, body)`` of one request."""
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request(method, path, headers=headers or {})
        response = connection.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        connection.close()


def test_get_config_serves_the_document_with_a_revalidating_etag(project: Path, tmp_path: Path) -> None:
    config = _config(project, pilling_repeatable=True)
    with _serve(tmp_path, config) as port:
        status, headers, body = _request(port, "/api/get_config")
        assert status == 200 and body == canonical_json(config.client_document())
        assert headers["Content-Type"] == "application/json; charset=utf-8"
        assert headers["Content-Length"] == str(len(body))
        assert headers["Cache-Control"] == "no-cache"
        assert headers["ETag"] == f'W/"{config.client_fingerprint()}"'
        assert "Access-Control-Allow-Origin" not in headers
        status, headers, body = _request(port, "/api/get_config", headers={"If-None-Match": headers["ETag"]})
        assert (status, body) == (304, b"")
        assert headers["ETag"] == f'W/"{config.client_fingerprint()}"'
        # Negative control: another tag (an older configuration) gets the document.
        status, _, body = _request(port, "/api/get_config", headers={"If-None-Match": 'W/"older"'})
        assert (status, body) == (200, canonical_json(config.client_document()))


def _raw_response(port: int, path: str, headers: dict | None = None) -> tuple[bytes, bytes]:
    """``(status line, every byte after the header block)`` of one request, read from the socket.

    ``http.client`` never reads the body of a 304, so it cannot show one was
    sent. The server closes the connection after the response (Connection: close), so
    everything up to EOF is the response.
    """
    lines = [f"GET {path} HTTP/1.1", "Host: 127.0.0.1", "Connection: close",
             *(f"{name}: {value}" for name, value in (headers or {}).items())]
    with socket.create_connection(("127.0.0.1", port), timeout=5) as connection:
        connection.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("ascii"))
        chunks = []
        while chunk := connection.recv(65536):
            chunks.append(chunk)
    head, separator, rest = b"".join(chunks).partition(b"\r\n\r\n")
    assert separator, "a complete header block"
    return head.split(b"\r\n", 1)[0], rest


def test_a_304_sends_no_body_on_the_wire(project: Path, tmp_path: Path) -> None:
    """Neither the endpoint nor a revalidated static file writes a body after a 304.

    The 200 answers are the negative control: the same raw read sees their bodies.
    """
    config = _config(project)
    (tmp_path / "vi").mkdir()
    (tmp_path / "vi" / "reading_hints.json").write_bytes(b'{"schema":1}\n')
    with _serve(tmp_path, config) as port:
        for path, body in (("/api/get_config", canonical_json(config.client_document())),
                           ("/vi/reading_hints.json", b'{"schema":1}\n')):
            tag = _request(port, path)[1]["ETag"]
            assert _raw_response(port, path) == (b"HTTP/1.1 200 OK", body)
            assert _raw_response(port, path, {"If-None-Match": tag}) == (b"HTTP/1.1 304 Not Modified", b""), path


@pytest.mark.parametrize("path", ["/api/get_config", "/vi/reading_hints.json"])
def test_if_none_match_accepts_any_tag_and_lists_of_tags(project: Path, tmp_path: Path, path: str) -> None:
    """``*`` and a list naming the current tag (weak or strong) revalidate; a list of others does not."""
    (tmp_path / "vi").mkdir()
    (tmp_path / "vi" / "reading_hints.json").write_bytes(b'{"schema":1}\n')
    with _serve(tmp_path, _config(project)) as port:
        tag = _request(port, path)[1]["ETag"]
        strong = tag.removeprefix("W/")
        for validator in ("*", f'W/"older", {tag}', f'"older",{strong}', f' {tag} , W/"newer"'):
            assert _request(port, path, headers={"If-None-Match": validator})[0] == 304, validator
        for validator in ('W/"older", "newer"', '"*"', ""):
            assert _request(port, path, headers={"If-None-Match": validator})[0] == 200, validator


def test_get_config_ignores_the_query_string_and_is_language_agnostic(project: Path, tmp_path: Path) -> None:
    config = _config(project)
    with _serve(tmp_path, config) as port:
        assert _request(port, "/api/get_config?lang=vi&x=1")[2] == canonical_json(config.client_document())
        assert _request(port, "/vi/api/get_config")[0] == 404


def test_get_config_without_a_configuration_is_404(tmp_path: Path) -> None:
    with _serve(tmp_path, None) as port:
        assert _request(port, "/api/get_config")[0] == 404


def test_get_config_is_read_only(project: Path, tmp_path: Path) -> None:
    config = _config(project)
    with _serve(tmp_path, config) as port:
        for method in HTTP_METHODS_WITHOUT_HANDLER:
            assert _request(port, "/api/get_config", method)[0] == 501, method


def test_negative_control_a_write_method_makes_the_read_only_check_fail(project: Path, tmp_path: Path) -> None:
    class Writable(serve_docs.DocsHandler):
        def do_POST(self):
            """A planted write method."""
            self.send_response(200)
            self.end_headers()

    with _serve(tmp_path, _config(project), Writable) as port:
        assert _request(port, "/api/get_config", "POST")[0] == 200


def test_served_pages_name_the_configuration_endpoint(project: Path, tmp_path: Path) -> None:
    (tmp_path / "vi").mkdir()
    (tmp_path / "vi" / "index.html").write_text("<html><body><p>x</p></body></html>", encoding="utf-8")
    with _serve(tmp_path, _config(project)) as port:
        page = _request(port, "/vi/index.html")[2].decode()
    assert page.count('<link rel="manual-config" href="/api/get_config">') == 1
    with _serve(tmp_path, None) as port:
        assert "manual-config" not in _request(port, "/vi/index.html")[2].decode()


def test_livereload_announces_the_client_fingerprint(project: Path, tmp_path: Path) -> None:
    """The existing poll answer carries X-Manual-Config (C4p-2, S3); a restart with another setting changes it.

    The injected poll passes it to ``ManualConfig.observe``; the browser side is
    tests/repeatable/test_reading_hints_browser.py (poll-mode restart).
    """
    (tmp_path / "vi").mkdir()
    (tmp_path / "vi" / "index.html").write_text("<html><body><p>x</p></body></html>", encoding="utf-8")
    seen = []
    for pilling in (False, True):
        config = _config(project, pilling_repeatable=pilling)
        with _serve(tmp_path, config) as port:
            status, headers, _ = _request(port, "/__livereload?path=/vi/index.html")
            page = _request(port, "/vi/index.html")[2].decode()
        assert status == 200 and headers["X-Manual-Config"] == config.client_fingerprint()
        assert "ManualConfig.observe(r.headers.get('X-Manual-Config'))" in page
        seen.append(headers["X-Manual-Config"])
    assert seen[0] != seen[1]
    # Negative control: a server without a configuration announces nothing.
    with _serve(tmp_path, None) as port:
        assert "X-Manual-Config" not in _request(port, "/__livereload?path=/vi/index.html")[1]


# ---------------------------------------------------------------------------
# Static files: ETag and 304 in managed and unmanaged serving (owner 15:00, R2)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("managed", [False, True])
def test_static_json_keeps_its_etag_until_rewritten(project: Path, tmp_path: Path, managed: bool) -> None:
    (tmp_path / "vi").mkdir()
    resource = tmp_path / "vi" / "reading_hints.json"
    resource.write_bytes(b'{"schema":2}\n')
    with _serve(tmp_path, _config(project), managed=managed) as port:
        status, headers, body = _request(port, "/vi/reading_hints.json")
        assert (status, body) == (200, b'{"schema":2}\n')
        assert headers["Cache-Control"] == "no-cache" and headers["ETag"].startswith('W/"')
        tag = headers["ETag"]
        status, headers, body = _request(port, "/vi/reading_hints.json", headers={"If-None-Match": tag})
        assert (status, body, headers["ETag"]) == (304, b"", tag)
        # Negative control: a touched file (a rewrite) is a new version with a new tag.
        stat = resource.stat()
        os.utime(resource, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
        status, headers, body = _request(port, "/vi/reading_hints.json", headers={"If-None-Match": tag})
        assert status == 200 and headers["ETag"] != tag
        assert _request(port, "/vi/absent.json")[0] == 404


def test_every_static_file_is_revalidated_in_native_serving(project: Path, tmp_path: Path) -> None:
    """Unmanaged (native LiveHTML, ``make serve``) static files now carry the same ETag as managed ones."""
    static = tmp_path / "vi" / "_static"
    static.mkdir(parents=True)
    (static / "theme.css").write_bytes(b"p{}")
    with _serve(tmp_path, None) as port:
        status, headers, body = _request(port, "/vi/_static/theme.css")
        assert (status, body, headers["Cache-Control"]) == (200, b"p{}", "no-cache")
        assert headers["Content-Type"].startswith("text/css")
        status, _, body = _request(port, "/vi/_static/theme.css", headers={"If-None-Match": headers["ETag"]})
        assert (status, body) == (304, b"")
