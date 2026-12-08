#!/usr/bin/env python3
"""
Serve the Blender manual locally with multi-language switching.

After 'make build' builds each language into build/<lang>/, this server:
  - Routes  /          → redirect to the first BF_LANGS entry (usually /en/)
  - Routes  /<lang>/…  → serves build/<lang>/… as static files
  - Injects a small JS snippet into every HTML page that populates the
    built-in sidebar language-switcher (#version-langlist) with local links
  - Injects a search overlay panel (keyboard shortcut: /) into every HTML page
    that queries the PO-based search index via /api/search (SSE streaming)
  - Answers the upstream switcher script request with 204 so the browser
    does not fetch remote versions.json in local development
  - Serves /api/search as an SSE endpoint powered by tools/search/

Usage:
    make serve                               # default port 8000, opens browser
    make serve SERVE_OPTS="--port 9000 --quiet"
    python3 tools/serve_docs.py --help
    python3 tools/serve_docs.py --kill       # stop existing server on that port
    python3 tools/serve_docs.py --restart --open

What each option controls (one responsibility each):

    browser live reload     always on: pages poll /__livereload and refresh
                            when their file changes on disk
    --live / --no-live      in-place server reload (``make restart-server``
                            replaces this HTTP server without stopping the
                            live rebuilders); for the server liveall starts
    --no-search-html-rebuild
                            a PO change does not compile MO shards or rebuild
                            HTML (liveall: sphinx-autobuild already does)
    --no-find               no Find: no search overlay, no search-index refresh
    --no-incremental        no Incremental LiveHTML: a PO change rebuilds no
                            pages (the search index is still refreshed)

PO changes are detected only when something consumes them: the search-index
refresh (Find on) or the MO + page rebuild (Incremental LiveHTML on, without
--no-search-html-rebuild). Find and Incremental LiveHTML are independent:

    Find  Incremental   a PO change ...
    on    on            refreshes the search index and rebuilds the pages
    on    off           refreshes the search index only
    off   on            rebuilds the pages only
    off   off           is not watched

Compatibility: --no-search-html-rebuild given without --live/--no-live still
turns in-place reload on, as it did when the two were one switch, so existing
startup commands keep their behaviour. Pass --no-live to separate them.
"""

import argparse
import mimetypes
import os
import signal
import subprocess
import sys
import time
import urllib.parse
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

# Add tools/ to sys.path so 'search' package is importable
_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from common.constants import (  # type: ignore[import-not-found]  # noqa: E402
    DEFAULT_LANGUAGE,
    HTML_BUILDER_NAME,
    I18N_SHARDS_DIRNAME,
    LC_MESSAGES,
    LOCALE_DIR,
    PO_FILENAME,
    REPEATABLE_PO_FILENAME,
    SEARCH_API_PATH,
)

# Logging goes through Sphinx's logging wrapper.
from sphinx.util.logging import getLogger as _get_logger  # noqa: E402
from common.po_changes import PoChangeListener, start_watcher  # type: ignore[import-not-found]  # noqa: E402
from common.incremental_hook import DisabledIncremental, Incremental, load_incremental  # type: ignore[import-not-found]  # noqa: E402
from common.search_hook import DisabledSearch, Search, load_search  # type: ignore[import-not-found]  # noqa: E402
from serve_repeatable import make_repeatable_pills  # noqa: E402

_logger = _get_logger(__name__)


def debug_log(message: str, *args: object, **_kw: object) -> None:
    _logger.debug(message, *args)



# ---------------------------------------------------------------------------
# Human-readable language names — full set from the Blender manual translations
# repository (projects.blender.org/blender/blender-manual-translations).
# Unknown codes fall back to the code itself in the switcher.
# ---------------------------------------------------------------------------
LANG_NAMES: dict[str, str] = {
    "en": "English",
    "ca": "Català",
    "de": "Deutsch",
    "es": "Español",
    "fr": "Français",
    "id": "Bahasa Indonesia",
    "it": "Italiano",
    "ja": "日本語",
    "ka": "ქართული",
    "ko": "한국어",
    "nl": "Nederlands",
    "pt": "Português",
    "ru": "Русский",
    "sk": "Slovenčina",
    "sl": "Slovenščina",
    "sr": "Српски",
    "sv": "Svenska",
    "sw": "Kiswahili",
    "th": "ภาษาไทย",
    "uk": "Українська",
    "vi": "Tiếng Việt",
    "zh-hans": "中文(简体)",
    "zh-hant": "中文(繁體)",
}


def _make_lang_switcher_js(current_lang: str, available: list[str]) -> str:
    """Return the JS snippet injected just before </body>.

    The server skips version_switch.js to suppress remote network fetches.
    This snippet provides a complete replacement: popover toggle for both
    buttons, a 'Local build' placeholder for the version list, and local
    /<lang>/same-path links for the language list.
    """
    lang_map = {code: LANG_NAMES.get(code, code) for code in available}
    lang_map_js = ", ".join(
        f'"{k}": "{v}"' for k, v in lang_map.items()
    )
    return f"""
<script>
/* local-dev-switcher injected by tools/serve_docs.py (replaces version_switch.js) */
(function () {{
    var LANGS = {{ {lang_map_js} }};
    var CURRENT = "{current_lang}";

    /* Minimal popover: wire click / document-click / mouseleave to show/hide */
    function makePopover(btnId) {{
        var btn = document.getElementById(btnId);
        if (!btn) return;
        var dialog = btn.nextElementSibling;
        var isOpen = false;

        function show() {{
            btn.classList.add('version-btn-open');
            btn.setAttribute('aria-pressed', 'true');
            dialog.setAttribute('aria-hidden', 'false');
            dialog.style.display = 'block';
            isOpen = true;
        }}
        function hide() {{
            btn.classList.remove('version-btn-open');
            btn.setAttribute('aria-pressed', 'false');
            dialog.setAttribute('aria-hidden', 'true');
            dialog.style.display = 'none';
            isOpen = false;
        }}

        btn.addEventListener('click', function (e) {{
            e.preventDefault();
            e.stopPropagation();
            isOpen ? hide() : show();
        }});
        document.addEventListener('click', function (e) {{
            if (isOpen && !btn.parentNode.contains(e.target)) hide();
        }});
        btn.parentNode.addEventListener('mouseleave', function () {{
            if (isOpen) hide();
        }});
    }}

    /* Version list: 'Local build' placeholder (no remote fetch) */
    function setupVersion() {{
        var list = document.getElementById('version-vsnlist');
        if (!list) return;
        while (list.firstChild) list.removeChild(list.firstChild);
        var li = document.createElement('li');
        li.setAttribute('role', 'presentation');
        li.style.cssText = 'padding:6px 4px;color:gray;font-size:90%;text-align:center';
        li.textContent = 'Local build';
        list.appendChild(li);
    }}

    /* Language list: local /<lang>/same-path links */
    function setupLang() {{
        var btn  = document.getElementById('lang-popover');
        var list = document.getElementById('version-langlist');
        if (!btn || !list) return;

        btn.textContent = LANGS[CURRENT] || CURRENT;

        while (list.firstChild) list.removeChild(list.firstChild);

        var p    = location.pathname;
        var rest = p.replace(new RegExp('^\\/' + CURRENT + '(\\/|$)'), '/') || '/';

        Object.keys(LANGS).forEach(function (code) {{
            var li = document.createElement('li');
            li.setAttribute('role', 'presentation');
            if (code === CURRENT) {{
                li.className = 'selected';
                var span = document.createElement('span');
                span.textContent = LANGS[code];
                span.setAttribute('tabindex', '-1');
                span.setAttribute('aria-current', 'page');
                li.appendChild(span);
            }} else {{
                var href = '/' + code + rest + location.search + location.hash;
                var a = document.createElement('a');
                a.href = href;
                a.textContent = LANGS[code];
                a.setAttribute('tabindex', '-1');
                a.setAttribute('role', 'menuitem');
                li.appendChild(a);
            }}
            list.appendChild(li);
        }});
    }}

    function setup() {{
        makePopover('version-popover');
        makePopover('lang-popover');
        setupVersion();
        setupLang();
    }}

    if (document.readyState === 'loading') {{
        document.addEventListener('DOMContentLoaded', setup);
    }} else {{
        setup();
    }}
}})();
</script>
"""


def _make_livereload_js(token: str) -> str:
    """Return the live-reload JS snippet injected just before </body>.

    `token` is the page's HTML mtime at serve time, baked in as a float. The
    snippet polls /__livereload?path=<this page> once a second; the server
    replies with the current mtime of the matching build/<lang>/… file. When
    that exceeds `token`, the page reloads with the freshly built content.

    A PO edit rebuilds only the documents referencing the changed msgid (via
    the incremental shard build + sphinx-autobuild under `make liveall`), so
    only the affected pages' mtimes advance and only those open tabs reload.
    """
    return f"""
<script>
/* live-reload injected by tools/serve_docs.py */
(function () {{
    var TOKEN = {token};
    var PATH = location.pathname;
    var DELAY = 1000;
    function poll() {{
        fetch('/__livereload?path=' + encodeURIComponent(PATH),
              {{ cache: 'no-store' }})
            .then(function (r) {{ return r.ok ? r.text() : null; }})
            .then(function (t) {{
                if (t !== null && parseFloat(t) > TOKEN) {{
                    location.reload();
                }} else {{
                    setTimeout(poll, DELAY);
                }}
            }})
            .catch(function () {{ setTimeout(poll, DELAY * 2); }});
    }}
    setTimeout(poll, DELAY);
}})();
</script>
"""


# ---------------------------------------------------------------------------
# HTTP handler
# ---------------------------------------------------------------------------

class DocsHandler(BaseHTTPRequestHandler):
    build_dir: str = "build"
    lang_dirs: dict[str, str] = {}   # populated in main(); maps lang code → fs dir
    default_lang: str = "en"
    available_langs: list[str] = ["en"]
    quiet: bool = False
    default_language: str = DEFAULT_LANGUAGE
    search: Search = DisabledSearch()   # the Find feature (tools/search/), set in main()
    incremental: Incremental = DisabledIncremental()   # Incremental LiveHTML (tools/incremental/), set in main()

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        if self.quiet:
            return
        # Suppress the once-a-second live-reload polls so the console stays
        # readable; real page/asset/search requests are still logged.
        if getattr(self, "path", "").startswith("/__livereload"):
            return
        super().log_message(format, *args)

    def handle_one_request(self) -> None:
        try:
            super().handle_one_request()
        except (ConnectionResetError, BrokenPipeError):
            pass

    # ------------------------------------------------------------------
    def _url_to_fs(self, path: str) -> tuple[str | None, str | None]:
        """Map a /<lang>/… URL path to (lang, filesystem path).

        Returns (None, None) when the path carries no known language prefix.
        Shared by do_GET and the live-reload endpoint so both resolve files
        identically (per-lang dir overrides, directory-index expansion).
        """
        lang = None
        for code in self.available_langs:
            if path == f"/{code}" or path.startswith(f"/{code}/"):
                lang = code
                break
        if lang is None:
            return None, None

        sub = path[len(f"/{lang}"):]  # everything after /<lang>
        if not sub or sub == "/":
            sub = "/index.html"
        if sub.endswith("/"):
            sub += "index.html"

        base_dir = self.lang_dirs.get(lang) or os.path.join(self.build_dir, lang)
        return lang, os.path.join(base_dir, sub.lstrip("/"))

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path

        # Redirect root to default language
        if path in ("", "/"):
            self._redirect(f"/{self.default_lang}/")
            return

        # Live-reload poll endpoint (used by the injected JS snippet)
        if path == "/__livereload":
            qs = urllib.parse.parse_qs(parsed.query)
            self._handle_livereload(qs)
            return

        # PO-based search SSE endpoint — language-agnostic route
        if path == SEARCH_API_PATH:
            self.search.serve(self, parsed.query)
            return

        # Detect language from URL prefix
        lang = None
        for code in self.available_langs:
            if path == f"/{code}" or path.startswith(f"/{code}/"):
                lang = code
                break

        if lang is None:
            self._send_404()
            return

        # The injected local switcher replaces the upstream script.
        if path == f"/{lang}/_static/js/version_switch.js":
            self.send_response(204)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            return

        # Sphinx search.html?q=… → the Find overlay
        overlay_url = self.search.redirect(lang, path, parsed.query)
        if overlay_url:
            self._redirect(overlay_url)
            return

        # Map URL path to filesystem path (use per-lang dir, may differ from build_dir/lang)
        sub = path[len(f"/{lang}"):]  # everything after /<lang>
        if not sub or sub == "/":
            sub = "/index.html"
        if sub.endswith("/"):
            sub += "index.html"

        base_dir = self.lang_dirs.get(lang) or os.path.join(self.build_dir, lang)
        fs_path = os.path.join(base_dir, sub.lstrip("/"))

        if not os.path.isfile(fs_path):
            self._send_404()
            return

        # Serve the file, injecting JS for HTML pages
        ctype, _ = mimetypes.guess_type(fs_path)
        ctype = ctype or "application/octet-stream"

        if "html" in ctype:
            self._serve_html(fs_path, lang, ctype)
        else:
            self._serve_static(fs_path, ctype)

    # ------------------------------------------------------------------
    def _handle_livereload(self, qs: dict) -> None:
        """Reply with the current mtime of the page named in ?path=.

        The injected JS passes its own location.pathname; we resolve it to the
        same build/<lang>/… file do_GET would serve and return that file's
        mtime as plain text. A missing file yields 0 so a mid-rebuild blip
        never triggers a spurious reload (the JS only reloads on a strict
        increase over the baseline baked into the page).
        """
        target = qs.get("path", [""])[0].split("?")[0].split("#")[0]
        mtime = 0.0
        if target:
            _, fs_path = self._url_to_fs(target)
            if fs_path and os.path.isfile(fs_path):
                try:
                    mtime = os.path.getmtime(fs_path)
                except OSError:
                    mtime = 0.0

        body = f"{mtime:.6f}".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    # ------------------------------------------------------------------
    def _redirect(self, location: str) -> None:
        self.send_response(302)
        self.send_header("Location", location)
        self.end_headers()

    def _send_404(self) -> None:
        self.send_response(404)
        self.end_headers()

    def _serve_static(self, fs_path: str, ctype: str) -> None:
        with open(fs_path, "rb") as fh:
            data = fh.read()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _serve_html(self, fs_path: str, lang: str, ctype: str) -> None:
        with open(fs_path, "rb") as fh:
            raw = fh.read()
        text = raw.decode("utf-8", errors="replace")

        # Baseline mtime baked into the live-reload snippet: the page reloads
        # once the server reports a newer mtime for this same file.
        try:
            token = os.path.getmtime(fs_path)
        except OSError:
            token = 0.0

        # Inject lang-switcher + search UI + live-reload before </body>
        snippet = _make_lang_switcher_js(lang, self.available_langs)
        snippet += self.search.overlay(lang)
        snippet += _make_livereload_js(f"{token:.6f}")
        if lang != self.default_language:
            lang_dir = self.lang_dirs.get(lang) or os.path.join(self.build_dir, lang)
            page_path = Path(os.path.relpath(fs_path, lang_dir))
            page_url = "/" + lang + "/" + page_path.as_posix()
            page_mo = (Path(self.build_dir) / I18N_SHARDS_DIRNAME / "locale" /
                       lang / LC_MESSAGES / page_path.with_suffix(".mo"))
            snippet += make_repeatable_pills(
                Path(lang_dir) / REPEATABLE_PO_FILENAME, text, page_url, page_mo
            )

        idx = text.lower().rfind("</body>")
        if idx >= 0:
            text = text[:idx] + snippet + text[idx:]
        else:
            text += snippet

        data = text.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", f"{ctype}; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass


