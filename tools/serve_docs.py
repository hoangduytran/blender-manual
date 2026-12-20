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
  - Removes the upstream version switch from locally served pages
  - Serves /api/search as an SSE endpoint powered by tools/search/

Usage:
    make serve                               # default port 8000, opens browser
    make serve SERVE_OPTS="--port 9000 --quiet"
    python3 tools/serve_docs.py --help
    python3 tools/serve_docs.py --kill       # stop existing server on that port
    python3 tools/serve_docs.py --restart --open
"""

import argparse
import dataclasses
import json
import logging
import mimetypes
import os
import re
import signal
import stat
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from enum import IntEnum, StrEnum
from html import escape
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

# Add tools/ to sys.path so 'search' package is importable
_TOOLS_DIR = os.path.dirname(os.path.abspath(__file__))
if _TOOLS_DIR not in sys.path:
    sys.path.insert(0, _TOOLS_DIR)

from common.constants import (  # type: ignore[import-not-found]  # noqa: E402
    DEFAULT_LANGUAGE,
    HTML_BUILDER_NAME,
    QS_CASE_SENSITIVE,
    QS_FIELD,
    QS_LANG,
    QS_LIMIT,
    QS_QUERY,
    QS_REGEX,
    QS_WHOLE_WORD,
    ENV_SESSION_LOCK_FD,
    SEARCH_INDEX_FILENAME,
    SearchField,
)
from resources.resource_names import SESSION_LOCK  # type: ignore[import-not-found]  # noqa: E402

from livehtml import serving_trace
from livehtml.serving import ExpiredGeneration, GENERATION_HEADER, PublishedResource
from livehtml.browser_http import ALL_LANGUAGES, DomStreams, EVENTS_PATH, FRAGMENT_PATH, SCRIPT_PATH, WORKER_PATH
from livehtml.http_names import (
    ACCEL_BUFFERING_OFF, ANY_ORIGIN, WEAK_ETAG_PREFIX, CacheDirective, ContentType, DomPayloadKey, HttpHeader,
)
from livehtml.serving_trace import RequestKind, TraceEvent
from livehtml.reload_response import (etag_matches, resource_token, send_revalidatable_status, send_revalidated,
                                      serve_revalidated_asset, shared_path)
from common.durability import OPEN_FILE_MODE, TEMPORARY_SUFFIX, replace_file  # type: ignore[import-not-found]
from common.process_logging import configure_process_logging  # type: ignore[import-not-found]
from common.scratch import parse_process_id, process_exists  # type: ignore[import-not-found]
from common.utils import canonical_json  # type: ignore[import-not-found]

# A stdlib logger: serve_docs is its own process, never inside Sphinx (check i, LR-1). As a script it is __main__,
# a project namespace, so the process owner (common.process_logging) shows INFO by default (C5 logging L3e).
_logger = logging.getLogger(__name__)

# PO-based search engine (tools/search/)
try:
    from search.index_loader import invalidate_cache, load_index_for, prewarm
    from search.index_searcher import run_parallel_search, shutdown_pool
    from search.po_watcher import MultiPOWatcher
    from search.searchable_record import SearchRequest
    _SEARCH_AVAILABLE = True
    _SEARCH_IMPORT_ERROR: ImportError | None = None
except ImportError as _e:
    # Reported by main() once logging is configured: at import there is no handler yet.
    _SEARCH_AVAILABLE = False
    _SEARCH_IMPORT_ERROR = _e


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


_UPSTREAM_SWITCH_SCRIPT = re.compile(
    r"""<script\b[^>]*\bsrc=(['"])[^'"]*_static/js/version_switch\.js(?:[?#][^'"]*)?\1[^>]*>\s*</script>""",
    re.IGNORECASE,
)


def _make_lang_switcher_js(current_lang: str, available: list[str]) -> str:
    """Return the JS snippet injected just before </body>.

    The page's version_switch.js tag is removed to suppress remote fetches.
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


def _make_search_ui_snippet(lang: str) -> str:
    """Return the search overlay HTML+CSS+JS injected before </body>.

    Keyboard shortcut: press '/' to open.  Esc to close.

    Three independent checkboxes below the input:
      [x] Regex   [ ] Case Sensitive   [ ] Whole Word

    Options are sent as ?regex=1&cs=0&ww=0 to /api/search.
    Results stream in via SSE; each hit deep-links via Text Fragment URLs.
    """
    lang_js = json.dumps(lang)
    return f"""
<!-- PO search overlay — injected by tools/serve_docs.py -->
<style>
#ls-overlay{{
  display:none;position:fixed;inset:0;background:rgba(0,0,0,.45);
  z-index:9999;align-items:flex-start;justify-content:center;padding-top:8vh
}}
#ls-panel{{
  background:#fff;border-radius:8px;box-shadow:0 8px 32px rgba(0,0,0,.25);
  width:min(680px,96vw);max-height:80vh;display:flex;flex-direction:column;
  overflow:hidden
}}
#ls-head{{padding:.75rem 1rem .5rem;border-bottom:1px solid #e8e8e8}}
#ls-row1{{display:flex;gap:.5rem;align-items:center}}
#ls-input{{
  flex:1;padding:.45rem .7rem;font-size:1rem;border:1px solid #ccc;
  border-radius:5px;min-width:0;outline:none
}}
#ls-input:focus{{border-color:#2980b9;box-shadow:0 0 0 2px rgba(41,128,185,.2)}}
#ls-close{{
  background:none;border:none;font-size:1.3rem;cursor:pointer;
  color:#888;padding:0 .3rem;line-height:1
}}
#ls-close:hover{{color:#333}}
#ls-opts{{display:flex;gap:.75rem;margin-top:.5rem;flex-wrap:wrap;align-items:center}}
.ls-opt{{
  display:flex;align-items:center;gap:.25rem;font-size:.8rem;
  color:#555;cursor:pointer;user-select:none
}}
.ls-opt input[type=checkbox]{{cursor:pointer;accent-color:#2980b9}}
#ls-status{{
  font-size:.8rem;color:#888;padding:.3rem 1rem .2rem;
  border-bottom:1px solid #f0f0f0;min-height:1.6rem
}}
#ls-results{{overflow-y:auto;padding:.5rem 1rem 1rem;flex:1}}
.ls-hit{{
  border-bottom:1px solid #f0f0f0;padding:.6rem 0;display:flex;
  flex-direction:column;gap:.2rem
}}
.ls-hit:last-child{{border-bottom:none}}
.ls-hit a{{
  color:#2980b9;text-decoration:none;font-size:.9rem;font-weight:500
}}
.ls-hit a:hover{{text-decoration:underline}}
.ls-breadcrumb{{font-size:.75rem;color:#27ae60;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}}
.ls-snippet{{font-size:.85rem;color:#555;line-height:1.5}}
.ls-snippet mark{{background:#fff176;color:inherit;padding:0 1px;border-radius:2px}}
#ls-empty{{color:#888;font-size:.9rem;padding:.5rem 0}}
</style>

<div id="ls-overlay" role="dialog" aria-modal="true" aria-label="Search manual">
  <div id="ls-panel">
    <div id="ls-head">
      <div id="ls-row1">
        <input id="ls-input" type="search" placeholder="Search (Regex mode by default)…"
               autocomplete="off" aria-label="Search manual" spellcheck="false">
        <button id="ls-close" aria-label="Close search">✕</button>
      </div>
      <div id="ls-opts" role="group" aria-label="Search options">
        <label class="ls-opt" title="Treat query as a regular expression">
          <input type="checkbox" id="ls-regex" checked> Regex
        </label>
        <label class="ls-opt" title="Match uppercase and lowercase separately">
          <input type="checkbox" id="ls-cs"> Case Sensitive
        </label>
        <label class="ls-opt" title="Only match whole words (not mid-word substrings)">
          <input type="checkbox" id="ls-ww"> Whole Word
        </label>
      </div>
    </div>
    <div id="ls-status"></div>
    <div id="ls-results" role="list"></div>
  </div>
</div>

<script>
(function(){{
  var LANG = {lang_js};
  var overlay  = document.getElementById('ls-overlay');
  var panel    = document.getElementById('ls-panel');
  var input    = document.getElementById('ls-input');
  var closeBtn = document.getElementById('ls-close');
  var status   = document.getElementById('ls-status');
  var results  = document.getElementById('ls-results');
  var cbRegex  = document.getElementById('ls-regex');
  var cbCs     = document.getElementById('ls-cs');
  var cbWw     = document.getElementById('ls-ww');

  var currentES = null;
  var debTimer  = null;
  var retryTimer = null;
  var retryDelays = [250, 600];
  var total     = 0;
  var replayOptions = '';
  var completedSearch = null;

  function generation() {{
    return document.documentElement.dataset.manualGeneration;
  }}

  document.addEventListener('manual-generation', function() {{
    if (overlay.style.display === 'none') {{
      _invalidate();
      return;
    }}
    var focused = document.activeElement;
    _doSearch(input.value.trim(), {{
      scroll: results.scrollTop,
      hit: results.contains(focused) ? focused.dataset.findHit : null
    }});
  }});

  /* ---- option checkboxes: re-search on change ---- */
  [cbRegex, cbCs, cbWw].forEach(function(cb){{
    cb.addEventListener('change', function(){{ _doSearch(input.value.trim()); }});
  }});

  /* ---- open/close ---- */
  function open(q){{
    if (q !== undefined) input.value = q;
    var query = input.value.trim();
    overlay.style.display = 'flex';
    if (completedSearch !== _searchUrl(query, generation())) _doSearch(query);
    input.focus();
    input.select();
  }}
  function close(){{
    overlay.style.display = 'none';
    if (completedSearch === null) _invalidate();
  }}

  // Global hook so search.html redirect and sidebar form can open us
  window._lsOpen = open;

  document.addEventListener('keydown', function(e){{
    var tag = document.activeElement ? document.activeElement.tagName : '';
    if (e.key === '/' && tag !== 'INPUT' && tag !== 'TEXTAREA'){{
      e.preventDefault();
      open();
    }}
    if (e.key === 'Escape' && overlay.style.display !== 'none') close();
  }});
  closeBtn.addEventListener('click', close);
  overlay.addEventListener('click', function(e){{
    if (!panel.contains(e.target)) close();
  }});

  /* ---- intercept Sphinx sidebar search form ---- */
  function _interceptSphinxForms(){{
    document.querySelectorAll('form[action*="search.html"]').forEach(function(form){{
      form.addEventListener('submit', function(e){{
        e.preventDefault();
        var qf = form.querySelector('input[name="q"]');
        if (qf) open(qf.value.trim());
      }});
    }});
  }}
  if (document.readyState === 'loading'){{
    document.addEventListener('DOMContentLoaded', _interceptSphinxForms);
  }} else {{
    _interceptSphinxForms();
  }}

  /* ---- auto-open when URL has ?ls-q= (set by search.html redirect) ---- */
  (function(){{
    var params = new URLSearchParams(window.location.search);
    var lsq = params.get('ls-q');
    if (lsq){{
      var options = new URLSearchParams(params.get('ls-options') || '');
      if (options.has('regex')) cbRegex.checked = options.get('regex') === '1';
      if (options.has('cs')) cbCs.checked = options.get('cs') === '1';
      if (options.has('ww')) cbWw.checked = options.get('ww') === '1';
      var replay = new URLSearchParams();
      ['field', 'limit'].forEach(function(key){{
        if (options.has(key)) replay.set(key, options.get(key));
      }});
      replayOptions = replay.toString();
      if (document.readyState === 'loading'){{
        document.addEventListener('DOMContentLoaded', function(){{ open(lsq); }});
      }} else {{
        setTimeout(function(){{ open(lsq); }}, 0);
      }}
    }}
  }})();

  /* ---- search ---- */
  input.addEventListener('input', function(){{
    _invalidate();
    debTimer = setTimeout(function(){{ _doSearch(input.value.trim()); }}, 300);
  }});

  function _cancel(){{
    if (currentES){{ currentES.close(); currentES = null; }}
    clearTimeout(debTimer);
    clearTimeout(retryTimer);
  }}

  function _invalidate(){{
    _cancel();
    completedSearch = null;
    results.replaceChildren();
    total = 0;
    status.textContent = '';
  }}

  function _searchUrl(q, expected){{
    return '/api/search?q=' + encodeURIComponent(q)
         + '&lang='  + encodeURIComponent(LANG)
         + '&regex=' + (cbRegex.checked ? '1' : '0')
         + '&cs='    + (cbCs.checked    ? '1' : '0')
         + '&ww='    + (cbWw.checked    ? '1' : '0')
         + (replayOptions ? '&' + replayOptions : '')
         + (expected ? '&generation=' + encodeURIComponent(expected) : '');
  }}

  function _doSearch(q, restore, attempt = 0){{
    _invalidate();
    if (!q) return;
    var expected = generation();
    status.textContent = expected ? 'Searching this page version…' : 'Searching…';
    var url = _searchUrl(q, expected);
    var es = new EventSource(url);
    currentES = es;

    es.onmessage = function(evt){{
      if (currentES !== es) return;
      var d = JSON.parse(evt.data);
      if (_searchUrl(input.value.trim(), generation()) !== url || (expected && d.generation !== expected)) {{
        _invalidate();
        return;
      }}
      if (d.hits && d.hits.length){{
        d.hits.forEach(function(h){{ _appendHit(h); }});
      }}
      if (d.error){{
        _invalidate();
        status.textContent = d.error;
        return;
      }}
      if (d.done){{
        completedSearch = url;
        status.textContent = total ? total + ' result' + (total !== 1 ? 's' : '') : 'No results';
        if (!total) results.innerHTML = '<div id="ls-empty">No results for <strong>' + _esc(q) + '</strong></div>';
        if (restore) {{
          if (restore.hit && document.activeElement === document.body) {{
            var next = Array.from(results.querySelectorAll('a')).find(function(link) {{
              return link.dataset.findHit === restore.hit;
            }});
            (next || input).focus({{preventScroll: true}});
          }}
          results.scrollTop = restore.scroll;
        }}
        es.close(); currentES = null;
      }}
    }};

    es.onerror = function(){{
      if (currentES !== es) return;
      _invalidate();
      if (!expected) {{
        status.textContent = 'Search error';
        return;
      }}
      if (attempt >= retryDelays.length) {{
        status.textContent = 'Find unavailable for this page version. Reopen Find to retry.';
        return;
      }}
      status.textContent = 'Waiting for Find for this page version… Retrying…';
      // An expired generation and a broken connection both reach onerror.
      // Never move to another generation until the DOM has applied it.
      retryTimer = setTimeout(function() {{
        if (overlay.style.display === 'flex' && _searchUrl(input.value.trim(), generation()) === url) {{
          _doSearch(q, restore, attempt + 1);
        }}
      }}, retryDelays[attempt]);
    }};
  }}

  function _appendHit(h){{
    total++;
    var li = document.createElement('div');
    li.className = 'ls-hit';
    li.setAttribute('role', 'listitem');

    // Deep-link: page + section anchor + Text Fragment (:~:text=…)
    // Clicking opens the page, scrolls to #section, and the browser
    // highlights the matched span automatically (Chrome/Edge/Safari/Firefox).
    var href = h.fragment_url || (h.html_page + h.section_key);

    // Section label: strip leading /<lang>/ from the page path, keep section
    var pageLabel = (h.html_page || '').replace(/^\\/[^/]+\\//, '');
    var secLabel  = (h.section_key || '').replace(/^#/, '').replace(/-/g, ' ');

    var a = document.createElement('a');
    a.href = href;
    a.title = 'Open page and jump to section';
    a.dataset.findHit = JSON.stringify([h.html_page, h.section_key, h.msgid, h.match_field]);
    a.textContent = pageLabel + (secLabel ? ' › ' + secLabel : '');

    // Breadcrumb: full URL path so the user can see exactly where it lives
    var bc = document.createElement('div');
    bc.className = 'ls-breadcrumb';
    bc.textContent = href.split(':~:')[0];   // strip :~:text= for display

    // Snippet with <mark>…</mark> around the matched span
    var snip = document.createElement('div');
    snip.className = 'ls-snippet';
    snip.innerHTML = h.snippet || '';

    li.appendChild(a);
    li.appendChild(bc);
    li.appendChild(snip);
    results.appendChild(li);
  }}

  function _esc(s){{
    return String(s)
      .replace(/&/g,'&amp;').replace(/</g,'&lt;')
      .replace(/>/g,'&gt;').replace(/"/g,'&quot;');
  }}
}})();
</script>
"""


def _make_livereload_js(token: str, *, paired=False, no_event_source=False) -> str:
    """Return the live-reload JS snippet injected just before </body>.

    `token` is the page's HTML mtime at serve time, baked in as a float. The
    snippet polls /__livereload?path=<this page> once a second; the server
    replies with the current mtime of the matching build/<lang>/… file. When
    that exceeds `token`, the page reloads with the freshly built content.

    A PO edit rebuilds only the documents referencing the changed msgid (via
    the incremental shard build + sphinx-autobuild under `make liveall`), so
    only the affected pages' mtimes advance and only those open tabs reload.
    """
    reload = "location.reload();"
    if paired:
        reload = """var current = new URL(location.href);
                    if (current.searchParams.has('generation')) {
                        current.searchParams.delete('generation');
                        current.searchParams.delete('find-query');
                        current.searchParams.delete('find-options');
                        location.replace(current.href);
                    } else {
                        location.reload();
                    }"""
    compatibility_gate = "if (typeof EventSource === 'function') return;" if no_event_source else ""
    return f"""
<script>
/* live-reload injected by tools/serve_docs.py */
(function () {{
    {compatibility_gate}
    var TOKEN = {token};
    var PATH = location.pathname;
    var DELAY = 1000;
    function poll() {{
        fetch('/__livereload?path=' + encodeURIComponent(PATH),
              {{ cache: 'no-store' }})
            .then(function (r) {{
                if (r.ok && window.ManualConfig) {{
                    window.ManualConfig.observe(r.headers.get('{HttpHeader.MANUAL_CONFIG}'));
                }}
                return r.ok ? r.text() : null;
            }})
            .then(function (t) {{
                if (t !== null && parseFloat(t) > TOKEN) {{
                    {reload}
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

class Route(StrEnum):
    """Fixed URL paths and path prefixes served besides the language trees."""

    LIVERELOAD = "/__livereload"
    API_SEARCH = "/api/search"
    API_GET_CONFIG = "/api/get_config"   # the client configuration document (read-only)
    SHARED_PREFIX = "/shared/"


class QueryParam(StrEnum):
    """Query-string names read from, or written into, browser URLs."""

    GENERATION = "generation"
    FIND_QUERY = "find-query"
    FIND_OPTIONS = "find-options"
    OVERLAY_QUERY = "ls-q"
    OVERLAY_OPTIONS = "ls-options"
    PATH = "path"
    ROUTE = "route"
    FROM = "from"
    TO = "to"


class FindEventKey(StrEnum):
    """JSON keys of /api/search Server-Sent Events, read by the Find overlay."""

    HITS = "hits"
    DONE = "done"
    TOTAL = "total"
    ERROR = "error"
    GENERATION = "generation"


class HitKey(StrEnum):
    """JSON keys of one Find hit, read by the Find overlay."""

    MSGID = "msgid"
    MSGSTR = "msgstr"
    HTML_PAGE = "html_page"
    SECTION_KEY = "section_key"
    FRAGMENT_URL = "fragment_url"
    SNIPPET = "snippet"
    MATCH_FIELD = "match_field"
    SCORE = "score"


URL_SEPARATOR = "/"
INDEX_PAGE = "index.html"
DEFAULT_CONTENT_TYPE = "application/octet-stream"
JAVASCRIPT_CONTENT_TYPE = "text/javascript; charset=utf-8"
JSON_UTF8_CONTENT_TYPE = "application/json; charset=utf-8"
HTML_MEDIA_MARKER = "html"
CHARSET_SUFFIX = "; charset=utf-8"
PAGE_ENCODING = "utf-8"
BODY_CLOSE = "</body>"
SEARCH_PAGE_SUFFIX = "/search.html"
VERSION_SWITCH_SCRIPT = "version_switch.js"
VERSION_SWITCH_ROUTE = "/_static/js/" + VERSION_SWITCH_SCRIPT
TEXT_FRAGMENT_DIRECTIVE = ":~:text="
URL_FRAGMENT_MARK = "#"
URL_QUERY_MARK = "?"
RESTARTING_MESSAGE = "Managed preview is restarting"
# Reload tokens are mtimes written with microsecond precision.
TOKEN_FORMAT = ".6f"
NO_RELOAD_TOKEN = 0.0
SEARCH_UNAVAILABLE_BODY = b'{"error":"search engine not available"}'
# Injected into served pages: where the browser's configuration object reads
# its document. Static pages have no such link and read manual_config.json.
MANUAL_CONFIG_LINK = f'<link rel="manual-config" href="{Route.API_GET_CONFIG}">'


def _first(query, name, default=""):
    """The first value of *name* in a parsed query string, else *default*."""
    return query.get(name, [default])[0]


def _language_of(path, languages):
    """The language whose URL tree contains *path*, else None."""
    for code in languages:
        prefix = URL_SEPARATOR + code
        if path == prefix or path.startswith(prefix + URL_SEPARATOR):
            return code
    return None


def _find_options(request):
    return urllib.parse.urlencode({
        QS_REGEX: int(request.regex), QS_CASE_SENSITIVE: int(request.case_sensitive),
        QS_WHOLE_WORD: int(request.whole_word),
        QS_FIELD: request.field.value, QS_LIMIT: request.limit,
    })


class DocsHandler(BaseHTTPRequestHandler):
    build_dir: str = "build"
    lang_dirs: dict[str, str] = {}   # populated in main(); maps lang code → fs dir
    default_lang: str = "en"
    available_langs: list[str] = ["en"]
    quiet: bool = False
    serving = None
    # Search index constants from ConfigRecord / conf.py (set in main())
    search_index_filename: str = SEARCH_INDEX_FILENAME
    html_builder_name: str = HTML_BUILDER_NAME
    default_language: str = DEFAULT_LANGUAGE
    # The resolved build configuration's client document (its canonical JSON)
    # and fingerprint, set in main(): computed once, never read from disk.
    # Empty: not configured. Fixed for the process; a changed setting is a
    # new launcher invocation, so a new server.
    client_config: bytes = b""
    client_fingerprint: str = ""

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        if self.quiet:
            return
        # Suppress the once-a-second live-reload polls so the console stays
        # readable; real page/asset/search requests are still logged.
        if getattr(self, "path", "").startswith((Route.LIVERELOAD, EVENTS_PATH, FRAGMENT_PATH)):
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
        lang = _language_of(path, self.available_langs)
        if lang is None:
            return None, None

        sub = path[len(URL_SEPARATOR + lang):]  # everything after /<lang>
        if not sub or sub == URL_SEPARATOR:
            sub = URL_SEPARATOR + INDEX_PAGE
        if sub.endswith(URL_SEPARATOR):
            sub += INDEX_PAGE

        base_dir = self.lang_dirs.get(lang) or os.path.join(self.build_dir, lang)
        return lang, os.path.join(base_dir, sub.lstrip(URL_SEPARATOR))

    def _watcher_alive(self) -> bool:
        owner = getattr(self.server, "serving_owner", None)
        return owner is None or os.getppid() == owner

    def do_GET(self) -> None:
        if not self._watcher_alive():
            self.send_error(HTTPStatus.SERVICE_UNAVAILABLE, RESTARTING_MESSAGE)
            return
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        is_external_watch = getattr(self, "stage6_external_watch", False)
        if is_external_watch and path.startswith(Route.SHARED_PREFIX):
            asset = shared_path(self.build_dir, path)
            if asset is None:
                self._send_404()
                return
            ctype, _ = mimetypes.guess_type(str(asset))
            serve_revalidated_asset(self, str(asset), ctype or DEFAULT_CONTENT_TYPE)
            return

        # Redirect root to default language
        if path in ("", URL_SEPARATOR):
            self._redirect(f"/{self.default_lang}/")
            return

        if path in (EVENTS_PATH, FRAGMENT_PATH, SCRIPT_PATH, WORKER_PATH):
            self._handle_live_dom(path, urllib.parse.parse_qs(parsed.query))
            return

        # Live-reload poll endpoint (used by the injected JS snippet)
        if path == Route.LIVERELOAD:
            qs = urllib.parse.parse_qs(parsed.query)
            self._handle_livereload(qs)
            return

        if path == Route.API_GET_CONFIG:
            self._handle_get_config()
            return

        # PO-based search SSE endpoint — language-agnostic route
        if path == Route.API_SEARCH:
            qs = urllib.parse.parse_qs(parsed.query)
            traced = serving_trace.admit(RequestKind.FIND, _first(qs, QS_LANG), self.path,
                                         self.headers.get(HttpHeader.SERVING_TRACE))
            try:
                self._handle_api_search(qs)
            finally:
                serving_trace.complete(traced, None)
            return

        # Detect language from URL prefix
        lang = _language_of(path, self.available_langs)

        if lang is None:
            self._send_404()
            return

        # Legacy local builds still suppress direct requests for this script.
        is_served_switch_script = is_external_watch and path == f"/{lang}{VERSION_SWITCH_ROUTE}"
        if path.endswith(VERSION_SWITCH_SCRIPT) and not is_served_switch_script:
            self._send_404()
            return

        # Intercept Sphinx search.html → redirect to our overlay
        if path.endswith(SEARCH_PAGE_SUFFIX) and _SEARCH_AVAILABLE:
            qs_dict = urllib.parse.parse_qs(parsed.query)
            q = _first(qs_dict, QS_QUERY).strip()
            if q:
                self._redirect(f"/{lang}/?{QueryParam.OVERLAY_QUERY}={urllib.parse.quote(q)}")
                return

        # Map URL path to filesystem path (use per-lang dir, may differ from build_dir/lang)
        _, fs_path = self._url_to_fs(path)

        ctype, _ = mimetypes.guess_type(fs_path)
        ctype = ctype or DEFAULT_CONTENT_TYPE
        is_html = HTML_MEDIA_MARKER in ctype
        if self.serving is not None and is_html:
            if lang not in self.serving.languages:
                self._send_404()
                return
            qs = urllib.parse.parse_qs(parsed.query)
            traced = serving_trace.admit(RequestKind.HTML, lang, path, self.headers.get(HttpHeader.SERVING_TRACE))
            try:
                self._serve_managed_page(lang, fs_path, ctype, qs)
            finally:
                serving_trace.complete(traced, None)
            return

        if self._serve_generation_resource(lang, fs_path, ctype):
            return

        if not os.path.isfile(fs_path):
            self._send_404()
            return

        if is_html:
            self._serve_html(fs_path, lang, ctype)
        else:
            serve_revalidated_asset(self, fs_path, ctype)

    def _serve_generation_resource(self, lang: str, fs_path: str | None, ctype: str) -> bool:
        """Serve a managed language's generation resource (``reading_hints.json``) from its published view.

        While a native render is unpublished, the resource the visible HTML was
        rendered with comes from the native snapshot, with the ETag of the file
        it was copied from (``ServingState.generation_resource``). Returns
        whether *fs_path* was such a resource (answered, 404 included); any
        other file, or an unmanaged server, is left to the caller.
        """
        if fs_path is None or self.serving is None or lang not in self.serving.languages:
            return False
        resource: PublishedResource | None
        try:
            resource = self.serving.generation_resource(lang, fs_path)
        except OSError:
            self._send_404()
            return True
        if resource is None:
            return False
        with resource.stream:
            send_revalidated(self, resource.stream, ctype, resource.stamp)
        return True

    def _serve_managed_page(self, lang, fs_path, ctype, qs) -> None:
        try:
            generation, token, raw = self.serving.page(lang, fs_path, _first(qs, QueryParam.GENERATION, None))
        except ExpiredGeneration:
            self._expired_result(lang, _first(qs, QueryParam.FIND_QUERY), _first(qs, QueryParam.FIND_OPTIONS))
            return
        except ValueError:
            self._send_404()
            return
        if not self._watcher_alive():
            self.send_error(HTTPStatus.SERVICE_UNAVAILABLE, RESTARTING_MESSAGE)
            return
        if raw is None:
            self.send_response(HTTPStatus.NOT_FOUND)
            self.send_header(GENERATION_HEADER, generation)
            self.end_headers()
            return
        self._serve_html(fs_path, lang, ctype, page=(generation, token, raw))

    # ------------------------------------------------------------------
    def _handle_live_dom(self, path, query):
        has_live_dom = self.serving is not None and self.serving.dom
        if not has_live_dom:
            self._send_404()
            return
        if path == SCRIPT_PATH:
            self._send_live_dom(HTTPStatus.OK, self.server.dom_script, JAVASCRIPT_CONTENT_TYPE)
            return
        if path == WORKER_PATH:
            self._send_live_dom(HTTPStatus.OK, self.server.dom_worker, JAVASCRIPT_CONTENT_TYPE)
            return
        language = _first(query, QS_LANG)
        is_multiplexed_stream = path == EVENTS_PATH and language == ALL_LANGUAGES
        if language not in self.serving.languages and not is_multiplexed_stream:
            self._send_404()
            return
        if path == EVENTS_PATH:
            previous = self.headers.get(HttpHeader.LAST_EVENT_ID) or _first(query, QueryParam.GENERATION)
            self.dom_detached = self.server.dom_streams.attach(self, language, previous)
            return

        route = _first(query, QueryParam.ROUTE)
        route_language, page = self._url_to_fs(route)
        if route_language != language:
            self._send_404()
            return
        try:
            status, body = self.serving.dom_fragment(
                language, page, _first(query, QueryParam.FROM), _first(query, QueryParam.TO))
        except (KeyError, ValueError):
            self._send_404()
            return
        if status == HTTPStatus.OK:
            body[DomPayloadKey.ROUTE] = route
        self._send_live_dom(status, json.dumps(body, ensure_ascii=False).encode(PAGE_ENCODING),
                            JSON_UTF8_CONTENT_TYPE, body.get(DomPayloadKey.TO) or body[DomPayloadKey.GENERATION])

    def _send_live_dom(self, status, data, mime, generation=None):
        self.send_response(status)
        self.send_header(HttpHeader.CACHE_CONTROL, CacheDirective.NO_STORE)
        self.send_header(HttpHeader.CONTENT_TYPE, mime)
        self.send_header(HttpHeader.CONTENT_LENGTH, str(len(data)))
        if generation is not None:
            self.send_header(GENERATION_HEADER, generation)
        self.end_headers()
        self.wfile.write(data)

    def _handle_livereload(self, qs: dict) -> None:
        """Reply with the current mtime of the page named in ?path=.

        The injected JS passes its own location.pathname; we resolve it to the
        same build/<lang>/… file do_GET would serve and return that file's
        mtime as plain text. A missing file yields 0 so a mid-rebuild blip
        never triggers a spurious reload (the JS only reloads on a strict
        increase over the baseline baked into the page).
        """
        target = _first(qs, QueryParam.PATH).split(URL_QUERY_MARK)[0].split(URL_FRAGMENT_MARK)[0]
        mtime = NO_RELOAD_TOKEN
        if target:
            lang, fs_path = self._url_to_fs(target)
            if fs_path and self.serving is not None:
                try:
                    if lang not in self.serving.languages:
                        raise ValueError("Language is not in the managed serving view")
                    mtime = self.serving.page_token(lang, fs_path)
                except (OSError, ValueError):
                    mtime = NO_RELOAD_TOKEN
            elif fs_path and os.path.isfile(fs_path):
                try:
                    mtime = os.path.getmtime(fs_path)
                except OSError:
                    mtime = NO_RELOAD_TOKEN

        if mtime and getattr(self, "stage6_external_watch", False):
            mtime = max(mtime, resource_token(self.build_dir, lang))
        body = f"{mtime:{TOKEN_FORMAT}}".encode()
        self.send_response(HTTPStatus.OK)
        self.send_header(HttpHeader.CONTENT_TYPE, ContentType.PLAIN_TEXT)
        self.send_header(HttpHeader.CONTENT_LENGTH, str(len(body)))
        self.send_header(HttpHeader.CACHE_CONTROL, CacheDirective.NO_STORE)
        if self.client_config:
            # Poll-mode pages learn of a configuration change after a restart
            # from this header (``ManualConfig.observe``).
            self.send_header(HttpHeader.MANUAL_CONFIG, self.client_fingerprint)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _handle_get_config(self) -> None:
        """Answer ``GET /api/get_config`` with the client configuration document.

        The body is :meth:`MultiLanguageBuildConfig.client_document` of the
        resolved configuration, held in memory. It carries a weak ETag of the
        client fingerprint and ``Cache-Control: no-cache``, as HTTP/1.1 so a browser
        revalidates it (:func:`send_revalidatable_status`); a request whose
        ``If-None-Match`` names it gets ``304`` without a body. The query string
        is ignored and the answer is the same for every language. A server
        started without a configuration answers ``404``. Only GET is defined, so
        every other method is answered ``501`` by the base handler.
        """
        if not self.client_config:
            self._send_404()
            return
        tag = f'"{self.client_fingerprint}"'
        unchanged = etag_matches(self.headers, tag)
        send_revalidatable_status(self, HTTPStatus.NOT_MODIFIED if unchanged else HTTPStatus.OK)
        self.send_header(HttpHeader.ETAG, WEAK_ETAG_PREFIX + tag)
        self.send_header(HttpHeader.CACHE_CONTROL, CacheDirective.NO_CACHE)
        if not unchanged:
            self.send_header(HttpHeader.CONTENT_TYPE, JSON_UTF8_CONTENT_TYPE)
            self.send_header(HttpHeader.CONTENT_LENGTH, str(len(self.client_config)))
        self.end_headers()
        if not unchanged:
            try:
                self.wfile.write(self.client_config)
            except (BrokenPipeError, ConnectionResetError):
                pass

    # ------------------------------------------------------------------
    def _handle_api_search(self, qs: dict) -> None:
        """SSE endpoint: /api/search?q=…&lang=…&mode=…&field=…&limit=…

        Streams ``data: {"hits":[…]}`` events as worker batches complete,
        then a final ``data: {"done":true,"total":N}`` sentinel.
        """
        if not _SEARCH_AVAILABLE:
            self.send_response(HTTPStatus.SERVICE_UNAVAILABLE)
            self.send_header(HttpHeader.CONTENT_TYPE, ContentType.JSON)
            self.end_headers()
            self.wfile.write(SEARCH_UNAVAILABLE_BODY)
            return

        req = SearchRequest.from_qs(qs)
        # Source language (English) has no translation: its index carries empty
        # msgstr, so search must run on msgid only. (SearchRequest is frozen.)
        is_source_language = req.lang == self.default_language
        if is_source_language:
            req = dataclasses.replace(req, field=SearchField.MSGID)
        build_dir = Path(self.build_dir)
        view = None
        if self.serving is not None:
            if req.lang not in self.serving.languages:
                self._send_404()
                return
            try:
                view = self.serving.search_view(req.lang, _first(qs, QueryParam.GENERATION, None))
            except ExpiredGeneration:
                self._expired_result(req.lang, req.query, _find_options(req))
                return

        self.send_response(HTTPStatus.OK)
        if view is not None:
            self.send_header(GENERATION_HEADER, view.revision)
        self.send_header(HttpHeader.CONTENT_TYPE, ContentType.EVENT_STREAM)
        self.send_header(HttpHeader.CACHE_CONTROL, CacheDirective.NO_CACHE)
        self.send_header(HttpHeader.ACCEL_BUFFERING, ACCEL_BUFFERING_OFF)
        self.send_header(HttpHeader.ALLOW_ORIGIN, ANY_ORIGIN)
        self.end_headers()

        def send(data: dict) -> bool:
            if view is not None:
                data[FindEventKey.GENERATION] = view.revision
            try:
                self.wfile.write(
                    f"data: {json.dumps(data, ensure_ascii=False)}\n\n".encode(PAGE_ENCODING)
                )
                self.wfile.flush()
                return True
            except (BrokenPipeError, ConnectionResetError, OSError):
                return False

        if not req.query:
            send({FindEventKey.DONE: True, FindEventKey.TOTAL: 0})
            return

        if view is not None:
            batches = view.index.search(req)
        else:
            idx = load_index_for(build_dir, req.lang, self.search_index_filename,
                                 self.html_builder_name, self.default_language)
            if idx is None:
                send({FindEventKey.ERROR: f"index not found for lang={req.lang}",
                      FindEventKey.DONE: True, FindEventKey.TOTAL: 0})
                return
            batches = run_parallel_search(idx, req)

        _logger.debug("api/search query=%r lang=%s regex=%s cs=%s ww=%s",
                      req.query, req.lang, req.regex, req.case_sensitive, req.whole_word)
        total = 0
        try:
            # Collect all hits so we can sort by score (exact-phrase / msgstr first).
            # Search is typically < 200 ms so collecting before sending is fine.
            all_hits = []
            for hits in batches:
                all_hits.extend(hits)
            all_hits.sort(key=lambda h: h.score, reverse=True)

            # Deduplicate by fragment_url so the same page+section is not listed twice.
            seen_urls: set[str] = set()
            deduped = []
            for h in all_hits:
                key = h.fragment_url or (h.html_page + h.section_key)
                if key not in seen_urls:
                    seen_urls.add(key)
                    deduped.append(h)

            serving_trace.mark_current(TraceEvent.COMPUTED, hits=len(deduped))
            payload = [
                {
                    HitKey.MSGID:       h.msgid,
                    HitKey.MSGSTR:      h.msgstr,
                    HitKey.HTML_PAGE:   h.html_page,
                    HitKey.SECTION_KEY: h.section_key,
                    HitKey.FRAGMENT_URL:h.fragment_url,
                    HitKey.SNIPPET:     h.snippet,
                    HitKey.MATCH_FIELD: h.match_field,
                    HitKey.SCORE:       h.score,
                }
                for h in deduped
            ]
            if view is not None:
                query = urllib.parse.urlencode({QueryParam.GENERATION: view.revision,
                                                QueryParam.FIND_QUERY: req.query,
                                                QueryParam.FIND_OPTIONS: _find_options(req)})
                for item in payload:
                    link = urllib.parse.urlsplit(item[HitKey.HTML_PAGE])
                    _, text_fragment, highlight = item[HitKey.FRAGMENT_URL].partition(TEXT_FRAGMENT_DIRECTIVE)
                    fragment = (item[HitKey.SECTION_KEY].removeprefix(URL_FRAGMENT_MARK)
                                + text_fragment + highlight)
                    item[HitKey.FRAGMENT_URL] = link._replace(query=query, fragment=fragment).geturl()
            if payload:
                was_sent = send({FindEventKey.HITS: payload})
                if not was_sent:
                    return
            total = len(deduped)
        except Exception as exc:
            _logger.error("api/search error: %s", exc, exc_info=exc)
            send({FindEventKey.ERROR: str(exc), FindEventKey.DONE: True, FindEventKey.TOTAL: total})
            return

        send({FindEventKey.DONE: True, FindEventKey.TOTAL: total})

    # ------------------------------------------------------------------
    def _redirect(self, location: str) -> None:
        self.send_response(HTTPStatus.FOUND)
        self.send_header(HttpHeader.LOCATION, location)
        self.end_headers()

    def _send_404(self) -> None:
        self.send_response(HTTPStatus.NOT_FOUND)
        self.end_headers()

    def _expired_result(self, language, query, options):
        href = f"/{language}/?" + urllib.parse.urlencode({QueryParam.OVERLAY_QUERY: query,
                                                          QueryParam.OVERLAY_OPTIONS: options})
        body = (f'<p>These Find results are from an older version of the page.</p>'
                f'<p><a href="{escape(href, quote=True)}">Refresh Find results</a></p>').encode()
        self.send_response(HTTPStatus.CONFLICT)
        self.send_header(HttpHeader.CONTENT_TYPE, ContentType.HTML)
        self.send_header(HttpHeader.CONTENT_LENGTH, str(len(body)))
        self.send_header(HttpHeader.CACHE_CONTROL, CacheDirective.NO_STORE)
        self.end_headers()
        self.wfile.write(body)

    def _serve_html(self, fs_path: str, lang: str, ctype: str, *, page=None) -> None:
        resource_version = None
        if getattr(self, "stage6_external_watch", False):
            resource_version = resource_token(self.build_dir, lang)
        if page is None:
            generation = None
            with open(fs_path, "rb") as fh:
                # Match the reload token to the bytes opened for this request.
                token = os.fstat(fh.fileno()).st_mtime
                raw = fh.read()
        else:
            generation, token, raw = page
        text = _UPSTREAM_SWITCH_SCRIPT.sub("", raw.decode(PAGE_ENCODING, errors="replace"))

        # Inject lang-switcher + search UI + live-reload before </body>
        snippet = _make_lang_switcher_js(lang, self.available_langs)
        if self.client_config:
            snippet += MANUAL_CONFIG_LINK
        if _SEARCH_AVAILABLE:
            snippet += _make_search_ui_snippet(lang)
        if resource_version is not None:
            token = max(token, resource_version)
        has_live_dom = generation is not None and self.serving.dom
        if has_live_dom:
            route = urllib.parse.unquote(urllib.parse.urlsplit(self.path).path)
            snippet += (
                f'<script defer src="{SCRIPT_PATH}" data-generation="{escape(generation, quote=True)}"'
                f' data-language="{escape(lang, quote=True)}" data-route="{escape(route, quote=True)}"></script>'
            )
            snippet += _make_livereload_js(f"{token:{TOKEN_FORMAT}}", paired=True, no_event_source=True)
        else:
            snippet += _make_livereload_js(f"{token:{TOKEN_FORMAT}}", paired=generation is not None)
        idx = text.lower().rfind(BODY_CLOSE)
        if idx >= 0:
            text = text[:idx] + snippet + text[idx:]
        else:
            text += snippet

        data = text.encode(PAGE_ENCODING)
        self.send_response(HTTPStatus.OK)
        if generation is not None:
            self.send_header(GENERATION_HEADER, generation)
            self.send_header(HttpHeader.CACHE_CONTROL, CacheDirective.NO_STORE)
        self.send_header(HttpHeader.CONTENT_TYPE, f"{ctype}{CHARSET_SUFFIX}")
        self.send_header(HttpHeader.CONTENT_LENGTH, str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass


# ---------------------------------------------------------------------------
# Thread-pool HTTP server
# ---------------------------------------------------------------------------

# Seconds a connection may stay idle under the managed watcher.
MANAGED_CONNECTION_TIMEOUT_SECONDS = 8

class ThreadedHTTPServer(HTTPServer):
    """HTTPServer that handles each request in a bounded thread pool."""

    def __init__(
        self,
        server_address: tuple[str, int],
        RequestHandlerClass: type,
        max_workers: int = 2,
        *,
        serving_owner: int | None = None,
    ) -> None:
        # Own state first: a failed bind makes socketserver call server_close() from super().__init__ (CP8 C5 F2).
        self.serving_owner = serving_owner
        self._pool = ThreadPoolExecutor(max_workers=max_workers)
        self.dom_streams = None
        super().__init__(server_address, RequestHandlerClass)

    def finish_request(self, request, client_address):
        handler = self.RequestHandlerClass(request, client_address, self)
        return getattr(handler, "dom_detached", False)

    def get_request(self):
        connection, address = super().get_request()
        if self.serving_owner is not None:
            connection.settimeout(MANAGED_CONNECTION_TIMEOUT_SECONDS)
        return connection, address

    def service_actions(self) -> None:
        # A killed coordinator cannot keep its resident view aligned with disk.
        has_lost_owner = self.serving_owner is not None and os.getppid() != self.serving_owner
        if has_lost_owner:
            raise KeyboardInterrupt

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
        is_detached_stream = not exc and isinstance(future, Future) and future.result()
        if is_detached_stream:
            # The SSE worker owns a duplicate socket. TCP shutdown would
            # also terminate that stream, so release this descriptor only.
            request.close()
        else:
            self.shutdown_request(request)  # type: ignore[arg-type]

    def server_close(self) -> None:
        super().server_close()
        # Let active requests release the search pool before shutting it down.
        self._pool.shutdown(wait=True)
        if self.dom_streams is not None:
            self.dom_streams.close()


# ---------------------------------------------------------------------------
# Process helpers
# ---------------------------------------------------------------------------

class ExitCode(IntEnum):
    OK = 0
    FAILURE = 1
    CONFIGURATION_ERROR = 2


# Port release: polls and seconds between them.
PORT_RELEASE_POLLS = 20
PORT_RELEASE_INTERVAL_SECONDS = 0.25
STATE_FILENAME = ".serve_docs_opts"
RELOAD_MARKER_PREFIX = ".serve_docs_reload."
MARKER_ENCODING = "ascii"
# A reload marker (RELOAD_MARKER_PREFIX + port) or its write staged by replace_file
# (+ ".<pid of the writer>." + durability's TEMPORARY_SUFFIX): the names the stale-marker
# sweep owns (CP8 C5 L3c, FS-1). ASCII digits only ([0-9], not \d).
_RELOAD_MARKER_NAME = re.compile(re.escape(RELOAD_MARKER_PREFIX)
                                 + r'[0-9]+(?:\.(?P<writer>[0-9]+)\.' + TEMPORARY_SUFFIX + ')?')
# Startup options dropped when the server re-executes itself in place.
STARTUP_ONLY_OPTIONS = frozenset({"--restart", "--open"})
# Worker threads: the CPU count less two, at least two.
MIN_WORKERS = 2
RESERVED_CPUS = 2
FALLBACK_CPU_COUNT = 4
# A state-file line is "<option> <value>".
STATE_FIELDS = 2

def inherited_session_lock(build_dir: Path) -> tuple[int, ...]:
    """The session lock of *build_dir* this server inherited from a managed one-shot (M11-F2), as ``pass_fds``.

    The launcher passes the descriptor itself (``pass_fds`` keeps its number) and names it in
    ``ENV_SESSION_LOCK_FD``; the server hands that same open file description to every child that writes the
    root, so the lock stays held until the last of them exits. It is never opened again: a new open would carry
    no lock. Empty when unmanaged (no variable), and when the descriptor is not open or is not *build_dir*'s lock
    file (a stale or foreign value), so nothing else is ever passed on.
    """
    value = os.environ.get(ENV_SESSION_LOCK_FD, "")
    if not value.isdigit():
        return ()
    try:
        held = os.fstat(int(value))
        lock_file = (build_dir / SESSION_LOCK).stat()
    except OSError:
        return ()
    is_this_lock = (held.st_dev, held.st_ino) == (lock_file.st_dev, lock_file.st_ino)
    return (int(value),) if is_this_lock else ()


def _find_pids(port: int) -> list[int]:
    try:
        r = subprocess.run(
            ["lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN"],
            capture_output=True, text=True, check=False,
        )
        pids = (parse_process_id(field) for field in r.stdout.split())
        return [pid for pid in pids if pid is not None]
    except Exception:
        return []


def _kill_pids(pids: list[int]) -> None:
    for pid in pids:
        try:
            os.kill(pid, signal.SIGTERM)
            _logger.info("Terminated pid %s", pid)
        except ProcessLookupError:
            pass


def _wait_for_port_release(port: int) -> bool:
    """Wait briefly for terminated listeners to release *port*."""
    for _ in range(PORT_RELEASE_POLLS):
        if not _find_pids(port):
            return True
        time.sleep(PORT_RELEASE_INTERVAL_SECONDS)
    return False


class _ReloadServer(Exception):
    """Unwind the HTTP loop so the server can replace itself in place."""


def _request_reload(_signum: int, _frame: object) -> None:
    raise _ReloadServer


def _request_stop(_signum: int, _frame: object) -> None:
    raise KeyboardInterrupt


def _reload_listener(marker: Path, port: int, listeners: list[int]) -> None:
    """Signal only a listener that registered support for in-place reload."""
    try:
        pid = parse_process_id(marker.read_text(encoding=MARKER_ENCODING))
    except (OSError, ValueError):
        pid = None
    can_reload = pid is not None and pid in listeners and hasattr(signal, "SIGHUP")
    if not can_reload:
        sys.exit(f"Port {port} has no reload-capable server for this build. "
                 "The existing server and rebuilders were left running.")
    os.kill(pid, signal.SIGHUP)
    print(f"Requested server-only restart on port {port} (PID {pid}).")


def _write_reload_marker(marker: Path) -> None:
    """Publish this listener's PID in *marker* atomically, so a reader never sees a partial PID.

    The write is staged under a name that carries this process's id, so a
    write killed before its rename is recognised by :func:`discard_stale_reload_markers`.
    It is the project's one atomic replacement, durable as by default: it runs once
    per listener start or in-place restart, so no rename needs its own catalogue entry.
    """
    pid = os.getpid()
    replace_file(marker, str(pid).encode(MARKER_ENCODING), mode=OPEN_FILE_MODE, prefix=f"{marker.name}.{pid}.")


def discard_stale_reload_markers(directory: Path) -> list[Path]:
    """Remove the reload markers in *directory* whose listener no longer runs; return them (CP8 C5 L3c, FS-1).

    A listener killed with SIGKILL leaves its marker, and listeners on other
    ports never replace it. Ownership: a regular file of this user named as a
    marker or a staged marker write (``_RELOAD_MARKER_NAME``); a link or another
    user's file stays. Liveness: the process the marker names (its content, or
    the writer id in a staged name) no longer exists (``common.scratch.process_exists``,
    ``True`` when that cannot be told). A marker whose content, or a staged name
    whose writer field, is not a process id (:func:`common.scratch.parse_process_id`) stays and is
    reported: no live writer leaves a partial one, so it is not ours to judge.
    Liveness is a probe of this host's process table: a build directory shared
    with listeners on another host or in another PID namespace is not supported
    (the limitation of every ``process_exists`` owner; review-l3c1 R-7).

    A marker replaced between its read and its removal (a new listener on that
    port) is kept: the removal happens only while the name still holds the file
    that was read. The window between that check and the unlink remains.
    """
    removed = []
    for path in sorted(directory.glob(RELOAD_MARKER_PREFIX + "*")):
        named = _RELOAD_MARKER_NAME.fullmatch(path.name)
        if named is None:
            continue
        try:
            info = path.lstat()
        except FileNotFoundError:
            continue
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            continue
        if named["writer"] is not None:
            owner = parse_process_id(named["writer"])
        else:
            try:
                owner = parse_process_id(path.read_text(encoding=MARKER_ENCODING))
            except FileNotFoundError:
                continue
            except (OSError, ValueError):
                owner = None
        if owner is None:
            _logger.warning("Reload marker kept: no process id in %s", path)
            continue
        if process_exists(owner):
            continue
        try:
            current = path.lstat()
        except FileNotFoundError:
            continue
        if (current.st_ino, current.st_mtime_ns) != (info.st_ino, info.st_mtime_ns):
            continue  # replaced since it was read
        path.unlink(missing_ok=True)
        removed.append(path)
    if removed:
        _logger.info("Removed %d stale reload marker(s) in %s", len(removed), directory)
    return removed


def _serve_until_stopped(server: ThreadedHTTPServer, marker: Path, live: bool, *, resident=False) -> None:
    """Advertise reload support only while a liveall HTTP listener is ready."""
    reload_supported = live and hasattr(signal, "SIGHUP")
    reload_requested = False
    previous_term = signal.signal(signal.SIGTERM, _request_stop)
    previous_hup = None
    try:
        if reload_supported:
            previous_hup = signal.signal(signal.SIGHUP, _request_reload)
            discard_stale_reload_markers(marker.parent)
            _write_reload_marker(marker)
        while True:
            try:
                server.serve_forever()
                break
            except _ReloadServer:
                if not resident:
                    reload_requested = True
                    break
                # Restart the serving loop without losing the committed view.
                _write_reload_marker(marker)
    except KeyboardInterrupt:
        _logger.info("Shutting down.")
    finally:
        try:
            server.server_close()
            if _SEARCH_AVAILABLE:
                shutdown_pool()
        finally:
            signal.signal(signal.SIGTERM, previous_term)
            if previous_hup is not None:
                signal.signal(signal.SIGHUP, previous_hup)
                marker.unlink(missing_ok=True)
    if reload_requested:
        # Keep the PID that liveall is waiting on, and keep the original
        # build configuration. Skip the startup port-kill and browser launch.
        args = [arg for arg in sys.argv if arg not in STARTUP_ONLY_OPTIONS]
        os.execv(sys.executable, [sys.executable, *args])


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

from common.build_config import (  # type: ignore[import-not-found]  # noqa: E402
    BuildConfigError,
    MultiLanguageBuildConfig,
)
# The state file replayed by ``--resume`` stores BUILD_DIR, LANGS, PORT and HOST.
from common.build_commands import ToolOption  # type: ignore[import-not-found]  # noqa: E402


def main() -> None:
    """Parse the command line and serve, restart, reload, kill or resume the documentation server.

    On a normal start the effective options are written to the state file
    (``ToolOption.BUILD_DIR``, ``LANGS``, ``PORT`` and ``HOST`` as keys) that
    ``--resume`` replays.

    :raises SystemExit: with ``ExitCode.CONFIGURATION_ERROR`` on an invalid
        build configuration, ``ExitCode.FAILURE`` when the port cannot be
        freed or the server fails, ``ExitCode.OK`` after ``--kill``.
    """
    configure_process_logging()
    if _SEARCH_IMPORT_ERROR is not None:
        _logger.warning("PO search engine not available: %s", _SEARCH_IMPORT_ERROR)
    # Resolve project root (two levels up from this script: tools/ → project/)
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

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
                        "When a PO file changes, rebuild only the search index, "
                        "not HTML. Use under 'make liveall', where sphinx-autobuild "
                        "already rebuilds HTML — this avoids a double build."
                    ))
    ap.add_argument("--serving-socket", help=argparse.SUPPRESS)
    ap.add_argument("--serving-owner", type=int, help=argparse.SUPPRESS)
    ap.add_argument("--stage6-external-watch", action="store_true",
                    help="Stage 6 owns resource and PO events; no duplicate PO watcher")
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
    args = ap.parse_args()
    is_foreign_owner = bool(args.serving_socket) and args.serving_owner != os.getppid()
    if is_foreign_owner:
        ap.error("Synchronized Find must be started by its managed watcher")

    # --resume: load last-saved options from the state file, then restart.
    if args.resume:
        _default_state = os.path.join(
            args.build_dir if args.build_dir else os.path.join(project_root, "build"),
            STATE_FILENAME,
        )
        if os.path.isfile(_default_state):
            _saved: dict[str, str] = {}
            with open(_default_state) as _sf:
                for _line in _sf:
                    _parts = _line.strip().split(None, 1)
                    if len(_parts) == STATE_FIELDS:
                        _saved[_parts[0]] = _parts[1]
            if ToolOption.BUILD_DIR in _saved:
                args.build_dir = _saved[ToolOption.BUILD_DIR]
            if ToolOption.LANGS in _saved:
                args.langs = _saved[ToolOption.LANGS]
            if ToolOption.PORT in _saved:
                try:
                    args.port = int(_saved[ToolOption.PORT])
                except ValueError:
                    pass
            if ToolOption.HOST in _saved:
                args.host = _saved[ToolOption.HOST]
        else:
            _logger.warning("No state file found at %s; using current defaults.", _default_state)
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
        _logger.error("serve_docs: %s", exc)
        sys.exit(ExitCode.CONFIGURATION_ERROR)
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
    reload_marker = Path(args.build_dir) / f"{RELOAD_MARKER_PREFIX}{args.port}"
    if args.reload:
        _reload_listener(reload_marker, args.port, existing)
        return
    if existing:
        if args.kill:
            _kill_pids(existing)
            if not _wait_for_port_release(args.port):
                _logger.error("Port %s still in use; aborting.", args.port)
                sys.exit(ExitCode.FAILURE)
            if not args.quiet:
                _logger.info("Killed. Exiting.")
            sys.exit(ExitCode.OK)
        if args.restart:
            _kill_pids(existing)
            if not _wait_for_port_release(args.port):
                _logger.error("Port %s still in use; aborting.", args.port)
                sys.exit(ExitCode.FAILURE)
        else:
            _logger.error(
                "Port %s is already in use. Use --kill or --restart.", args.port
            )
            sys.exit(ExitCode.FAILURE)
    elif args.kill:
        if not args.quiet:
            _logger.info("No process listening on %s:%s", args.host, args.port)
        sys.exit(ExitCode.OK)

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
            _logger.info(
                "No build/%s/ found; falling back to build/html/ for /%s/"
                " — run 'make build' for full multi-lang support.",
                lang, lang,
            )
        else:
            lang_dirs[lang] = dedicated  # will 404; listed in warning below
            truly_missing.append(lang)
    if truly_missing:
        _logger.warning(
            "Missing build output for: %s — run 'make build' first.",
            " ".join(truly_missing),
        )

    # Configure handler class
    DocsHandler.build_dir = args.build_dir
    DocsHandler.lang_dirs = lang_dirs
    DocsHandler.default_lang = default_lang
    DocsHandler.available_langs = available
    DocsHandler.quiet = args.quiet
    DocsHandler.stage6_external_watch = args.stage6_external_watch
    DocsHandler.client_config = canonical_json(build_config.client_document())
    DocsHandler.client_fingerprint = build_config.client_fingerprint()

    workers = max(MIN_WORKERS, (os.cpu_count() or FALLBACK_CPU_COUNT) - RESERVED_CPUS)
    try:
        server = ThreadedHTTPServer((args.host, args.port), DocsHandler,
                                    max_workers=workers, serving_owner=args.serving_owner)
    except OSError as exc:
        _logger.error("Cannot bind to %s:%s — %s", args.host, args.port, exc)
        sys.exit(ExitCode.FAILURE)
    _logger.info("Thread pool: %d workers (cpu_count - 2)", workers)

    # Persist effective options so 'make restart' can replay them without
    # the caller needing to repeat --langs / --port / --host / --build-dir.
    _state_path = os.path.join(args.build_dir, STATE_FILENAME)
    try:
        with open(_state_path, "w") as _sf:
            _sf.write(
                f"{ToolOption.BUILD_DIR} {args.build_dir}\n"
                f"{ToolOption.LANGS} {' '.join(built)}\n"
                f"{ToolOption.PORT} {args.port}\n"
                f"{ToolOption.HOST} {args.host}\n"
            )
    except OSError:
        pass  # non-fatal; restart will fall back to Makefile defaults

    # Project-level search settings: tools/common/constants.py is the single
    # owner (conf.py consumes the same names), so no scrape of conf.py here.
    _search_index_filename = SEARCH_INDEX_FILENAME
    _html_builder_name = HTML_BUILDER_NAME
    _default_language = DEFAULT_LANGUAGE

    # Pre-warm the PO search index and start PO file watchers
    if _SEARCH_AVAILABLE:
        build_dir_path = Path(args.build_dir)

        DocsHandler.search_index_filename = _search_index_filename
        DocsHandler.html_builder_name = _html_builder_name
        DocsHandler.default_language = _default_language

        for lang in (() if args.serving_socket else available):
            # Pre-warm: load index into cache before first request
            threading.Thread(
                target=prewarm,
                args=(build_dir_path, lang),
                kwargs={
                    "index_filename": _search_index_filename,
                    "html_builder_name": _html_builder_name,
                    "default_language": _default_language,
                },
                name=f"search-prewarm-{lang}",
                daemon=True,
            ).start()

        # MultiPOWatcher: single thread watching ALL locale/<lang>/blender_manual.po
        # rebuild_html=False under 'make liveall' — sphinx-autobuild already
        # rebuilds HTML there, so the watcher only refreshes the search index.
        if not args.stage6_external_watch:
            MultiPOWatcher(
                project_root=Path(project_root),
                build_dir=build_dir_path,
                invalidate=invalidate_cache,
                rebuild_html=not args.no_search_html_rebuild,
                build_config=build_config,
                writer_fds=inherited_session_lock(build_dir_path),
            ).start()
            _logger.info("MultiPOWatcher started (watching all languages, rebuild_html=%s)",
                         not args.no_search_html_rebuild)
        else:
            _logger.info("Stage 6: PO watcher disabled; live coordinator owns events")

    base_url = f"http://{args.host}:{args.port}"
    _logger.info("Serving Blender manual at %s", base_url)
    for lang in available:
        _logger.info("  %s  →  %s/%s/", LANG_NAMES.get(lang, lang), base_url, lang)
    if _SEARCH_AVAILABLE:
        _logger.info("  Search: %s/api/search?q=…&lang=vi&mode=regex", base_url)
    _logger.info("Live-reload on: edited pages refresh automatically after rebuild.")
    _logger.info("Press Ctrl-C to stop.")

    if args.open:
        webbrowser.open(f"{base_url}/{default_lang}/")

    if args.serving_socket:
        from livehtml.serving import ServingState, serving_control

        has_managed_find = args.stage6_external_watch and _SEARCH_AVAILABLE
        if not has_managed_find:
            raise RuntimeError("Synchronized Find requires the managed watcher and Find")
        # Live DOM updates are part of synchronized serving (CP8 C5c folded their switch into MIHR).
        state = ServingState(Path(args.build_dir), {lang: lang_dirs[lang] for lang in built}, dom=True)
        DocsHandler.serving = state
        server.dom_script = (Path(_TOOLS_DIR) / "live_dom.js").read_bytes()
        server.dom_worker = (Path(_TOOLS_DIR) / "live_dom_worker.js").read_bytes()
        server.dom_streams = DomStreams(state)
        with serving_control(args.serving_socket, state):
            _serve_until_stopped(server, reload_marker, args.no_search_html_rebuild, resident=True)
    else:
        _serve_until_stopped(server, reload_marker, args.no_search_html_rebuild)


if __name__ == "__main__":
    main()
