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
    """Rewrite only known local resources, preserving query and fragment."""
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
    out = Path(app.builder.outdir)
    if out.name != DEFAULT_LANGUAGE:
        return
    common = set(json.loads((out / DIRECT_COMMON_FILENAME).read_text()))
    page = pagename + HTML_SUFFIX
    original = context[PATHTO]
    def pathto(*args, **kwargs):
        return direct_url(original(*args, **kwargs), page, common)
    context[PATHTO] = pathto
    # Sphinx setup_resource_paths runs before our late page-context hook.
    # Furo consumes these already-relative values directly, not pathto().
    for key in RESOURCE_URL_KEYS:
        if isinstance(context.get(key), str):
            context[key] = direct_url(context[key], page, common)
    def rewrite_markup(value):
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
        def tag(*args, **kwargs):
            return rewrite_markup(original_tag(*args, **kwargs))
        return tag
    for key in TAG_HELPER_KEYS:
        if callable(context.get(key)):
            context[key] = wrap_tag(context[key])
    if isinstance(context.get(BODY), str):
        context[BODY] = rewrite_markup(context[BODY])
