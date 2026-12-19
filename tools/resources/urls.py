"""Rewrite common resource URLs in English pages of the managed Manual build."""
import json
from pathlib import Path
import posixpath
import re
from urllib.parse import unquote, urlsplit, urlunsplit

from common.constants import DEFAULT_LANGUAGE, HTML_SUFFIX, SHARED_ASSETS_DIRNAME
from resources.resource_names import DIRECT_COMMON_FILENAME

# Page-context entries this hook rewrites.
PATHTO = 'pathto'
BODY = 'body'
RESOURCE_URL_KEYS = ('logo_url', 'favicon_url')
TAG_HELPER_KEYS = ('css_tag', 'js_tag')
_SHARED_FROM_LANGUAGE = '../' + SHARED_ASSETS_DIRNAME + '/'
# ATTR groups: attribute prefix, quote, URL value.
_ATTR_PREFIX, _ATTR_QUOTE, _ATTR_VALUE = 1, 2, 3

ATTR = re.compile(r'''(\b(?:src|href)\s*=\s*)(["'])(.*?)\2''', re.I)


def direct_url(value, page, common):
    """Return *value* rewritten to point into the shared assets directory when it names a common resource.

    Rewrite only known local resources, preserving query and fragment.

    *value* is a URL as written in the English page *page* (a path relative to the language
    output, such as ``a/b.html``); *common* is the set of output-relative resource paths
    published in ``shared/``. Absolute URLs, URLs with a scheme or host, and relative URLs whose
    percent-decoded target is not in *common* are returned unchanged. A match becomes a relative
    path from the page's directory through ``../<shared dir>/``, keeping the original percent
    escaping, query and fragment. Pure; no file access.
    """
    parts = urlsplit(value)
    is_relative_url = not (parts.scheme or parts.netloc or parts.path.startswith('/'))
    if not is_relative_url:
        return value
    parent = posixpath.dirname(page)
    normalized = posixpath.normpath(posixpath.join(parent, unquote(parts.path)))
    if normalized not in common:
        return value
    # Retain percent escaping from the original URL, if present.
    escaped = posixpath.normpath(posixpath.join(parent, parts.path))
    path = posixpath.relpath(_SHARED_FROM_LANGUAGE + escaped, parent or '.')
    return urlunsplit(('', '', path, parts.query, parts.fragment))


def page_context(app, pagename, templatename, context, doctree):
    """Sphinx ``html-page-context`` listener: point the English page's common resources at ``shared/``.

    Does nothing unless the builder writes the default (English) language. Otherwise it reads
    the list of common resources from ``<outdir>/`` :data:`DIRECT_COMMON_FILENAME` (once per page,
    so the file must exist), then replaces in *context*: ``pathto`` with a wrapper that passes its
    result through :func:`direct_url`; the string values of :data:`RESOURCE_URL_KEYS`; the CSS and
    JS tag helpers, so the ``src``/``href`` attributes of the markup they return are rewritten
    (keeping the ``Markup`` type); and the page ``body`` markup. *context* is modified in place;
    the other arguments are part of the Sphinx event signature and unused.
    Raises ``OSError`` or ``ValueError`` when the common-resource list cannot be read.
    """
    out = Path(app.builder.outdir)
    if out.name != DEFAULT_LANGUAGE:
        return
    common = set(json.loads((out / DIRECT_COMMON_FILENAME).read_text()))
    page = pagename + HTML_SUFFIX
    original = context[PATHTO]
    def pathto(*args, **kwargs):
        """Sphinx's ``pathto`` with its result passed through :func:`direct_url`."""
        return direct_url(original(*args, **kwargs), page, common)
    context[PATHTO] = pathto
    # Sphinx setup_resource_paths runs before our late page-context hook.
    # Furo consumes these already-relative values directly, not pathto().
    for key in RESOURCE_URL_KEYS:
        if isinstance(context.get(key), str):
            context[key] = direct_url(context[key], page, common)
    def rewrite_markup(value):
        """Rewrite the ``src``/``href`` URLs of a markup string, keeping its type; other values pass through."""
        if not isinstance(value, str):
            return value
        rewritten = ATTR.sub(
            lambda m: m[_ATTR_PREFIX] + m[_ATTR_QUOTE] + direct_url(m[_ATTR_VALUE], page, common) + m[_ATTR_QUOTE],
            value)
        # Preserve Markup (safe HTML) returned by template helpers.
        return type(value)(rewritten)
    # Sphinx's CSS/JS helpers can close over the original pathto rather
    # than look up the replacement in the page context.
    def wrap_tag(original_tag):
        """Return a tag helper that rewrites the markup *original_tag* returns."""
        def tag(*args, **kwargs):
            """Call the original tag helper and rewrite its markup."""
            return rewrite_markup(original_tag(*args, **kwargs))
        return tag
    for key in TAG_HELPER_KEYS:
        if callable(context.get(key)):
            context[key] = wrap_tag(context[key])
    if isinstance(context.get(BODY), str):
        context[BODY] = rewrite_markup(context[BODY])
