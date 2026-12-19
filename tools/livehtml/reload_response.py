"""Restrict the opt-in HTTP shared route to manager-owned resource files; revalidate served files by ETag."""
from collections.abc import Iterable, Mapping, Sequence
from email.message import Message
from hashlib import sha256
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler
from os import fstat
from typing import BinaryIO

from common.durability import file_stamp
from pathlib import Path
from urllib.parse import unquote
from livehtml.http_names import (
    ANY_ETAG,
    CONNECTION_CLOSE,
    ETAG_LIST_SEPARATOR,
    HTTP_1_1,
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
    """*root* is not a link and holds the regular (not linked) prepared-tree :data:`MARKER` file."""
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
    """Map a ``/shared/<kind>/<name>`` request URL to a file of the prepared tree, or ``None``.

    The URL path is percent-decoded once. It is served only when *build_dir* is a marked
    prepared root (:func:`_is_marked_root`), the decoded path has no backslash or NUL, starts
    with ``/shared/``, names one of :data:`SHARED_KINDS` and at least one further segment, and no
    segment is empty or starts with ``.`` (which also refuses ``.`` and ``..``). The resulting
    ``<build_dir>/shared/<kind>/<name>`` must be a regular file that is not a link and whose
    resolved path equals the same name under the resolved root, so no component below the root
    may be a link (a link among the root's own parents, such as macOS ``/tmp``, is allowed).
    No manifest is read. Returns the ``Path`` or ``None``; never raises for a bad URL.
    """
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
    is_real_file = (path.is_file() and path.resolve()==root.resolve()/SHARED_DIRECTORY/kind/name
                    and not path.is_symlink())
    if is_real_file: return path
    return None


def touch_reload_markers(build_dir: str | Path, codes: Iterable[str]) -> None:
    """Touch the :data:`RELOAD` marker of each language in *codes*, so its browsers reload resources.

    :param build_dir: the prepared build root holding one output directory per language.
    :param codes: the languages whose markers are touched (in sorted order).
    :raises ValueError: when a marker is a link (never written through).
    """
    for code in sorted(codes):
        marker = Path(build_dir) / code / RELOAD
        if marker.is_symlink():
            raise ValueError('Linked resource reload marker')
        marker.touch()


def resource_token(build_dir, code):
    """Return the modification time of language *code*'s resource-reload marker, or ``0``.

    The marker is ``<build_dir>/<code>/`` :data:`RELOAD`, touched when shared resources change;
    browsers compare the token to decide whether to reload. A missing, unreadable or linked
    marker yields :data:`NO_RELOAD_TOKEN`.
    """
    path = Path(build_dir) / code / RELOAD
    try:
        return NO_RELOAD_TOKEN if path.is_symlink() else path.stat().st_mtime
    except OSError:
        return NO_RELOAD_TOKEN


def etag_matches(headers: Message | Mapping[str, str], tag: str) -> bool:
    """Whether the request *headers*' ``If-None-Match`` names the entity tag *tag* (``"..."``) or ``*``.

    Each listed validator is compared without its weak prefix (``W/``), so a
    weak or strong form of *tag* matches. No header matches nothing.
    """
    validators = {value.strip().removeprefix(WEAK_ETAG_PREFIX)
                  for value in headers.get(HttpHeader.IF_NONE_MATCH, '').split(ETAG_LIST_SEPARATOR)}
    return ANY_ETAG in validators or tag in validators


def send_revalidatable_status(handler, status):
    """Start a response that carries an ETag on *handler*: HTTP/1.1, closing the connection after it.

    The LiveHTML handler speaks HTTP/1.0 (``BaseHTTPRequestHandler``'s default). Observed in
    Chromium 143 (C4p-2 review B2): on an HTTP/1.0 response it never sent ``If-None-Match``,
    for a weak or a strong ETag, so every ``no-cache`` fetch downloaded the whole body; on an
    HTTP/1.1 response it sent ``If-None-Match`` and received ``304``. Only this response is
    HTTP/1.1, and ``Connection: close`` keeps the HTTP/1.0 connection handling: one response
    per connection, the end of the body marked by ``Content-Length`` and the close. Every other
    response of the handler (pages, streams, errors) is unchanged.

    Safe only together with ``Connection: close``: it changes ``protocol_version`` in the middle
    of a request, on this handler instance (one per connection). ``BaseHTTPRequestHandler``
    decides keep-alive in ``parse_request``, before this runs: with ``protocol_version``
    still HTTP/1.0 it leaves ``close_connection`` true for every request, and
    ``send_header(Connection, close)`` sets it true again. ``handle`` reads
    ``close_connection`` after the response and ends the connection, so no later request is
    ever parsed under HTTP/1.1 keep-alive rules and the class attribute stays HTTP/1.0.
    """
    handler.protocol_version = HTTP_1_1
    handler.send_response(status)
    handler.send_header(HttpHeader.CONNECTION, CONNECTION_CLOSE)


def serve_revalidated_asset(handler, path, content_type):
    """Send the file at *path* on the HTTP *handler* with a weak ETag and ``Cache-Control: no-cache``,
    as HTTP/1.1 (:func:`send_revalidated`).

    A file that vanished before opening is answered ``404 Not Found`` with no body.
    """
    try:
        stream = open(path, 'rb')
    except FileNotFoundError:
        handler.send_response(HTTPStatus.NOT_FOUND)
        handler.end_headers()
        return
    with stream:
        send_revalidated(handler, stream, content_type)


def send_revalidated(handler: BaseHTTPRequestHandler, stream: BinaryIO, content_type: str,
                     stamp: Sequence[int] | None = None) -> None:
    """Send the open file *stream* on the HTTP *handler* with a weak ETag and ``Cache-Control: no-cache``,
    as HTTP/1.1 (:func:`send_revalidatable_status`).

    The ETag is a SHA-256 of the file's version stamp (:func:`common.durability.file_stamp`
    of ``fstat``, or *stamp* when the caller names the version, as for a snapshot copy of a
    published file), so the content is not hashed. When the request's ``If-None-Match`` lists
    that tag (weak or strong) or ``*``, the answer is ``304 Not Modified`` without a body;
    otherwise ``200`` with *content_type*, the length and the bytes read from *stream*. A browser
    that disconnects while the body is written is ignored; other ``OSError`` are raised. The
    caller closes *stream*.
    """
    identity = file_stamp(fstat(stream.fileno())) if stamp is None else tuple(stamp)
    tag = '"' + sha256(repr(identity).encode()).hexdigest() + '"'
    unchanged = etag_matches(handler.headers, tag)
    data = None if unchanged else stream.read()
    send_revalidatable_status(handler, HTTPStatus.NOT_MODIFIED if unchanged else HTTPStatus.OK)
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