# ---------------------------------------------------------------------------
# Thread-pool HTTP server
# ---------------------------------------------------------------------------

class ThreadedHTTPServer(HTTPServer):
    """HTTPServer that handles each request in a bounded thread pool."""

    def __init__(
        self,
        server_address: tuple[str, int],
        RequestHandlerClass: type,
        max_workers: int = 2,
    ) -> None:
        super().__init__(server_address, RequestHandlerClass)
        self._pool = ThreadPoolExecutor(max_workers=max_workers)

    def process_request(self, request: object, client_address: object) -> None:  # type: ignore[override]
        future = self._pool.submit(
            self.finish_request, request, client_address,  # type: ignore[arg-type]
        )
        future.add_done_callback(
            lambda f: self._on_request_done(f, request, client_address)
        )

    def _on_request_done(self, future: object, request: object, client_address: object) -> None:
        from concurrent.futures import Future
        exc = future.exception() if isinstance(future, Future) else None  # type: ignore[union-attr]
        if exc:
            self.handle_error(request, client_address)  # type: ignore[arg-type]
        self.shutdown_request(request)  # type: ignore[arg-type]

    def server_close(self) -> None:
        self._pool.shutdown(wait=False)
        super().server_close()


# ---------------------------------------------------------------------------
# Process helpers
# ---------------------------------------------------------------------------

def _find_pids(port: int) -> list[int]:
    try:
        r = subprocess.run(
            ["lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN"],
            capture_output=True, text=True, check=False,
        )
        return [int(p) for p in r.stdout.strip().split() if p.isdigit()]
    except Exception:
        return []


def _kill_pids(pids: list[int]) -> None:
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
            debug_log("Terminated pid %s", pid)
        except ProcessLookupError:
            pass


def _wait_for_port_release(port: int) -> bool:
    """Wait briefly for terminated listeners to release *port*."""
    for _ in range(20):
        if not _find_pids(port):
            return True
        time.sleep(0.25)
    return False


class _ReloadServer(Exception):
    """Unwind the HTTP loop so the server can replace itself in place."""


def _request_reload(_signum: int, _frame: object) -> None:
    raise _ReloadServer


def _reload_listener(marker: Path, port: int, listeners: list[int]) -> None:
    """Signal only a listener that registered support for in-place reload."""
    try:
        pid = int(marker.read_text(encoding="ascii"))
    except (OSError, ValueError):
        pid = None
    if pid is None or pid not in listeners or not hasattr(signal, "SIGHUP"):
        sys.exit(f"Port {port} has no reload-capable server for this build. "
                 "The existing server and rebuilders were left running.")
    os.kill(pid, signal.SIGHUP)
    print(f"Requested server-only restart on port {port} (PID {pid}).")


def _terminate_as_interrupt(signum, frame) -> None:
    raise KeyboardInterrupt


def _serve_until_stopped(server: ThreadedHTTPServer, marker: Path, live: bool) -> None:
    """Advertise reload support only while a liveall HTTP listener is ready."""
    reload_supported = live and hasattr(signal, "SIGHUP")
    if reload_supported:
        signal.signal(signal.SIGHUP, _request_reload)
        marker.write_text(str(os.getpid()), encoding="ascii")
    reload_requested = False
    # `serve_docs.py --kill` / make stop send SIGTERM: shut down like Ctrl-C,
    # so the finally clause stops Incremental's build before the process exits.
    previous_sigterm = signal.signal(signal.SIGTERM, _terminate_as_interrupt)
    try:
        server.serve_forever()
    except _ReloadServer:
        reload_requested = True
    except KeyboardInterrupt:
        debug_log("\nShutting down.")
        DocsHandler.search.stop()
    finally:
        signal.signal(signal.SIGTERM, previous_sigterm)
        if reload_supported:
            marker.unlink(missing_ok=True)
        server.server_close()
        # Before exiting or re-executing: no rebuild child may outlive this
        # process and overlap the next server's rebuild of the same output.
        DocsHandler.incremental.stop()
    if reload_requested:
        # Keep the PID that liveall is waiting on, and keep the original
        # build configuration. Skip the startup port-kill and browser launch.
        args = [arg for arg in sys.argv if arg not in {"--restart", "--open"}]
        os.execv(sys.executable, [sys.executable, *args])


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

from common.build_config import (  # type: ignore[import-not-found]  # noqa: E402
    BuildConfigError,
    MultiLanguageBuildConfig,
)


def build_parser() -> argparse.ArgumentParser:
    """The server's command line (see the module docstring for what each option controls)."""
    ap = argparse.ArgumentParser(
        description="Serve Blender manual with local language switching.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--build-config", default=None,
                    help=(
                        "Build configuration snapshot written by tools/launcher.py. "
                        "When given, --build-dir/--langs/--port/--host default to it."
                    ))
    ap.add_argument("--build-dir", default=None,
                    help="Directory produced by 'make build' (default: build/)")
    ap.add_argument("--langs", default=None,
                    help=(
                        "Space-separated language codes to serve. "
                        "Defaults to auto-detection: all locale/<lang>/LC_MESSAGES/"
                        "blender_manual.po entries found under the project root, "
                        "with 'en' always first."
                    ))
    ap.add_argument("--port", type=int, default=None, help="TCP port (default: 8000)")
    ap.add_argument("--host", default=None, help="Bind address (default: 127.0.0.1)")
    ap.add_argument("--open", action="store_true", help="Open browser after starting")
    ap.add_argument("--quiet", action="store_true", help="Suppress per-request logging")
    ap.add_argument("--no-search-html-rebuild", action="store_true",
                    help=(
                        "When a PO file changes, do not compile MO shards or rebuild "
                        "HTML (the search index is still refreshed). Use under "
                        "'make liveall', where sphinx-autobuild already rebuilds HTML. "
                        "Without --live/--no-live it also implies --live (compatibility)."
                    ))
    ap.add_argument("--live", action=argparse.BooleanOptionalAction, default=None,
                    help=("In-place server reload for 'make restart-server' (liveall). "
                          "Default: off, except that --no-search-html-rebuild alone "
                          "still implies it (compatibility)."))
    ap.add_argument("--no-find", action="store_true",
                    help=("Serve without the Find feature: no search overlay, no search-index "
                          "refresh; Sphinx's own search page stays in use."))
    ap.add_argument("--no-incremental", action="store_true",
                    help=("Serve without Incremental LiveHTML: a PO change compiles no MO "
                          "shards and rebuilds no pages."))
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--kill", action="store_true",
                       help="Kill process(es) listening on host:port and exit")
    group.add_argument("--restart", action="store_true",
                       help="Kill existing listener then start this server")
    group.add_argument("--reload", action="store_true",
                       help="Replace a running liveall HTTP server in place")
    group.add_argument("--resume", action="store_true",
                       help=(
                           "Read saved options from build/.serve_docs_opts and restart "
                           "with the same --build-dir/--langs/--port/--host as last time. "
                           "Works on all platforms — no shell grep/cut needed."
                       ))
    return ap


def live_mode(live: bool | None, no_search_html_rebuild: bool) -> bool:
    """In-place reload: --live/--no-live when given, else the legacy implication
    of --no-search-html-rebuild (the two used to be one switch)."""
    return no_search_html_rebuild if live is None else live


def select_search(no_find: bool, build_dir: Path) -> Search:
    """Find for this server: disabled by ``--no-find`` or when not installed."""
    return DisabledSearch() if no_find else load_search(build_dir)


def po_listeners(search: Search, incremental: Incremental, project_root: Path,
                 rebuild_html: bool) -> list[PoChangeListener]:
    """Consumers of PO changes, in call order: Find's index refresh, then MO + HTML."""
    listeners: list[PoChangeListener] = []
    index = search.po_listener(project_root)
    if index is not None:
        listeners.append(index)
    pages = incremental.po_listener() if rebuild_html else None
    if pages is not None:
        listeners.append(pages)
    return listeners


def main() -> None:
    # Resolve project root (two levels up from this script: tools/ → project/)
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    args = build_parser().parse_args()

    # --resume: load last-saved options from the state file, then restart.
    if args.resume:
        _default_state = os.path.join(
            args.build_dir if args.build_dir else os.path.join(project_root, "build"),
            ".serve_docs_opts",
        )
        if os.path.isfile(_default_state):
            _saved: dict[str, str] = {}
            with open(_default_state) as _sf:
                for _line in _sf:
                    _parts = _line.strip().split(None, 1)
                    if len(_parts) == 2:
                        _saved[_parts[0]] = _parts[1]
            if "--build-dir" in _saved:
                args.build_dir = _saved["--build-dir"]
            if "--langs" in _saved:
                args.langs = _saved["--langs"]
            if "--port" in _saved:
                try:
                    args.port = int(_saved["--port"])
                except ValueError:
                    pass
            if "--host" in _saved:
                args.host = _saved["--host"]
        else:
            debug_log("No state file found at %s; using current defaults.", _default_state)
        args.restart = True
        args.resume = False

    # One resolver for "which languages, where": the launcher's snapshot when
    # started by `make`, otherwise the same resolver over the environment. The
    # private locale/ scan that used to live here was the fourth independent
    # implementation of language detection in the build.
    try:
        if args.build_config:
            build_config = MultiLanguageBuildConfig.from_json(args.build_config)
        else:
            overrides: dict = {}
            if args.langs:
                overrides["languages"] = args.langs.split()
            if args.build_dir:
                overrides["build_root"] = args.build_dir
            build_config = MultiLanguageBuildConfig.from_environment(
                os.environ, project_root, **overrides
            )
    except BuildConfigError as exc:
        debug_log("serve_docs: %s", exc)
        sys.exit(2)
    args.build_dir = str(build_config.build_root)
    if args.port is None:
        args.port = build_config.server.port
    if args.host is None:
        args.host = build_config.server.host
    built = list(build_config.language_codes)
    # Switcher shows every language on disk; routing 404s the unbuilt ones.
    available = built + [lg for lg in build_config.available_languages if lg not in built]
    default_lang = DEFAULT_LANGUAGE if DEFAULT_LANGUAGE in available else available[0]

    # Handle existing listeners
    existing = _find_pids(args.port)
    reload_marker = Path(args.build_dir) / f".serve_docs_reload.{args.port}"
    if args.reload:
        _reload_listener(reload_marker, args.port, existing)
        return
    if existing:
        if args.kill:
            _kill_pids(existing)
            if not _wait_for_port_release(args.port):
                debug_log("Port %s still in use; aborting.", args.port)
                sys.exit(1)
            if not args.quiet:
                debug_log("Killed. Exiting.")
            sys.exit(0)
        if args.restart:
            _kill_pids(existing)
            if not _wait_for_port_release(args.port):
                debug_log("Port %s still in use; aborting.", args.port)
                sys.exit(1)
        else:
            debug_log(
                "Port %s is already in use. Use --kill or --restart.", args.port
            )
            sys.exit(1)
    elif args.kill:
        if not args.quiet:
            debug_log("No process listening on %s:%s", args.host, args.port)
        sys.exit(0)

    # Build per-language directory map
    lang_dirs: dict[str, str] = {}
    html_fallback = os.path.join(args.build_dir, HTML_BUILDER_NAME)
    truly_missing: list[str] = []
    for lang in available:
        dedicated = os.path.join(args.build_dir, lang)
        if os.path.isdir(dedicated):
            lang_dirs[lang] = dedicated
        elif lang == default_lang and os.path.isdir(html_fallback):
            lang_dirs[lang] = html_fallback
            debug_log(
                "No build/%s/ found; falling back to build/html/ for /%s/"
                " — run 'make build' for full multi-lang support.",
                lang, lang,
            )
        else:
            lang_dirs[lang] = dedicated  # will 404; listed in warning below
            truly_missing.append(lang)
    if truly_missing:
        debug_log(
            "Missing build output for: %s — run 'make build' first.",
            " ".join(truly_missing),
        )

    # Configure handler class
    DocsHandler.build_dir = args.build_dir
    DocsHandler.lang_dirs = lang_dirs
    DocsHandler.default_lang = default_lang
    DocsHandler.available_langs = available
    DocsHandler.quiet = args.quiet

    workers = max(2, (os.cpu_count() or 4) - 2)
    try:
        server = ThreadedHTTPServer((args.host, args.port), DocsHandler,
                                    max_workers=workers)
    except OSError as exc:
        debug_log("Cannot bind to %s:%s — %s", args.host, args.port, exc)
        sys.exit(1)
    debug_log("Thread pool: %d workers (cpu_count - 2)", workers)

    # Persist effective options so 'make restart' can replay them without
    # the caller needing to repeat --langs / --port / --host / --build-dir.
    _state_path = os.path.join(args.build_dir, ".serve_docs_opts")
    try:
        with open(_state_path, "w") as _sf:
            _sf.write(
                f"--build-dir {args.build_dir}\n"
                f"--langs {' '.join(built)}\n"
                f"--port {args.port}\n"
                f"--host {args.host}\n"
            )
    except OSError:
        pass  # non-fatal; restart will fall back to Makefile defaults

    # Find pre-warms its indexes. One PO watcher feeds every consumer of PO
    # changes: Find's index refresh and, unless --no-incremental or
    # --no-search-html-rebuild, Incremental LiveHTML's MO + page rebuild.
    # No consumer, no watcher.
    DocsHandler.search = select_search(args.no_find, Path(args.build_dir))
    DocsHandler.search.start(available)
    DocsHandler.incremental = load_incremental(args.no_incremental)
    start_watcher(Path(project_root),
                  po_listeners(DocsHandler.search, DocsHandler.incremental,
                               Path(project_root), rebuild_html=not args.no_search_html_rebuild),
                  build_config)

    base_url = f"http://{args.host}:{args.port}"
    debug_log("\nServing Blender manual at %s", base_url)
    for lang in available:
        debug_log("  %s  →  %s/%s/", LANG_NAMES.get(lang, lang), base_url, lang)
    debug_log("Live-reload on: edited pages refresh automatically after rebuild.")
    debug_log("Press Ctrl-C to stop.\n")

    if args.open:
        webbrowser.open(f"{base_url}/{default_lang}/")

    _serve_until_stopped(server, reload_marker, live_mode(args.live, args.no_search_html_rebuild))


if __name__ == "__main__":
    main()
