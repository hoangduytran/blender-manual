"""Rewrite common resource URLs in English pages of the managed Manual build."""
import json
from pathlib import Path
import posixpath
import re
from urllib.parse import unquote, urlsplit, urlunsplit


ATTR = re.compile(r'''(\b(?:src|href)\s*=\s*)(["'])(.*?)\2''', re.I)


def direct_url(value, page, common):
    """Rewrite only known local resources, preserving query and fragment."""
    parts = urlsplit(value)
    if parts.scheme or parts.netloc or parts.path.startswith('/'):
        return value
    parent = posixpath.dirname(page)
    normalized = posixpath.normpath(posixpath.join(parent, unquote(parts.path)))
    if normalized not in common:
        return value
    # Retain percent escaping from the original URL, if present.
    escaped = posixpath.normpath(posixpath.join(parent, parts.path))
    path = posixpath.relpath('../shared/' + escaped, parent or '.')
    return urlunsplit(('', '', path, parts.query, parts.fragment))


def page_context(app, pagename, templatename, context, doctree):
    out = Path(app.builder.outdir)
    if out.name != 'en':
        return
    common = set(json.loads((out / '.direct-common.json').read_text()))
    page = pagename + '.html'
    original = context['pathto']
    def pathto(*args, **kwargs):
        return direct_url(original(*args, **kwargs), page, common)
    context['pathto'] = pathto
    # Sphinx setup_resource_paths runs before our late page-context hook.
    # Furo consumes these already-relative values directly, not pathto().
    for key in ('logo_url', 'favicon_url'):
        if isinstance(context.get(key), str):
            context[key] = direct_url(context[key], page, common)
    def rewrite_markup(value):
        if not isinstance(value, str):
            return value
        rewritten = ATTR.sub(
            lambda m: m[1]+m[2]+direct_url(m[3],page,common)+m[2], value)
        # Preserve Markup (safe HTML) returned by template helpers.
        return type(value)(rewritten)
    # Sphinx's CSS/JS helpers can close over the original pathto rather
    # than look up the replacement in the page context.
    def wrap_tag(original_tag):
        def tag(*args, **kwargs):
            return rewrite_markup(original_tag(*args, **kwargs))
        return tag
    for key in ('css_tag', 'js_tag'):
        if callable(context.get(key)):
            context[key] = wrap_tag(context[key])
    if isinstance(context.get('body'), str):
        context['body'] = rewrite_markup(context['body'])
