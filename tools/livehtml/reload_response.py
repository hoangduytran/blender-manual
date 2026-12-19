"""Restrict the opt-in HTTP shared route to manager-owned resource files."""
from hashlib import sha256
from http import HTTPStatus
from os import fstat
from pathlib import Path
from urllib.parse import unquote
from livehtml.http_names import (
    ANY_ETAG,
    ETAG_LIST_SEPARATOR,
    WEAK_ETAG_PREFIX,
    CacheDirective,
    HttpHeader,
)
from resources.prepared_tree import MARKER

RELOAD = '.stage6-resource-reload'
SHARED_DIRECTORY = 'shared'
SHARED_ROUTE_PREFIX = '/' + SHARED_DIRECTORY + '/'
URL_SEPARATOR = '/'
# Characters a decoded shared URL may never contain.
FORBIDDEN_URL_CHARACTERS = ('\\', '\x00')
# The shared kinds an HTTP route may reach.
SHARED_KINDS = frozenset({'_images', '_static'})
HIDDEN_PREFIX = '.'
# Path segments after "/shared/": a kind and at least one name segment.
MIN_SHARED_SEGMENTS = 2
SHARED_PREFIX_SEGMENTS = 2   # "" and "shared" before the kind
NO_RELOAD_TOKEN = 0


def _is_marked_root(root):
    marker = root / MARKER
    return not root.is_symlink() and marker.is_file() and not marker.is_symlink()


def _is_shared_url(decoded):
    has_forbidden = any(character in decoded for character in FORBIDDEN_URL_CHARACTERS)
    return not has_forbidden and decoded.startswith(SHARED_ROUTE_PREFIX)


def _is_visible_segment(segment):
    """Not empty, not '.' or '..', not hidden (all start with '.')."""
    return bool(segment) and not segment.startswith(HIDDEN_PREFIX)


def _are_shared_segments(parts):
    has_kind_and_name = len(parts) >= MIN_SHARED_SEGMENTS and parts[0] in SHARED_KINDS
    return has_kind_and_name and all(_is_visible_segment(part) for part in parts)


def shared_path(build_dir, url):
    root=Path(build_dir).absolute()
    if not _is_marked_root(root): return None
    decoded=unquote(url)
    if not _is_shared_url(decoded): return None
    parts=decoded.split(URL_SEPARATOR)[SHARED_PREFIX_SEGMENTS:]
    if not _are_shared_segments(parts): return None
    kind,*tail=parts; name=URL_SEPARATOR.join(tail)
    # Only expose paths within the marked shared asset directory, not metadata
    # or arbitrary files reachable via symlinks. Avoid a manifest read per HTTP
    # request: Stage 5C validates ownership of every canonical shared file.
    path=root/SHARED_DIRECTORY/kind/name
    is_real_file = path.is_file() and path.resolve()==path and not path.is_symlink()
    if is_real_file: return path
    return None


def resource_token(build_dir, code):
    path = Path(build_dir) / code / RELOAD
    try:
        return NO_RELOAD_TOKEN if path.is_symlink() else path.stat().st_mtime
    except OSError:
        return NO_RELOAD_TOKEN


def serve_revalidated_asset(handler, path, content_type):
    try:
        with open(path, 'rb') as stream:
            stat = fstat(stream.fileno())
            identity = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
            tag = '"' + sha256(repr(identity).encode()).hexdigest() + '"'
            validators = {value.strip().removeprefix(WEAK_ETAG_PREFIX)
                          for value in handler.headers.get(HttpHeader.IF_NONE_MATCH, '').split(ETAG_LIST_SEPARATOR)}
            unchanged = ANY_ETAG in validators or tag in validators
            data = None if unchanged else stream.read()
    except FileNotFoundError:
        handler._send_404()
        return
    handler.send_response(HTTPStatus.NOT_MODIFIED if unchanged else HTTPStatus.OK)
    handler.send_header(HttpHeader.ETAG, WEAK_ETAG_PREFIX + tag)
    handler.send_header(HttpHeader.CACHE_CONTROL, CacheDirective.NO_CACHE)
    if data is not None:
        handler.send_header(HttpHeader.CONTENT_TYPE, content_type)
        handler.send_header(HttpHeader.CONTENT_LENGTH, str(len(data)))
    handler.end_headers()
    if data is not None:
        try:
            handler.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass
