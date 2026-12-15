"""Restrict the opt-in HTTP shared route to manager-owned resource files."""
from hashlib import sha256
from os import fstat
from pathlib import Path
from urllib.parse import unquote
from shared_resource_only_preview import ROOT,MARKER

RELOAD = '.stage6-resource-reload'


def shared_path(build_dir, url):
    root=Path(build_dir).absolute()
    if root.name!=ROOT or root.is_symlink() or not (root/MARKER).is_file() or (root/MARKER).is_symlink(): return None
    decoded=unquote(url)
    if '\\' in decoded or '\x00' in decoded or not decoded.startswith('/shared/'):return None
    parts=decoded.split('/')[2:]
    if len(parts)<2 or parts[0] not in {'_images','_static'} or any(not x or x in {'.','..'} or x.startswith('.') for x in parts): return None
    kind,*tail=parts; name='/'.join(tail)
    # Only expose paths within the marked shared asset directory, not metadata
    # or arbitrary files reachable via symlinks. Avoid a manifest read per HTTP
    # request: Stage 5C validates ownership of every canonical shared file.
    path=root/'shared'/kind/name
    if path.is_file() and path.resolve()==path and not path.is_symlink(): return path
    return None


def resource_token(build_dir, code):
    path = Path(build_dir) / code / RELOAD
    try:
        return path.stat().st_mtime if not path.is_symlink() else 0
    except OSError:
        return 0


def serve_revalidated_asset(handler, path, content_type):
    try:
        with open(path, 'rb') as stream:
            stat = fstat(stream.fileno())
            identity = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns)
            tag = '"' + sha256(repr(identity).encode()).hexdigest() + '"'
            validators = {value.strip().removeprefix('W/')
                          for value in handler.headers.get('If-None-Match', '').split(',')}
            unchanged = '*' in validators or tag in validators
            data = None if unchanged else stream.read()
    except FileNotFoundError:
        handler._send_404()
        return
    handler.send_response(304 if unchanged else 200)
    handler.send_header('ETag', 'W/' + tag)
    handler.send_header('Cache-Control', 'no-cache')
    if data is not None:
        handler.send_header('Content-Type', content_type)
        handler.send_header('Content-Length', str(len(data)))
    handler.end_headers()
    if data is not None:
        try:
            handler.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass
